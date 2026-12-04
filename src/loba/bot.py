"""Pipecat voice bot entry point: SmallWebRTC, ElevenLabs STT/TTS and Gemini."""

import os

from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame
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
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.google.llm import GoogleLLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.workers.runner import WorkerRunner

load_dotenv()

GEMINI_MODEL = "gemini-3.6-flash"

REQUIRED_ENV = ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "GOOGLE_API_KEY")

SYSTEM_INSTRUCTION = (
    "You are a friendly voice assistant. Your replies are spoken aloud, so keep them "
    "short and avoid emojis, lists or any formatting that cannot be spoken."
)


def require_env() -> dict[str, str]:
    """Return the required keys, or raise with a clear message naming the missing ones."""
    missing = [k for k in REQUIRED_ENV if not os.getenv(k)]
    if missing:
        raise RuntimeError(
            f"Missing environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and fill them in."
        )
    return {k: os.environ[k] for k in REQUIRED_ENV}


async def bot(runner_args: RunnerArguments):
    """Session entry point discovered and called by pipecat.runner.run."""
    env = require_env()

    transport = await create_transport(
        runner_args,
        {"webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True)},
    )

    stt = ElevenLabsRealtimeSTTService(api_key=env["ELEVENLABS_API_KEY"])
    llm = GoogleLLMService(
        api_key=env["GOOGLE_API_KEY"],
        settings=GoogleLLMService.Settings(
            model=GEMINI_MODEL, system_instruction=SYSTEM_INSTRUCTION
        ),
    )
    tts = ElevenLabsTTSService(
        api_key=env["ELEVENLABS_API_KEY"],
        settings=ElevenLabsTTSService.Settings(voice=env["ELEVENLABS_VOICE_ID"]),
    )

    context = LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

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

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
    )
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected")
        context.add_message({"role": "developer", "content": "Greet the caller in one sentence."})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await runner.cancel()

    await runner.add_workers(worker)
    await runner.run()


if __name__ == "__main__":
    from pipecat.runner.run import main

    try:
        require_env()
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    main()
