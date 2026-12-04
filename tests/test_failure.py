"""Graceful failure: a provider error ends the call with an apology, never silence."""

import asyncio
import json
import signal
from types import SimpleNamespace

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndFrame,
    InterruptionFrame,
    TTSSpeakFrame,
)
from test_record import fake_client  # pytest puts tests/ on sys.path

from loba import bot
from loba.bot import finish_record, on_provider_error
from loba.config import DEFAULT_PROFILE, load_profile
from loba.record import CallRecord

PROFILE = load_profile(DEFAULT_PROFILE)


class FakeWorker:
    def __init__(self):
        self.frames = []

    async def queue_frames(self, frames):
        self.frames.extend(frames)


def fake_themes_client(themes: list[str]):
    return fake_client(json.dumps({"themes": themes}))


async def test_error_apologises_and_ends_once():
    record, worker = CallRecord(profile="Lingala"), FakeWorker()
    await on_provider_error(record, worker, PROFILE, "TTS timeout")
    await on_provider_error(record, worker, PROFILE, "second error")
    speak, end = worker.frames
    assert isinstance(speak, TTSSpeakFrame) and speak.text == PROFILE.text.apology
    assert isinstance(end, EndFrame)
    assert (record.outcome, record.error) == ("provider_error", "TTS timeout")


async def test_finish_keeps_provider_error_outcome(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    record = CallRecord(profile="Lingala", outcome="provider_error")
    await finish_record(record, {"outcome": "completed"}, fake_themes_client([]))
    assert record.outcome == "provider_error"


async def test_finish_fills_record_from_flow_state(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    record = CallRecord(profile="Lingala")
    state = {"outcome": "completed", "consent": True, "age": 30, "answers": {"trust": ["ee"]}}
    await finish_record(record, state, fake_themes_client(["trust"]))
    saved = CallRecord.model_validate_json(
        (tmp_path / "call_records" / f"{record.call_id}.json").read_text()
    )
    assert (saved.outcome, saved.consent, saved.age) == ("completed", True, 30)
    assert saved.answers == {"trust": ["ee"]} and saved.themes == ["trust"]
    assert saved.ended_at is not None


async def test_finish_without_flow_state_is_disconnected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    record = CallRecord(profile="Lingala")
    await finish_record(record, {}, fake_themes_client([]))
    assert record.outcome == "disconnected"


async def test_shutdown_signal_ends_calls_before_server_stops(monkeypatch):
    """docker compose down mid-call: the call ends (and writes its record), then the server."""
    events = []

    class FakeRunner:
        async def cancel(self, reason=None):
            events.append("call ended")

    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    signal.signal(signal.SIGTERM, lambda sig, frame: events.append("server stops"))
    monkeypatch.setattr(bot, "_calls", {FakeRunner()})
    monkeypatch.setattr(bot, "_shutdown_hooked", False)
    try:
        bot.end_calls_on_shutdown()
        bot.end_calls_on_shutdown()  # once per process, whatever the number of calls
        signal.raise_signal(signal.SIGTERM)
        await asyncio.sleep(0.05)
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)
    assert sorted(events) == ["call ended", "server stops"]


async def test_interruption_counts_only_while_bot_audio_plays():
    record = CallRecord(profile="Lingala")
    observer = bot.InterruptionObserver(record)
    for frame in (
        InterruptionFrame(),  # bot silent: a new user turn, not an interruption
        BotStartedSpeakingFrame(),
        InterruptionFrame(),  # caller talks over the bot
        InterruptionFrame(),  # same barge-in, raised again
        BotStoppedSpeakingFrame(),
        InterruptionFrame(),
    ):
        await observer.on_push_frame(SimpleNamespace(frame=frame))
    assert len(record.interruptions) == 1
