"""Per-turn latency by stage, from Pipecat's UserBotLatencyObserver, plus P50/P95."""

import statistics

from pipecat.observers.user_bot_latency_observer import LatencyBreakdown, MeasuredFrom

from loba.record import Percentiles, TurnLatency

# Contribution keys (pipecat 1.17 user_bot_latency_observer.py) grouped into stages.
# Contributions sum to the measured total, so the stages do too.
STAGE_OF_KEY = {
    "endpointing_wait": "endpointing",
    "turn_detection": "endpointing",
    "waiting_for_user": "endpointing",
    "transcription": "stt",
    "first_request": "llm",
    "llm_inference": "llm",
    "llm_tool_call": "llm",
    "function_handler": "llm",
    "turn_completion": "llm",
    "awaiting_speakable_text": "llm",
    "sentence_aggregation": "tts",
    "speech_synthesis": "tts",
}
STAGES = ("endpointing", "stt", "llm", "tts", "other", "total")


def turn_latency(breakdown: LatencyBreakdown) -> TurnLatency | None:
    """Stage split of one user turn; None for the greeting, which has no user turn."""
    if breakdown.measured_from == MeasuredFrom.CLIENT_CONNECTED:
        return None
    stages = dict.fromkeys(STAGES, 0.0)
    for c in breakdown.contributions:
        stages[STAGE_OF_KEY.get(c.key, "other")] += c.duration_secs
    stages["total"] = breakdown.total_secs
    return TurnLatency(**{k: round(v, 3) for k, v in stages.items()})


def summarize(turns: list[TurnLatency]) -> dict[str, Percentiles]:
    if not turns:
        return {}
    summary = {}
    for stage in STAGES:
        values = [getattr(t, stage) for t in turns]
        if len(values) == 1:
            p50 = p95 = values[0]
        else:
            cuts = statistics.quantiles(values, n=20, method="inclusive")
            p50, p95 = cuts[9], cuts[18]
        summary[stage] = Percentiles(p50=round(p50, 3), p95=round(p95, 3))
    return summary
