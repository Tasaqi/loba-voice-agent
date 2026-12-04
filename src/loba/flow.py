"""Interview flow: consent, 18+ screen, open questions with capped follow-ups, warm close.

Two layers. The rule functions decide every transition and import nothing from Pipecat, so the
rules are enforced in code, not left to the LLM. Interview turns them into Pipecat Flows nodes:
the LLM only extracts facts (agreed? age? answer?) through function calls.
"""

from typing import Any, Literal

from pipecat.flows import FlowManager, FlowsFunctionSchema, NodeConfig

from loba import prompts
from loba.config import Profile

MIN_AGE = 18

Outcome = Literal[
    "completed", "declined_consent", "ineligible", "no_age", "provider_error", "disconnected"
]


def after_consent(agreed: bool) -> Literal["age", "declined"]:
    return "age" if agreed else "declined"


def after_age(
    age: int | None, retries: int, max_retries: int
) -> Literal["questions", "ineligible", "reask", "no_age"]:
    if age is None:
        return "reask" if retries < max_retries else "no_age"
    return "questions" if age >= MIN_AGE else "ineligible"


def after_answer(
    follow_ups_used: int, wants_follow_up: bool, max_follow_ups: int, is_last: bool
) -> Literal["follow_up", "next_question", "close"]:
    if wants_follow_up and follow_ups_used < max_follow_ups:
        return "follow_up"
    return "close" if is_last else "next_question"


def parse_age(value: Any) -> int | None:
    """The LLM sends -1 (or junk) for an unclear age; only a plausible age counts."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    age = int(value)
    return age if 0 < age < 120 else None


class Interview:
    """Builds the Flows nodes for one call. Answers and the outcome go in flow_manager.state."""

    def __init__(self, profile: Profile):
        self.p = profile

    def start(self) -> NodeConfig:
        return {
            "name": "consent",
            "role_message": self.p.role,
            "task_messages": [{"role": "developer", "content": prompts.consent(self.p)}],
            "functions": [
                FlowsFunctionSchema(
                    name="record_consent",
                    description="Record whether the respondent agrees to take part.",
                    properties={"agreed": {"type": "boolean"}},
                    required=["agreed"],
                    handler=self.record_consent,
                )
            ],
        }

    async def record_consent(self, args: dict, fm: FlowManager) -> tuple[None, NodeConfig]:
        agreed = args.get("agreed") is True
        fm.state["consent"] = agreed
        if after_consent(agreed) == "declined":
            return None, self._end(fm, "declined_consent", self.p.text.declined)
        return None, self._age_node(reask=False)

    async def record_age(self, args: dict, fm: FlowManager) -> tuple[None, NodeConfig]:
        age = parse_age(args.get("age"))
        retries = fm.state.get("age_retries", 0)
        match after_age(age, retries, self.p.max_age_retries):
            case "reask":
                fm.state["age_retries"] = retries + 1
                return None, self._age_node(reask=True)
            case "no_age":
                return None, self._end(fm, "no_age", self.p.text.no_age)
            case "ineligible":
                fm.state["age"] = age
                return None, self._end(fm, "ineligible", self.p.text.ineligible)
            case "questions":
                fm.state.update(age=age, q_index=0, follow_ups=0, answers={})
                return None, self._question_node(0)

    async def record_answer(self, args: dict, fm: FlowManager) -> tuple[None, NodeConfig]:
        i = fm.state["q_index"]
        fm.state["answers"].setdefault(self.p.questions[i].id, []).append(args.get("answer", ""))
        is_last = i == len(self.p.questions) - 1
        wants = args.get("wants_follow_up") is True
        match after_answer(fm.state["follow_ups"], wants, self.p.max_follow_ups, is_last):
            case "follow_up":
                fm.state["follow_ups"] += 1
                return None, self._answer_node("follow_up", prompts.follow_up(self.p))
            case "next_question":
                fm.state.update(q_index=i + 1, follow_ups=0)
                return None, self._question_node(i + 1)
            case "close":
                return None, self._end(fm, "completed", self.p.text.close)

    def _age_node(self, reask: bool) -> NodeConfig:
        return {
            "name": "age",
            "task_messages": [{"role": "developer", "content": prompts.age(self.p, reask)}],
            "functions": [
                FlowsFunctionSchema(
                    name="record_age",
                    description="Record the respondent's age in years.",
                    properties={
                        "age": {"type": "integer", "description": "Age in years, or -1 if unclear."}
                    },
                    required=["age"],
                    handler=self.record_age,
                )
            ],
        }

    def _question_node(self, index: int) -> NodeConfig:
        return self._answer_node(self.p.questions[index].id, prompts.question(self.p, index))

    def _answer_node(self, name: str, task: str) -> NodeConfig:
        return {
            "name": name,
            "task_messages": [{"role": "developer", "content": task}],
            "functions": [
                FlowsFunctionSchema(
                    name="record_answer",
                    description="Record the respondent's answer once they have finished.",
                    properties={
                        "answer": {
                            "type": "string",
                            "description": "Their answer, close to their own words.",
                        },
                        "wants_follow_up": {
                            "type": "boolean",
                            "description": "True if the answer was short or vague.",
                        },
                    },
                    required=["answer", "wants_follow_up"],
                    handler=self.record_answer,
                )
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
