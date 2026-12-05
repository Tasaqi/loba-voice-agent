"""The eval scenarios parse, so a typo fails CI instead of a paid eval run."""

from pathlib import Path

import pytest
from pipecat.evals.scenario import EvalScenarioFile

from harness.check_latency import main as check_latency
from loba.metrics import summarize
from loba.record import CallRecord, TurnLatency

SCRIPTS = sorted([*Path("harness/scripts").glob("*.yaml"), *Path("harness/audio").glob("*.yaml")])


def test_scripts_exist():
    assert len(SCRIPTS) >= 6


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_scenario_loads(path):
    assert EvalScenarioFile.load(path).scenarios


@pytest.mark.parametrize(("totals", "passes"), [([1.2, 1.5, 1.9], True), ([1.2, 1.5, 2.4], False)])
def test_latency_check_fails_a_slow_p95(tmp_path, totals, passes):
    record = CallRecord(profile="Lingala", latency=[TurnLatency(total=t) for t in totals])
    record.latency_summary = summarize(record.latency)
    path = tmp_path / "call.json"
    path.write_text(record.model_dump_json())
    assert (check_latency([str(path)]) == 0) is passes


def test_latency_check_without_records_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert check_latency([]) == 1
    assert "No call records" in capsys.readouterr().out
