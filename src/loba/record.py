"""Typed call record, written as JSON to call_records/<call_id>.json when a call ends."""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal[
    "completed", "declined_consent", "ineligible", "no_age", "provider_error", "disconnected"
]


class Turn(BaseModel):
    role: Literal["user", "bot"]
    text: str
    language: str | None = None  # detected by STT, user turns only
    t: float  # seconds since call start


class TurnLatency(BaseModel):
    """Seconds from the user falling silent to the bot speaking, split by stage."""

    endpointing: float = 0.0
    stt: float = 0.0
    llm: float = 0.0
    tts: float = 0.0
    other: float = 0.0  # pipeline hops and output transport
    total: float = 0.0


class Percentiles(BaseModel):
    p50: float
    p95: float


class CallRecord(BaseModel):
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
    interruptions: list[float] = Field(default_factory=list)  # seconds since call start
    latency: list[TurnLatency] = Field(default_factory=list)
    latency_summary: dict[str, Percentiles] = Field(default_factory=dict)

    def elapsed(self) -> float:
        return round((datetime.now(UTC) - self.started_at).total_seconds(), 2)


def write_record(record: CallRecord, directory: str | Path = "call_records") -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.call_id}.json"
    path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    return path
