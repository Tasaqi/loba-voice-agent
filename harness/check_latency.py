"""Check a call record's voice-to-voice latency: P50/P95 per stage, fail if P95 is too high.

uv run python -m harness.check_latency                  # newest record in call_records/
uv run python -m harness.check_latency samples/sample_call.json --max-p95 2.0
"""

import argparse
import sys
from pathlib import Path

from loba.record import CallRecord


def main(argv: list[str] | None = None) -> int:
    """Print a record's latency percentiles and check its P95.

    Args:
        argv: Command-line arguments; defaults to ``sys.argv``.

    Returns:
        0 when the total P95 is within the limit, else 1 (also when there is no record).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("record", nargs="?", type=Path)
    parser.add_argument("--max-p95", type=float, default=2.0, help="seconds (default 2.0)")
    args = parser.parse_args(argv)
    newest = max(Path("call_records").glob("*.json"), key=lambda p: p.stat().st_mtime, default=None)
    path = args.record or newest
    if path is None:
        print("No call records in call_records/: make a call first, or pass a record path.")
        return 1
    record = CallRecord.model_validate_json(path.read_text())
    summary = record.latency_summary
    if not summary:
        print(f"{path}: no latency measured")
        return 1
    print(f"{path}: {len(record.latency)} turns, outcome {record.outcome}")
    for stage, p in summary.items():
        print(f"  {stage:<12} P50 {p.p50:5.2f} s   P95 {p.p95:5.2f} s")
    p95 = summary["total"].p95
    ok = p95 < args.max_p95
    print(f"P95 {p95:.2f} s {'<' if ok else '>='} {args.max_p95} s: {'pass' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
