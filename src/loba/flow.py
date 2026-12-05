"""Interview flow: consent, 18+ screen, open questions with capped follow-ups, warm close.

Two layers. The rule functions decide every transition and import nothing from Pipecat, so the
rules are enforced in code, not left to the LLM. Interview turns them into Pipecat Flows nodes:
the LLM only extracts facts (agreed? age? short answer?) through function calls.

The LLM never speaks. Every node forces a function call (the context's tool_choice is
"required", set in bot.py), and code speaks every line with the `say` action: the node's line,
the consent re-ask, a repeated question and the "please say that again" line (`ask_again`). So
no line the LLM writes reaches the caller, and a turn costs one LLM request: the function call.
Answers are the caller's transcribed words, not an LLM paraphrase.
"""

from typing import Any, Literal

from pipecat.flows import NO_RESPONSE, FlowManager, FlowsFunctionSchema, NodeConfig
from pipecat.frames.frames import LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame

from loba import prompts
from loba.config import FollowUp, Profile
from loba.record import Outcome

MIN_AGE = 18


def after_consent(
    answer: Any, retries: int, max_retries: int
) -> Literal["age", "declined", "reask", "no_consent"]:
    """Next step after the consent reply.

    Args:
        answer: The LLM's reading of the reply: ``yes``, ``no`` or ``unclear`` (junk is unclear).
        retries: How many times consent was already asked again.
        max_retries: The profile's limit on asking again.

    Returns:
        ``age`` for a yes, ``declined`` for a no, ``reask`` to ask again, or ``no_consent`` when
        the retries are used up.
    """
    if answer == "yes":
        return "age"
    if answer == "no":
        return "declined"
    return "reask" if retries < max_retries else "no_consent"


def after_age(
    age: int | None, retries: int, max_retries: int
) -> Literal["questions", "ineligible", "reask", "no_age"]:
    """Next step after the age reply.

    Args:
        age: The parsed age, or None when no clear age was given.
        retries: How many times the age was already asked again.
        max_retries: The profile's limit on asking again.

    Returns:
        ``questions`` for 18 and over, ``ineligible`` under 18, ``reask`` to ask again, or
        ``no_age`` when the retries are used up.
    """
    if age is None:
        return "reask" if retries < max_retries else "no_age"
    return "questions" if age >= MIN_AGE else "ineligible"


def after_answer(
    follow_ups_used: int, wants_follow_up: bool, max_follow_ups: int, is_last: bool
) -> Literal["follow_up", "next_question", "close"]:
    """Next step after an answer.

    Args:
        follow_ups_used: Follow-ups already asked for this question.
        wants_follow_up: Whether the LLM picked a follow-up for the answer.
        max_follow_ups: The profile's follow-up cap per question.
        is_last: Whether this was the last question.

    Returns:
        ``follow_up`` while under the cap, else ``close`` after the last question, else
        ``next_question``.
    """
    if wants_follow_up and follow_ups_used < max_follow_ups:
        return "follow_up"
    return "close" if is_last else "next_question"


def parse_age(value: Any) -> int | None:
    """Turn the LLM's age argument into an age.

    Args:
        value: The ``age`` argument; the LLM sends -1 (or junk) for an unclear age.

    Returns:
        The age when it is a number between 1 and 119, else None.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    age = int(value)
    return age if 0 < age < 120 else None


async def say(action: dict, fm: FlowManager) -> None:
    """Speak a scripted line as if the LLM had said it, without calling the LLM.

    Not Flows' tts_say: framed as LLM output, the line also reaches the context, the transcript
    and the text-mode evals, which only see LLM text.

    Args:
        action: The action config; ``text`` is the line to speak.
        fm: The flow manager whose worker queues the frames.
    """
    text = LLMTextFrame(action["text"])
    await fm.worker.queue_frames([LLMFullResponseStartFrame(), text, LLMFullResponseEndFrame()])


def caller_words(messages: list[dict]) -> str:
    """Return what the caller just said, word for word.

    Args:
        messages: The LLM context, oldest first.

    Returns:
        The caller's latest turn(s) after the last bot line, joined with spaces.
    """
    said: list[str] = []
    for m in reversed(messages):
        if m.get("role") == "tool" or m.get("tool_calls"):
            continue  # the function call that is being handled
        if m.get("role") != "user":
            break
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(part.get("text", "") for part in content)
        said.append(str(content or "").strip())
    return " ".join(reversed(said))


def cut_off(messages: list[dict], line: str) -> bool:
    """Return whether the caller talked over ``line`` before hearing all of it.

    An interrupted bot turn reaches the context as only the words that played, so a cut-off
    line is a strict word-for-word start of ``line``.

    Args:
        messages: The LLM context, oldest first.
        line: The scripted line the current node spoke.

    Returns:
        True if the bot's latest spoken text is a cut-off start of ``line``.
    """
    for m in reversed(messages):
        if m.get("role") == "assistant" and isinstance(m.get("content"), str):
            heard, full = m["content"].split(), line.split()
            return 0 < len(heard) < len(full) and full[: len(heard)] == heard
    return False


def speak(text: str) -> list[dict]:
    """Pre-actions that speak a scripted line with the ``say`` action."""
    return [{"type": "say", "text": text, "handler": say}]


class Interview:
    """Builds the Flows nodes for one call. Answers and the outcome go in flow_manager.state."""

    def __init__(self, profile: Profile):
        """Initialize the interview.

        Args:
            profile: The language profile with the lines and questions.
        """
        self.p = profile

    def start(self) -> NodeConfig:
        """Return the first node: greeting and consent."""
        return {
            "name": "consent",
            "role_message": self.p.role,
            "task_messages": [{"role": "developer", "content": prompts.consent(self.p)}],
            "pre_actions": speak(self.p.text.greeting_consent),
            "respond_immediately": False,
            "functions": [
                FlowsFunctionSchema(
                    name="record_consent",
                    description="Record whether the respondent agrees to take part.",
                    properties={"answer": {"type": "string", "enum": ["yes", "no", "unclear"]}},
                    required=["answer"],
                    handler=self.record_consent,
                ),
                self._ask_again(),
            ],
        }

    async def record_consent(self, args: dict, fm: FlowManager) -> tuple[None, Any]:
        """Handle ``record_consent``: go to the age question, ask again once, or close."""
        retries = fm.state.get("consent_retries", 0)
        match after_consent(args.get("answer"), retries, self.p.max_consent_retries):
            case "reask":
                fm.state["consent_retries"] = retries + 1
                await say({"text": self.p.text.reask_consent}, fm)
                return None, NO_RESPONSE
            case "age":
                fm.state["consent"] = True
                return None, self._age_node(f"{self.p.text.thanks} {self.p.text.ask_age}")
            case "declined":
                fm.state["consent"] = False
                return None, self._end(fm, "declined_consent", self.p.text.declined)
            case "no_consent":
                fm.state["consent"] = False
                return None, self._end(fm, "no_consent", self.p.text.declined)

    async def ask_again(self, args: dict, fm: FlowManager) -> tuple[None, Any]:
        """Handle ``ask_again``: say the scripted "please say that again", stay on this step."""
        await say({"text": self.p.text.unheard}, fm)
        return None, NO_RESPONSE

    def _ask_again(self) -> FlowsFunctionSchema:
        return FlowsFunctionSchema(
            name="ask_again",
            description="Call only when told the respondent's speech was not recognized.",
            properties={},
            required=[],
            handler=self.ask_again,
        )

    async def record_age(self, args: dict, fm: FlowManager) -> tuple[None, NodeConfig]:
        """Handle ``record_age``: start the questions, ask again, or close."""
        age = parse_age(args.get("age"))
        retries = fm.state.get("age_retries", 0)
        match after_age(age, retries, self.p.max_age_retries):
            case "reask":
                fm.state["age_retries"] = retries + 1
                return None, self._age_node(self.p.text.reask_age)
            case "no_age":
                return None, self._end(fm, "no_age", self.p.text.no_age)
            case "ineligible":
                fm.state["age"] = age
                return None, self._end(fm, "ineligible", self.p.text.ineligible)
            case "questions":
                fm.state.update(age=age, q_index=0, follow_ups=0, answers={})
                return None, self._question_node(0)

    async def record_answer(self, args: dict, fm: FlowManager) -> tuple[None, Any]:
        """Handle ``record_answer``: store the caller's words, then follow up, move on or close.

        A request to repeat stores nothing: the line just asked is said again. A question about
        the interview (asks_why) gets the scripted explanation, then the line again.
        """
        i = fm.state["q_index"]
        asks_why = args.get("asks_why") is True
        if args.get("repeat") is True or asks_why:
            q = self.p.questions[i]
            kind = fm.state.get("follow_up_kind") if fm.state["follow_ups"] else None
            line = q.follow_ups[kind].text if kind else self._question_line(i)
            await say({"text": f"{self.p.text.explain} {line}" if asks_why else line}, fm)
            return None, NO_RESPONSE
        context = fm.get_current_context()
        said = caller_words(context)
        unheard = fm.state["follow_ups"] == 0 and cut_off(context, self._question_line(i))
        if unheard and fm.state.get("reasked") != i:
            # A split answer: the caller kept talking over the next question, so it went
            # unheard. Their words finish the previous answer, and the question is asked again,
            # once: a caller who talks over it again is taken to be answering.
            fm.state["reasked"] = i
            if fm.state["answers"]:
                list(fm.state["answers"].values())[-1].append(said)
            return None, self._question_node(i)
        fm.state["answers"].setdefault(self.p.questions[i].id, []).append(said)
        is_last = i == len(self.p.questions) - 1
        options = self.p.questions[i].follow_ups
        kind = str(args.get("follow_up"))
        choice = options.get(kind)  # "none" or junk: no follow-up
        match after_answer(
            fm.state["follow_ups"], choice is not None, self.p.max_follow_ups, is_last
        ):
            case "follow_up":
                fm.state["follow_ups"] += 1
                fm.state["follow_up_kind"] = kind
                can_follow_up = fm.state["follow_ups"] < self.p.max_follow_ups
                return None, self._answer_node(
                    "follow_up", choice.text, options if can_follow_up else None
                )
            case "next_question":
                fm.state.update(q_index=i + 1, follow_ups=0)
                return None, self._question_node(i + 1)
            case "close":
                return None, self._end(fm, "completed", self.p.text.close)

    def _age_node(self, line: str) -> NodeConfig:
        return {
            "name": "age",
            "task_messages": [{"role": "developer", "content": prompts.age(self.p)}],
            "pre_actions": speak(line),
            "respond_immediately": False,
            "functions": [
                FlowsFunctionSchema(
                    name="record_age",
                    description="Record the respondent's age in years.",
                    properties={
                        "age": {"type": "integer", "description": "Age in years, or -1 if unclear."}
                    },
                    required=["age"],
                    handler=self.record_age,
                ),
                self._ask_again(),
            ],
        }

    def _question_line(self, index: int) -> str:
        return f"{self.p.text.thanks} {self.p.questions[index].text}"

    def _question_node(self, index: int) -> NodeConfig:
        line = self._question_line(index)
        q = self.p.questions[index]
        return self._answer_node(q.id, line, q.follow_ups if self.p.max_follow_ups > 0 else None)

    def _answer_node(self, name: str, line: str, options: dict[str, FollowUp] | None) -> NodeConfig:
        # The LLM picks a scripted follow-up by the kind of answer; code speaks it. At the cap
        # (options empty) the field is gone, so the LLM isn't asked a question code would ignore.
        kinds = "; ".join(f"{k}: {o.when}" for k, o in (options or {}).items())
        follow_up = {
            "follow_up": {
                "type": "string",
                "enum": ["none", *(options or {})],
                "description": (
                    "none only if the answer runs to more than one sentence and already says "
                    "why or how, even if a follow-up would also fit. A single short sentence, "
                    "even one that names a worry or something that happened, gets the "
                    f"follow-up that fits it. {kinds}"
                ),
            }
        }
        not_an_answer = {
            "repeat": {
                "type": "boolean",
                "description": "True if they asked to hear the question again, not answering.",
            },
            "asks_why": {
                "type": "boolean",
                "description": (
                    "True if, instead of answering, they ask about the interview itself: why "
                    "you ask, who you are, what it is for."
                ),
            },
        }
        return {
            "name": name,
            "task_messages": [{"role": "developer", "content": prompts.answer(line)}],
            "pre_actions": speak(line),
            "respond_immediately": False,
            "functions": [
                FlowsFunctionSchema(
                    name="record_answer",
                    description=(
                        "Call when the respondent has finished answering, asks to hear the "
                        "question again, or asks about the interview."
                    ),
                    properties={**(follow_up if options else {}), **not_an_answer},
                    required=list(follow_up) if options else [],
                    handler=self.record_answer,
                ),
                self._ask_again(),
            ],
        }

    def _end(self, fm: FlowManager, outcome: Outcome, text: str) -> NodeConfig:
        fm.state["outcome"] = outcome
        return {
            "name": f"end_{outcome}",
            "task_messages": [],
            "functions": [],
            "respond_immediately": False,
            "pre_actions": [{"type": "end_conversation", "text": text}],
        }
