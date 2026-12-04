"""Tests for loba.flow: the interview rules, enforced in code, without audio or an LLM."""

from types import SimpleNamespace

import pytest

from loba.config import DEFAULT_PROFILE, load_profile
from loba.flow import Interview, after_age, after_answer, parse_age

PROFILE = load_profile(DEFAULT_PROFILE)


@pytest.fixture
def call():
    return Interview(PROFILE), SimpleNamespace(state={})


def says(node):
    """The exact line a node tells the LLM to say, with no room to reword or skip it."""
    task = node["task_messages"][0]["content"]
    assert task.startswith('Say exactly this and nothing else: "')
    return task.split('"')[1]


def end_text(node):
    assert node["pre_actions"][0]["type"] == "end_conversation"
    return node["pre_actions"][0]["text"]


async def test_no_consent_ends_politely(call):
    interview, fm = call
    _, node = await interview.record_consent({"agreed": False}, fm)
    assert end_text(node) == PROFILE.text.declined
    assert fm.state["outcome"] == "declined_consent"


async def test_consent_moves_to_age(call):
    interview, fm = call
    _, node = await interview.record_consent({"agreed": True}, fm)
    assert node["name"] == "age"


@pytest.mark.parametrize("age", [16, 17])
async def test_under_18_screened_out(call, age):
    interview, fm = call
    _, node = await interview.record_age({"age": age}, fm)
    assert end_text(node) == PROFILE.text.ineligible
    assert fm.state["outcome"] == "ineligible"


@pytest.mark.parametrize("age", [18, 30])
async def test_adult_continues(call, age):
    interview, fm = call
    _, node = await interview.record_age({"age": age}, fm)
    assert node["name"] == PROFILE.questions[0].id
    assert fm.state["age"] == age


async def test_unclear_age_reasks_then_ends(call):
    interview, fm = call
    for _ in range(PROFILE.max_age_retries):
        _, node = await interview.record_age({"age": -1}, fm)
        assert node["name"] == "age"
    _, node = await interview.record_age({"age": -1}, fm)
    assert end_text(node) == PROFILE.text.no_age
    assert fm.state["outcome"] == "no_age"


async def test_full_interview_caps_follow_ups(call):
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    asked = []
    node = None
    # The LLM asks for a follow-up after every answer; code must cap it.
    for _ in range(50):
        _, node = await interview.record_answer({"answer": "a", "wants_follow_up": True}, fm)
        asked.append(node["name"])
        if node["name"].startswith("end_"):
            break
    assert asked.count("follow_up") == PROFILE.max_follow_ups * len(PROFILE.questions)
    assert end_text(node) == PROFILE.text.close
    assert fm.state["outcome"] == "completed"
    per_question = 1 + PROFILE.max_follow_ups
    assert all(len(a) == per_question for a in fm.state["answers"].values())
    assert list(fm.state["answers"]) == [q.id for q in PROFILE.questions]


async def test_scripted_lines_are_given_word_for_word(call):
    """Every scripted line is given word for word: the LLM gets no freedom to drop one."""
    interview, fm = call
    t = PROFILE.text
    assert says(interview.start()) == t.greeting_consent
    _, node = await interview.record_consent({"agreed": True}, fm)
    assert says(node) == f"{t.thanks} {t.ask_age}"
    _, node = await interview.record_age({"age": -1}, fm)
    assert says(node) == t.reask_age
    _, node = await interview.record_age({"age": 30}, fm)
    for q in PROFILE.questions:
        assert says(node) == f"{t.thanks} {q.text}"
        _, node = await interview.record_answer({"answer": "a", "wants_follow_up": False}, fm)


def test_rules():
    assert after_age(None, 0, 1) == "reask"
    assert after_age(None, 1, 1) == "no_age"
    assert after_answer(0, True, 0, False) == "next_question"
    assert after_answer(0, False, 1, True) == "close"
    assert parse_age(True) is None
    assert parse_age("30") is None
    assert parse_age(30.0) == 30
    assert parse_age(0.5) is None  # implausible counts as unclear, not as a minor
