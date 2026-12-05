"""Typed call record, written as JSON to call_records/<call_id>.json when a call ends."""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal[
    "completed",
    "declined_consent",
    "no_consent",
    "ineligible",
    "no_age",
    "provider_error",
    "disconnected",
]


class Turn(BaseModel):
    """One line of the transcript.

    Parameters:
        role: Who spoke.
        text: What was said (for the caller, what STT transcribed).
        t: Seconds since the call started.
    """

    role: Literal["user", "bot"]
    text: str
    t: float


class TurnLatency(BaseModel):
    """Seconds from the user falling silent to the bot speaking, split by stage.

    Parameters:
        endpointing: Waiting to decide the caller's turn has ended.
        stt: Waiting for the final transcript.
        llm: LLM request, function call and handler.
        tts: Sentence aggregation and speech synthesis.
        other: Pipeline hops and output transport.
        total: The measured total; the stages add up to it.
    """

    endpointing: float = 0.0
    stt: float = 0.0
    llm: float = 0.0
    tts: float = 0.0
    other: float = 0.0
    total: float = 0.0


class Percentiles(BaseModel):
    """Median and 95th percentile, in seconds.

    Parameters:
        p50: Median.
        p95: 95th percentile.
    """

    p50: float
    p95: float


class CallRecord(BaseModel):
    """Everything kept about one call.

    Parameters:
        call_id: Short random id; also the file name.
        profile: Language of the profile used.
        started_at: When the call started (UTC).
        ended_at: When the record was finished (UTC).
        outcome: How the call ended.
        error: The provider error, when the outcome is ``provider_error``.
        consent: Whether the caller agreed to take part.
        age: The age the caller gave.
        transcript: Caller and bot lines, in order.
        answers: The caller's words for each question id, follow-ups included.
        themes: Short English theme labels drawn from the answers.
        interruptions: Seconds since call start of each time the caller cut the bot off.
        latency: Per-turn latency, split by stage.
        latency_summary: P50 and P95 for each stage.
    """

    call_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    profile: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    ended_at: datetime | None = None
    outcome: Outcome = "disconnected"
    error: str | None = None
    consent: bool | None = None
    age: int | None = None
    transcript: list[Turn] = Field(default_factory=list)
    answers: dict[str, list[str]] = Field(default_factory=dict)
    themes: list[str] = Field(default_factory=list)
    interruptions: list[float] = Field(default_factory=list)
    latency: list[TurnLatency] = Field(default_factory=list)
    latency_summary: dict[str, Percentiles] = Field(default_factory=dict)

    def elapsed(self) -> float:
        """Return seconds since the call started, to 0.01 s."""
        return round((datetime.now(UTC) - self.started_at).total_seconds(), 2)


def write_record(record: CallRecord, directory: str | Path = "call_records") -> Path:
    """Write the record as JSON to ``<directory>/<call_id>.json``.

    Args:
        record: The finished call record.
        directory: Folder for call records; created if missing.

    Returns:
        The path written.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.call_id}.json"
    path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    return path
