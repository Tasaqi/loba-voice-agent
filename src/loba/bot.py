"""Pipecat voice bot: SmallWebRTC, ElevenLabs STT/TTS, GPT-4o, and the interview flow."""

import asyncio
import os
import signal
from datetime import UTC, datetime

import aiohttp
from dotenv import load_dotenv
from loguru import logger
from openai import AsyncOpenAI
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.evals.transport import EvalTransportParams
from pipecat.flows import FlowManager
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndFrame,
    ErrorFrame,
    InterruptionFrame,
    TTSSpeakFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.turns.empty_user_turn import EmptyUserTurnConfig
from pipecat.turns.user_start import MinWordsUserTurnStartStrategy
from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from loba import prompts
from loba.config import Profile, load_profile
from loba.flow import Interview
from loba.metrics import summarize, turn_latency
from loba.record import CallRecord, Turn, write_record
from loba.themes import extract_themes
from loba.tts import CachedLinesTTS

load_dotenv()

# Strongest published Lingala results (IrokoBench); see docs/details.md, Provider choice.
# GPT-4.1-mini was tried in the call for speed: no lower P95, and it misread Lingala (a "yes"
# recorded as "no", 16 read as 15).
LLM_MODEL = "gpt-4o"

REQUIRED_ENV = ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "OPENAI_API_KEY")


def require_env() -> dict[str, str]:
    """Read the API keys the bot needs from the environment.

    Returns:
        Each name in REQUIRED_ENV mapped to its value.

    Raises:
        RuntimeError: If any key is unset or empty; the message names the missing ones.
    """
    missing = [k for k in REQUIRED_ENV if not os.getenv(k)]
    if missing:
        raise RuntimeError(
            f"Missing environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and fill them in."
        )
    return {k: os.environ[k] for k in REQUIRED_ENV}


# Calls in progress. The dev server waits for them before it stops, so Docker would kill a
# call mid-way and lose its record; on a stop signal they are ended first.
_calls: set[WorkerRunner] = set()
_shutdown_hooked = False


def end_calls_on_shutdown() -> None:
    """End every call on SIGTERM/SIGINT, then hand the signal to the server's own handler.

    Installs the handlers once per process; later calls do nothing.
    """
    global _shutdown_hooked
    if _shutdown_hooked:
        return
    _shutdown_hooked = True
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        server_handler = signal.getsignal(sig)

        def handler(signum, frame, server_handler=server_handler):
            for runner in list(_calls):
                asyncio.run_coroutine_threadsafe(runner.cancel(reason="server stopping"), loop)
            if callable(server_handler):
                server_handler(signum, frame)

        signal.signal(sig, handler)


class InterruptionObserver(BaseObserver):
    """Records when the caller cuts the bot off while its audio is playing.

    Not AssistantTurnStoppedMessage.interrupted: the assistant turn closes when the LLM text
    ends, seconds before the audio does, so it misses interruptions of the spoken reply.
    """

    def __init__(self, record: CallRecord):
        """Initialize the observer.

        Args:
            record: The call record whose ``interruptions`` list receives each barge-in time.
        """
        super().__init__(observe_every_push=False)
        self._record = record
        self._speaking = False

    async def on_push_frame(self, data: FramePushed):
        """Track whether the bot is speaking and log an interruption that cuts it off.

        Args:
            data: The pushed frame and its source and destination processors.
        """
        if isinstance(data.frame, BotStartedSpeakingFrame):
            self._speaking = True
        elif isinstance(data.frame, BotStoppedSpeakingFrame):
            self._speaking = False
        elif isinstance(data.frame, InterruptionFrame) and self._speaking:
            # One barge-in can raise several InterruptionFrames; count it once.
            self._speaking = False
            self._record.interruptions.append(self._record.elapsed())


async def on_provider_error(record: CallRecord, worker, profile: Profile, error: str) -> None:
    """Apologise and end the call instead of going silent; mark the outcome once.

    shortcut: any pipeline error ends the call; per-provider failover would let it continue
    (docs/details.md, next steps for production).

    Args:
        record: The call record; its outcome becomes ``provider_error``.
        worker: The pipeline worker that queues the apology and the end of the call.
        profile: The language profile with the apology line.
        error: The provider's error message, kept in the record.
    """
    if record.outcome == "provider_error":
        return
    logger.error(f"Provider error, ending call: {error}")
    record.outcome = "provider_error"
    record.error = error
    await worker.queue_frames([TTSSpeakFrame(profile.text.apology), EndFrame()])


async def finish_record(record: CallRecord, state: dict, themes_client) -> None:
    """Fill the record from the flow state and write it. Runs once the pipeline has ended.

    Args:
        record: The call record built during the call.
        state: The flow manager's state: consent, age, answers and outcome.
        themes_client: An ``openai.AsyncOpenAI`` client for theme extraction.
    """
    if record.outcome != "provider_error":
        record.outcome = state.get("outcome", "disconnected")
    record.consent = state.get("consent")
    record.age = state.get("age")
    record.answers = state.get("answers", {})
    record.latency_summary = summarize(record.latency)
    record.themes = await extract_themes(record.answers, themes_client, LLM_MODEL)
    record.ended_at = datetime.now(UTC)
    logger.info(f"Call record written to {write_record(record)}")


async def run_bot(runner_args: RunnerArguments, http: aiohttp.ClientSession):
    """Run one interview call, then write its record.

    Args:
        runner_args: The runner's session arguments, including the transport to use.
        http: The HTTP session for the TTS requests; the caller closes it.
    """
    env = require_env()
    profile = load_profile()
    record = CallRecord(profile=profile.language)

    transport = await create_transport(
        runner_args,
        {
            "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
            # The eval harness (harness/scripts) connects to the runner's /ws route.
            "eval": lambda: EvalTransportParams(audio_in_enabled=True, audio_out_enabled=True),
        },
    )

    # Lingala first, French as a secondary language, so a code-switched turn stays on one engine.
    stt = ElevenLabsRealtimeSTTService(
        api_key=env["ELEVENLABS_API_KEY"],
        # How long a finished turn waits for the final transcript. Pipecat's default (0.41 s)
        # is shorter than the 0.4-0.6 s measured on Lingala calls, so turns closed early and
        # the late transcript opened a second turn. A turn still ends as soon as it arrives.
        ttfs_p99_latency=1.0,
        settings=ElevenLabsRealtimeSTTService.Settings(
            language=profile.language_code,
            secondary_languages=profile.stt_secondary_languages,
        ),
    )
    # No system instruction here: each Flows node's role_message sets it.
    llm = OpenAILLMService(
        api_key=env["OPENAI_API_KEY"],
        settings=OpenAILLMService.Settings(model=LLM_MODEL),
    )
    # HTTP, one request per sentence. The streaming options for Eleven v3/v4 (the families with
    # Lingala) proved unreliable: the WebSocket TTS rejects them, and Text-to-Dialogue sometimes
    # ended a context with no audio, mostly after an interruption, which ended the call.
    # Scripted lines replay from tts_cache/ after their first call: no TTS round trip.
    tts = CachedLinesTTS(
        scripted=[
            *profile.text.model_dump().values(),
            *(q.text for q in profile.questions),
            *(f.text for q in profile.questions for f in q.follow_ups.values()),
        ],
        cache_dir="tts_cache",
        api_key=env["ELEVENLABS_API_KEY"],
        aiohttp_session=http,
        settings=CachedLinesTTS.Settings(
            model=profile.tts_model,
            voice=env["ELEVENLABS_VOICE_ID"],
            language=profile.language_code,
        ),
    )

    aggregators = LLMContextAggregatorPair(
        # The LLM must answer every turn with a function call, so it can never speak a line of
        # its own; code speaks every line (flow.py).
        LLMContext(tool_choice="required"),
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
            # Interrupting the bot takes a few words, so backchannels don't cut it off.
            user_turn_strategies=UserTurnStrategies(
                start=[MinWordsUserTurnStartStrategy(min_words=profile.min_words_interrupt)],
                stop=[
                    TurnAnalyzerUserTurnStopStrategy(
                        turn_analyzer=LocalSmartTurnAnalyzerV3(
                            params=SmartTurnParams(stop_secs=profile.max_turn_wait_secs)
                        )
                    )
                ],
            ),
            # Speech STT could not transcribe gets one scripted "please repeat", never silence,
            # whether or not it cut the bot off (Pipecat's default for that case is LLM-worded).
            empty_user_turn=EmptyUserTurnConfig(
                idle_prompt=prompts.unheard(profile),
                interrupted_prompt=prompts.unheard(profile),
            ),
        ),
    )
    user_aggregator, assistant_aggregator = aggregators

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )

    latency = UserBotLatencyObserver()
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        observers=[latency, InterruptionObserver(record)],
    )
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    flow_manager = FlowManager(worker=worker, llm=llm, context_aggregator=aggregators)

    # The observer reports a turn's measured total, then its breakdown, back to back.
    measured: list[float] = []

    @latency.event_handler("on_latency_measured")
    async def on_latency_measured(observer, secs):
        measured.append(secs)

    @latency.event_handler("on_latency_breakdown")
    async def on_latency_breakdown(observer, breakdown):
        if turn := turn_latency(breakdown, measured.pop() if measured else None):
            record.latency.append(turn)

    @user_aggregator.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message):
        # strategy None = ended by the stop timeout, not by end-of-turn detection.
        logger.info(f"User turn ended by {strategy}, transcribed: {bool(message.content)}")
        if message.content:
            record.transcript.append(Turn(role="user", text=message.content, t=record.elapsed()))

    @assistant_aggregator.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message):
        if message.content:
            record.transcript.append(Turn(role="bot", text=message.content, t=record.elapsed()))

    @worker.event_handler("on_pipeline_error")
    async def on_pipeline_error(worker, frame: ErrorFrame):
        await on_provider_error(record, worker, profile, frame.error)

    connected = False

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        nonlocal connected
        connected = True
        logger.info(f"Client connected, call {record.call_id}")
        await flow_manager.initialize(Interview(profile).start())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await runner.cancel()

    end_calls_on_shutdown()
    _calls.add(runner)
    await runner.add_workers(worker)
    try:
        await runner.run()
    finally:
        _calls.discard(runner)
    if not connected:  # e.g. WebRTC never connected: nothing happened, so no record
        logger.info(f"No caller connected, call {record.call_id} not recorded")
        return
    # Short timeout: the record is written only after themes, even when OpenAI is down.
    themes_client = AsyncOpenAI(api_key=env["OPENAI_API_KEY"], timeout=15, max_retries=1)
    await finish_record(record, flow_manager.state, themes_client)


async def bot(runner_args: RunnerArguments):
    """Session entry point discovered and called by pipecat.runner.run.

    Args:
        runner_args: The runner's session arguments, including the transport to use.
    """
    # Closed however the call ends, including when its setup fails.
    async with aiohttp.ClientSession() as http:
        await run_bot(runner_args, http)


if __name__ == "__main__":
    from pipecat.runner.run import main

    try:
        require_env()
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    main()
