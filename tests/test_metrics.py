"""Tests for loba.metrics."""

from pipecat.observers.user_bot_latency_observer import (
    LatencyBreakdown,
    LatencyContribution,
    LatencyOwnerKind,
    MeasuredFrom,
)

from loba.metrics import summarize, turn_latency
from loba.record import TurnLatency


def breakdown(parts: dict[str, float], measured_from=MeasuredFrom.USER_SILENCE):
    contributions = [
        LatencyContribution(
            key=k,
            label=k,
            owner="x",
            owner_kind=LatencyOwnerKind.SERVICE,
            start_time=0.0,
            duration_secs=v,
        )
        for k, v in parts.items()
    ]
    return LatencyBreakdown(
        contributions=contributions,
        total_secs=sum(parts.values()),
        measured_from=measured_from,
    )


def test_stages_sum_to_total():
    t = turn_latency(
        breakdown(
            {
                "endpointing_wait": 0.2,
                "transcription": 0.15,
                "llm_inference": 0.5,
                "speech_synthesis": 0.3,
                "pipeline": 0.05,
            }
        )
    )
    assert (t.endpointing, t.stt, t.llm, t.tts, t.other) == (0.2, 0.15, 0.5, 0.3, 0.05)
    assert t.total == 1.2


def test_greeting_is_skipped():
    assert turn_latency(breakdown({"llm_inference": 1.0}, MeasuredFrom.CLIENT_CONNECTED)) is None


def test_summarize_percentiles():
    turns = [TurnLatency(total=float(i)) for i in range(1, 101)]
    s = summarize(turns)
    assert s["total"].p50 == 50.5
    assert s["total"].p95 == 95.05
    assert summarize([TurnLatency(total=1.0)])["total"].p95 == 1.0
    assert summarize([]) == {}
