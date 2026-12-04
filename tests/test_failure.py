"""Graceful failure: a provider error ends the call with an apology, never silence."""

import json
from types import SimpleNamespace

from pipecat.frames.frames import EndFrame, TTSSpeakFrame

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
    """Stands in for openai.AsyncOpenAI, replying with these themes."""

    async def create(**kwargs):
        message = SimpleNamespace(content=json.dumps({"themes": themes}))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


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
