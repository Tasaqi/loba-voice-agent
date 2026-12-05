"""The golden set is well formed and is scored the way flow.py reads a function call. No keys."""

import pytest

from harness.golden import expected, load, node, outcome, request
from loba.config import load_profile
from loba.flow import Interview

INTERVIEW = Interview(load_profile())
CASES = load()
FOLLOW_UPS = {q.id: set(q.follow_ups) for q in INTERVIEW.p.questions}


def test_every_step_has_cases():
    assert {c["step"] for c in CASES} == {"consent", "age", "answer"}
    assert len(CASES) >= 50


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['step']}:{c['say'][:30]}")
def test_label_is_one_the_flow_can_produce(case):
    assert case["say"].strip()
    labels = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    assert labels
    for label in labels:
        match case["step"]:
            case "consent":
                assert label in (True, False, "reask")
            case "age":
                assert isinstance(label, int)
            case "answer":
                assert label in FOLLOW_UPS[case["question"]] | {"none", "repeat"}


def test_request_is_the_node_turn_with_its_function_only():
    case = next(c for c in CASES if c["step"] == "answer" and c["question"] == "trust")
    r = request(INTERVIEW.p.role, node(INTERVIEW, case), case["say"])
    assert r["messages"][0] == {"role": "system", "content": INTERVIEW.p.role}
    assert "Ozali kotyela mangwele" in r["messages"][-2]["content"]
    assert r["messages"][-1] == {"role": "user", "content": case["say"]}
    (tool,) = r["tools"]
    assert tool["function"]["name"] == "record_answer"
    assert set(tool["function"]["parameters"]["properties"]["follow_up"]["enum"]) == {
        "none",
        *FOLLOW_UPS["trust"],
    }


@pytest.mark.parametrize(
    ("case", "args", "result"),
    [
        ({"step": "consent"}, {"agreed": True}, True),
        ({"step": "consent"}, {"agreed": "yes"}, False),  # flow.py takes only a real True
        ({"step": "consent"}, None, "reask"),
        ({"step": "age"}, {"age": 30}, 30),
        ({"step": "age"}, {"age": -1}, None),
        ({"step": "answer", "question": "trust"}, {"follow_up": "doubt"}, "doubt"),
        ({"step": "answer", "question": "trust"}, {"follow_up": "story"}, "none"),  # not trust's
        ({"step": "answer", "question": "trust"}, None, "repeat"),
    ],
)
def test_outcome_reads_args_like_the_flow(case, args, result):
    assert outcome(case, args, INTERVIEW) == result


def test_unclear_age_is_expected_as_no_age():
    assert expected({"step": "age", "expect": -1}) == [None]


def test_borderline_case_accepts_each_listed_label():
    accepted = expected({"step": "answer", "expect": ["how", "none"]})
    assert "how" in accepted and "none" in accepted and "unsure" not in accepted
