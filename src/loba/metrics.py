"""Per-turn latency by stage, from Pipecat's UserBotLatencyObserver, plus P50/P95."""

import statistics

from pipecat.observers.user_bot_latency_observer import LatencyBreakdown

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


def turn_latency(breakdown: LatencyBreakdown, measured_secs: float | None) -> TurnLatency | None:
    """Split one user turn's latency into stages.

    The total is `measured_secs` (on_latency_measured: user silent to bot audio), not the
    breakdown's sum. When a late transcript opens the user turn, its interruption resets the
    breakdown mid-turn: the turn is then labelled as measured from client connect and loses its
    first stages. The measured total survives that; what the breakdown misses goes to "other".

    Args:
        breakdown: The observer's per-stage contributions for the turn.
        measured_secs: The observer's measured total, or None for the greeting.

    Returns:
        The turn's stages in seconds, or None for the greeting, which has no user turn.
    """
    if measured_secs is None:  # only the greeting has no user silence to measure from
        return None
    stages = dict.fromkeys(STAGES, 0.0)
    for c in breakdown.contributions:
        stages[STAGE_OF_KEY.get(c.key, "other")] += c.duration_secs
    stages["other"] += max(0.0, measured_secs - sum(stages.values()))
    stages["total"] = measured_secs
    return TurnLatency(**{k: round(v, 3) for k, v in stages.items()})


def summarize(turns: list[TurnLatency]) -> dict[str, Percentiles]:
    """Compute P50 and P95 for each stage across a call's turns.

    Args:
        turns: The call's per-turn latencies.

    Returns:
        Each stage mapped to its percentiles, or an empty dict when there are no turns.
    """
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
