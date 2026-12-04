"""The eval scenarios parse, so a typo fails CI instead of a paid eval run."""

from pathlib import Path

import pytest
from pipecat.evals.scenario import EvalScenarioFile

SCRIPTS = sorted(Path("harness/scripts").glob("*.yaml"))


def test_scripts_exist():
    assert len(SCRIPTS) >= 4


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_scenario_loads(path):
    assert EvalScenarioFile.load(path).scenarios
