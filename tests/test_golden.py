"""The golden set is well formed and is scored the way flow.py reads a function call. No keys."""

import json

import pytest

from harness.golden import expected, load, outcome, request
from loba.config import load_profile
from loba.flow import Interview

INTERVIEW = Interview(load_profile())
HISTORY, CASES = load()
P = INTERVIEW.p
FOLLOW_UPS = {q.id: set(q.follow_ups) for q in P.questions}
STEPS = {"consent", "consent_retry", "age", "age_retry", "answer", "follow_up"}


def calls(r: dict) -> list[tuple[str, dict]]:
    """The finished function calls in a request's context, oldest first."""
    return [
        (c["function"]["name"], json.loads(c["function"]["arguments"]))
        for m in r["messages"]
        for c in m.get("tool_calls", [])
    ]


def case(step: str, **match) -> dict:
    return next(c for c in CASES if c["step"] == step and match.items() <= c.items())


def test_every_step_has_cases():
    assert {c["step"] for c in CASES} == STEPS
    assert len(CASES) >= 70


def test_history_covers_every_question_before_the_last():
    assert {"consent", "age"} | {q.id for q in P.questions[:-1]} <= HISTORY.keys()


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['step']}:{c['say'][:30]}")
def test_label_is_one_the_flow_can_produce(case):
    assert case["say"].strip()
    labels = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    assert labels
    for label in labels:
        match case["step"]:
            case "consent" | "consent_retry":
                assert label in (True, False, "unclear")
            case "age" | "age_retry":
                assert isinstance(label, int)
            case "answer":
                assert label in FOLLOW_UPS[case["question"]] | {"none", "repeat", "asks_why"}
            case "follow_up":
                assert label in ("recorded", "repeat", "asks_why")
    if case["step"] == "follow_up":
        assert case["kind"] in FOLLOW_UPS[case["question"]]
    if case["step"].endswith(("_retry", "follow_up")):
        assert case["first"].strip()


def test_answer_comes_after_the_call_so_far():
    c = case("answer", question="trust")
    r = request(INTERVIEW, HISTORY, c)
    assert r["messages"][0] == {"role": "system", "content": P.role}
    assert [name for name, _ in calls(r)] == ["record_consent", "record_age", "record_answer"]
    assert "Ozali kotyela mangwele" in r["messages"][-2]["content"]
    assert r["messages"][-1] == {"role": "user", "content": c["say"]}
    assert r["tool_choice"] == "required"
    tool, ask_again = r["tools"]
    assert (tool["function"]["name"], ask_again["function"]["name"]) == (
        "record_answer",
        "ask_again",
    )
    enum = tool["function"]["parameters"]["properties"]["follow_up"]["enum"]
    assert set(enum) == {"none", *FOLLOW_UPS["trust"]}


def test_first_step_has_no_history():
    r = request(INTERVIEW, HISTORY, case("consent"))
    assert calls(r) == []
    assert [m["role"] for m in r["messages"]] == ["system", "developer", "assistant", "user"]


def test_consent_retry_follows_an_unclear_reply_and_the_re_ask():
    c = case("consent_retry")
    r = request(INTERVIEW, HISTORY, c)
    assert calls(r) == [("record_consent", {"answer": "unclear"})]
    assert r["messages"][-2:] == [
        {"role": "assistant", "content": P.text.reask_consent},
        {"role": "user", "content": c["say"]},
    ]


def test_age_retry_follows_an_unclear_age_and_the_re_ask():
    r = request(INTERVIEW, HISTORY, case("age_retry"))
    assert calls(r)[-1] == ("record_age", {"age": -1})
    assert r["messages"][-2] == {"role": "assistant", "content": P.text.reask_age}


def test_follow_up_offers_no_further_follow_up():
    c = case("follow_up", question="trust", kind="example")
    r = request(INTERVIEW, HISTORY, c)
    assert calls(r)[-1] == ("record_answer", {"follow_up": "example"})
    trust = next(q for q in P.questions if q.id == "trust")
    assert r["messages"][-2] == {"role": "assistant", "content": trust.follow_ups["example"].text}
    assert set(r["tools"][0]["function"]["parameters"]["properties"]) == {"repeat", "asks_why"}


TRUST = {"step": "answer", "question": "trust"}


@pytest.mark.parametrize(
    ("case", "name", "args", "result"),
    [
        ({"step": "consent"}, "record_consent", {"answer": "yes"}, True),
        ({"step": "consent"}, "record_consent", {"answer": "no"}, False),
        ({"step": "consent_retry"}, "record_consent", {"answer": "maybe"}, "unclear"),  # junk
        ({"step": "age"}, "record_age", {"age": 30}, 30),
        ({"step": "age_retry"}, "record_age", {"age": -1}, None),
        (TRUST, "record_answer", {"follow_up": "doubt"}, "doubt"),
        (TRUST, "record_answer", {"follow_up": "story"}, "none"),  # not one of trust's
        (TRUST, "record_answer", {"follow_up": "none", "repeat": True}, "repeat"),
        ({"step": "follow_up"}, "record_answer", {}, "recorded"),
        ({"step": "follow_up"}, "record_answer", {"repeat": True}, "repeat"),
        (TRUST, "record_answer", {"follow_up": "doubt", "asks_why": True}, "asks_why"),
        (TRUST, "ask_again", {}, "ask_again"),  # the replies are all transcribed: a miss
        (TRUST, None, {}, "no call"),
    ],
)
def test_outcome_reads_the_call_like_the_flow(case, name, args, result):
    assert outcome(case, name, args, INTERVIEW) == result


def test_unclear_age_is_expected_as_no_age():
    assert expected({"step": "age_retry", "expect": -1}) == [None]


def test_borderline_case_accepts_each_listed_label():
    accepted = expected({"step": "answer", "expect": ["how", "none"]})
    assert "how" in accepted and "none" in accepted and "unsure" not in accepted
