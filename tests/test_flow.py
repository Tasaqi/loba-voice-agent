"""Tests for loba.flow: the interview rules, enforced in code, without audio or an LLM."""

from types import SimpleNamespace

import pytest
from pipecat.flows import NO_RESPONSE
from pipecat.frames.frames import LLMTextFrame

from loba.config import DEFAULT_PROFILE, load_profile
from loba.flow import (
    Interview,
    after_age,
    after_answer,
    after_consent,
    caller_words,
    cut_off,
    parse_age,
)

PROFILE = load_profile(DEFAULT_PROFILE)


@pytest.fixture
def call():
    context = [{"role": "user", "content": "a"}]
    spoken: list[str] = []

    async def queue_frames(frames):
        spoken.extend(f.text for f in frames if isinstance(f, LLMTextFrame))

    worker = SimpleNamespace(queue_frames=queue_frames, spoken=spoken)
    fm = SimpleNamespace(state={}, get_current_context=lambda: context, worker=worker)
    return Interview(PROFILE), fm


def says(node):
    """The line a node speaks from code, word for word, before the LLM hears the reply."""
    (action,) = node["pre_actions"]
    assert action["type"] == "say"
    assert node["respond_immediately"] is False  # no LLM request to speak it
    return action["text"]


def end_text(node):
    assert node["pre_actions"][0]["type"] == "end_conversation"
    return node["pre_actions"][0]["text"]


async def test_no_consent_ends_politely(call):
    interview, fm = call
    _, node = await interview.record_consent({"answer": "no"}, fm)
    assert end_text(node) == PROFILE.text.declined
    assert fm.state["outcome"] == "declined_consent"


async def test_consent_moves_to_age(call):
    interview, fm = call
    _, node = await interview.record_consent({"answer": "yes"}, fm)
    assert node["name"] == "age"


async def test_unclear_consent_reasks_once_then_ends(call):
    """Code speaks the re-ask and stays on the step; a second unclear reply ends the call."""
    interview, fm = call
    for _ in range(PROFILE.max_consent_retries):
        _, node = await interview.record_consent({"answer": "unclear"}, fm)
        assert node is NO_RESPONSE
    assert fm.worker.spoken == [PROFILE.text.reask_consent] * PROFILE.max_consent_retries
    _, node = await interview.record_consent({"answer": "unclear"}, fm)
    assert end_text(node) == PROFILE.text.declined
    assert fm.state["outcome"] == "no_consent"
    assert fm.state["consent"] is False


async def test_ask_again_says_the_scripted_line_and_stays(call):
    interview, fm = call
    assert await interview.ask_again({}, fm) == (None, NO_RESPONSE)
    assert fm.worker.spoken == [PROFILE.text.unheard]


def test_every_step_that_listens_offers_ask_again(call):
    interview, _ = call
    nodes = [interview.start(), interview._age_node("x"), interview._question_node(0)]
    nodes.append(interview._answer_node("follow_up", "x", None))
    assert all("ask_again" in [f.name for f in n["functions"]] for n in nodes)


async def test_repeat_says_the_question_again_and_stores_nothing(call):
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    _, node = await interview.record_answer({"repeat": True, "follow_up": "none"}, fm)
    assert node is NO_RESPONSE
    assert fm.worker.spoken == [f"{PROFILE.text.thanks} {PROFILE.questions[0].text}"]
    assert fm.state["answers"] == {}


async def test_asks_why_explains_then_asks_again_and_stores_nothing(call):
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    _, node = await interview.record_answer({"asks_why": True, "follow_up": "doubt"}, fm)
    assert node is NO_RESPONSE
    line = f"{PROFILE.text.thanks} {PROFILE.questions[0].text}"
    assert fm.worker.spoken == [f"{PROFILE.text.explain} {line}"]
    assert fm.state["answers"] == {}


async def test_repeat_after_a_follow_up_says_the_follow_up(call):
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    kind = list(PROFILE.questions[0].follow_ups)[-1]
    await interview.record_answer({"follow_up": kind}, fm)
    await interview.record_answer({"repeat": True}, fm)
    assert fm.worker.spoken == [PROFILE.questions[0].follow_ups[kind].text]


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
        kind = next(iter(PROFILE.questions[fm.state["q_index"]].follow_ups))
        _, node = await interview.record_answer({"follow_up": kind}, fm)
        asked.append(node["name"])
        if node["name"].startswith("end_"):
            break
    assert asked.count("follow_up") == PROFILE.max_follow_ups * len(PROFILE.questions)
    assert end_text(node) == PROFILE.text.close
    assert fm.state["outcome"] == "completed"
    per_question = 1 + PROFILE.max_follow_ups
    assert all(a == ["a"] * per_question for a in fm.state["answers"].values())
    assert list(fm.state["answers"]) == [q.id for q in PROFILE.questions]


async def test_scripted_lines_are_given_word_for_word(call):
    """Every scripted line is spoken by code, word for word: the LLM can't reword or drop one."""
    interview, fm = call
    t = PROFILE.text
    assert says(interview.start()) == t.greeting_consent
    _, node = await interview.record_consent({"answer": "yes"}, fm)
    assert says(node) == f"{t.thanks} {t.ask_age}"
    _, node = await interview.record_age({"age": -1}, fm)
    assert says(node) == t.reask_age
    _, node = await interview.record_age({"age": 30}, fm)
    for q in PROFILE.questions:
        assert says(node) == f"{t.thanks} {q.text}"
        _, node = await interview.record_answer({"follow_up": "none"}, fm)


@pytest.mark.parametrize("kind", list(PROFILE.questions[0].follow_ups))
async def test_follow_up_fits_the_answer(call, kind):
    """The LLM picks the kind of follow-up; code speaks that one, word for word."""
    interview, fm = call
    _, node = await interview.record_age({"age": 30}, fm)
    offered = node["functions"][0].properties["follow_up"]["enum"]
    assert offered == ["none", *PROFILE.questions[0].follow_ups]
    _, node = await interview.record_answer({"follow_up": kind}, fm)
    assert node["name"] == "follow_up"
    assert says(node) == PROFILE.questions[0].follow_ups[kind].text
    # At the cap the LLM is not offered a follow-up it would pick for nothing.
    assert set(node["functions"][0].properties) == {"repeat", "asks_why"}


@pytest.mark.parametrize("pick", ["none", "made_up", ["reason"], None])
async def test_no_or_unknown_follow_up_moves_on(call, pick):
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    _, node = await interview.record_answer({"follow_up": pick}, fm)
    assert node["name"] == PROFILE.questions[1].id


async def test_question_talked_over_is_asked_again(call):
    """A split answer cuts the next question off after "Matondi.": the caller never heard it."""
    interview, fm = call
    await interview.record_age({"age": 30}, fm)
    await interview.record_answer({"follow_up": "none"}, fm)  # first answer: "a"
    q1, q2 = PROFILE.questions[1], PROFILE.questions[2]
    line = f"{PROFILE.text.thanks} {q1.text}"
    context = [
        {"role": "assistant", "content": PROFILE.text.thanks},
        {"role": "user", "content": "b"},
    ]
    fm.get_current_context = lambda: context
    _, node = await interview.record_answer({"follow_up": "none"}, fm)
    assert says(node) == line
    assert fm.state["answers"] == {PROFILE.questions[0].id: ["a", "b"]}
    # Talked over again: asked only once, so the reply now counts as the answer.
    _, node = await interview.record_answer({"follow_up": "none"}, fm)
    assert node["name"] == q2.id
    assert fm.state["answers"][q1.id] == ["b"]


def test_please_repeat_line_is_no_cut_off_question():
    line = f"{PROFILE.text.thanks} {PROFILE.questions[1].text}"
    assert cut_off([{"role": "assistant", "content": PROFILE.text.thanks}], line)
    assert not cut_off([{"role": "assistant", "content": PROFILE.text.unheard}], line)
    assert not cut_off([{"role": "assistant", "content": line}], line)


def test_answer_is_the_callers_own_words():
    context = [
        {"role": "assistant", "content": "Matondi. Ozali na mitungisi?"},
        {"role": "user", "content": "Ee, nabangaka fièvre."},  # a turn split in two
        {"role": "user", "content": [{"type": "text", "text": "Mwana ya voisin azwaki fièvre."}]},
        {"role": "assistant", "tool_calls": [{"id": "1"}]},  # the record_answer call itself
        {"role": "tool", "content": "..."},
    ]
    assert caller_words(context) == "Ee, nabangaka fièvre. Mwana ya voisin azwaki fièvre."


def test_rules():
    assert after_consent("yes", 0, 1) == "age"
    assert after_consent("no", 0, 1) == "declined"
    assert after_consent("unclear", 0, 1) == "reask"
    assert after_consent(True, 1, 1) == "no_consent"  # junk is unclear
    assert after_age(None, 0, 1) == "reask"
    assert after_age(None, 1, 1) == "no_age"
    assert after_answer(0, True, 0, False) == "next_question"
    assert after_answer(0, False, 1, True) == "close"
    assert parse_age(True) is None
    assert parse_age("30") is None
    assert parse_age(30.0) == 30
    assert parse_age(0.5) is None  # implausible counts as unclear, not as a minor
