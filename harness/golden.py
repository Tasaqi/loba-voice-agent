"""Golden set for the LLM's one job: turning a caller's reply into a function call.

Each case in golden.yaml is one reply at one interview step, labelled with what flow.py should
receive: consent yes, no or re-ask; an age, or -1 when unclear; the follow-up an answer needs.
The request is the bot's own: same model, the role as system message, and the node's task
prompt, scripted line and function, all built by flow.Interview, so a prompt or profile change
is measured as it ships.

    uv run python -m harness.golden            # needs OPENAI_API_KEY; exits 1 on any miss
"""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import AsyncOpenAI

from loba.bot import LLM_MODEL
from loba.config import load_profile
from loba.flow import Interview, parse_age

GOLDEN = Path(__file__).with_name("golden.yaml")
NO_CALL = {"consent": "reask", "age": "no call", "answer": "repeat"}


def load(path: Path = GOLDEN) -> list[dict]:
    """Return every case as {step, say, expect}, plus question for the answer step."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [{"step": step, **case} for step, cases in data.items() for case in cases]


def node(interview: Interview, case: dict) -> dict:
    """The node the bot is in when the caller gives this reply."""
    p = interview.p
    if case["step"] == "consent":
        return interview.start()
    if case["step"] == "age":
        return interview._age_node(f"{p.text.thanks} {p.text.ask_age}")
    return interview._question_node([q.id for q in p.questions].index(case["question"]))


def request(role: str, node: dict, said: str) -> dict:
    """The chat completion the bot sends for this node after the caller says ``said``.

    shortcut: the node's turn only; a live call's context also holds the earlier turns. Add
    them if a case passes here and fails in a call.
    """
    return {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": role},
            *node["task_messages"],
            {"role": "assistant", "content": node["pre_actions"][0]["text"]},
            {"role": "user", "content": said},
        ],
        "tools": [
            {"type": "function", "function": f.to_function_schema().to_default_dict()}
            for f in node["functions"]
        ],
    }


def outcome(case: dict, args: dict | None, interview: Interview) -> object:
    """What flow.py makes of the function call (None when the LLM spoke instead)."""
    step = case["step"]
    if args is None:
        return NO_CALL[step]
    if step == "consent":
        return args.get("agreed") is True
    if step == "age":
        return parse_age(args.get("age"))
    kinds = next(q.follow_ups for q in interview.p.questions if q.id == case["question"])
    kind = str(args.get("follow_up"))
    return kind if kind in kinds else "none"


def expected(case: dict) -> list:
    """The outcomes that count as right; a borderline case lists more than one."""
    labels = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    return [parse_age(x) for x in labels] if case["step"] == "age" else labels


async def score(cases: list[dict], interview: Interview) -> list[object]:
    client = AsyncOpenAI()
    limit = asyncio.Semaphore(8)

    async def one(case: dict) -> object:
        async with limit:
            r = await client.chat.completions.create(
                **request(interview.p.role, node(interview, case), case["say"])
            )
        calls = r.choices[0].message.tool_calls
        return outcome(
            case, json.loads(calls[0].function.arguments or "{}") if calls else None, interview
        )

    return await asyncio.gather(*(one(c) for c in cases))


def main() -> int:
    load_dotenv()
    interview = Interview(load_profile())
    cases = load()
    got = asyncio.run(score(cases, interview))
    total, passed = Counter(), Counter()
    for case, g in zip(cases, got, strict=True):
        total[case["step"]] += 1
        if g in expected(case):
            passed[case["step"]] += 1
        else:
            print(f"MISS {case['step']:8} {case['say']!r}: expected {expected(case)!r}, got {g!r}")
    for step in total:
        print(f"{step:8} {passed[step]}/{total[step]}")
    print(f"{'all':8} {sum(passed.values())}/{len(cases)}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
