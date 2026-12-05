"""Golden set for the LLM's one job: turning a caller's reply into a function call.

Each case in golden.yaml is one reply at one interview step, labelled with what flow.py should
receive: consent yes, no or re-ask; an age, or -1 when unclear; the follow-up an answer needs.
The request is the bot's own: same model, the role as system message, and the context a live
call has by then (the earlier turns from golden.yaml's history, then the node's task prompt and
scripted line), with nodes built by flow.Interview, so a prompt or profile change is measured
as it ships.

The retry steps start from an earlier reply in the same step (`first`): consent_retry after
the re-ask, age_retry after the age is asked again, follow_up after the follow-up `kind`.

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
ACK = json.dumps({"status": "acknowledged"})  # what a finished Flows function call leaves


def load(path: Path = GOLDEN) -> tuple[dict, list[dict]]:
    """Return the history and every case as {step, say, expect}, plus the step's own fields."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    history = data.pop("history")
    return history, [{"step": step, **case} for step, cases in data.items() for case in cases]


def opening(node: dict) -> list[dict]:
    """A node as the context gets it: its task prompt, then the line the bot spoke."""
    return [
        *node["task_messages"],
        {"role": "assistant", "content": node["pre_actions"][0]["text"]},
    ]


def turn(node: dict, said: str, args: dict, n: int) -> list[dict]:
    """A finished turn: the node, the caller's reply, the function call and its result."""
    call = {"id": f"call_{n}", "type": "function"}
    call["function"] = {"name": node["functions"][0].name, "arguments": json.dumps(args)}
    return [
        *opening(node),
        {"role": "user", "content": said},
        {"role": "assistant", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": call["id"], "content": ACK},
    ]


def context(interview: Interview, history: dict, case: dict) -> tuple[list[dict], dict]:
    """The messages after the system role when the caller gives this reply, and the node."""
    p, step = interview.p, case["step"]
    said = {"role": "user", "content": case["say"]}
    node = interview.start()
    if step == "consent":
        return [*opening(node), said], node
    if step == "consent_retry":
        unclear = turn(node, case["first"], {"answer": "unclear"}, 0)
        re_ask = {"role": "assistant", "content": p.text.reask_consent}  # spoken by code
        return [*unclear, re_ask, said], node

    done = turn(node, history["consent"]["say"], history["consent"]["args"], 0)
    node = interview._age_node(f"{p.text.thanks} {p.text.ask_age}")
    if step.startswith("age"):
        if step == "age_retry":
            done += turn(node, case["first"], {"age": -1}, 1)
            node = interview._age_node(p.text.reask_age)
        return [*done, *opening(node), said], node

    done += turn(node, history["age"]["say"], history["age"]["args"], 1)
    ids = [q.id for q in p.questions]
    i = ids.index(case["question"])
    for j in range(i):
        done += turn(
            interview._question_node(j), history[ids[j]]["say"], history[ids[j]]["args"], 2 + j
        )
    node = interview._question_node(i)
    if step == "follow_up":
        done += turn(node, case["first"], {"follow_up": case["kind"]}, 2 + i)
        # At the cap of one follow-up, the follow-up node offers no further choice.
        node = interview._answer_node(
            "follow_up", p.questions[i].follow_ups[case["kind"]].text, None
        )
    return [*done, *opening(node), said], node


def request(interview: Interview, history: dict, case: dict) -> dict:
    """The chat completion the bot sends when the caller gives this reply."""
    messages, node = context(interview, history, case)
    return {
        "model": LLM_MODEL,
        "messages": [{"role": "system", "content": interview.p.role}, *messages],
        "tools": [
            {"type": "function", "function": f.to_function_schema().to_default_dict()}
            for f in node["functions"]
        ],
        "tool_choice": "required",  # as bot.py sets it: the LLM may only call a function
    }


def outcome(case: dict, name: str | None, args: dict, interview: Interview) -> object:
    """What flow.py makes of the function call ``name`` (None when the LLM spoke instead)."""
    step = case["step"]
    if name is None or name == "ask_again":
        return name or "no call"  # every case is a transcribed reply: neither is right
    if step.startswith("consent"):
        return {"yes": True, "no": False}.get(args.get("answer"), "unclear")
    if step.startswith("age"):
        return parse_age(args.get("age"))
    if args.get("repeat") is True:
        return "repeat"
    if args.get("asks_why") is True:
        return "asks_why"
    if step == "follow_up":
        return "recorded"
    kinds = next(q.follow_ups for q in interview.p.questions if q.id == case["question"])
    kind = str(args.get("follow_up"))
    return kind if kind in kinds else "none"


def expected(case: dict) -> list:
    """The outcomes that count as right; a borderline case lists more than one."""
    labels = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    return [parse_age(x) for x in labels] if case["step"].startswith("age") else labels


async def score(cases: list[dict], history: dict, interview: Interview) -> list[object]:
    client = AsyncOpenAI()
    limit = asyncio.Semaphore(8)

    async def one(case: dict) -> object:
        async with limit:
            r = await client.chat.completions.create(**request(interview, history, case))
        calls = r.choices[0].message.tool_calls
        if not calls:
            return outcome(case, None, {}, interview)
        fn = calls[0].function
        return outcome(case, fn.name, json.loads(fn.arguments or "{}"), interview)

    return await asyncio.gather(*(one(c) for c in cases))


def main() -> int:
    load_dotenv()
    interview = Interview(load_profile())
    history, cases = load()
    got = asyncio.run(score(cases, history, interview))
    total, passed = Counter(), Counter()
    for case, g in zip(cases, got, strict=True):
        total[case["step"]] += 1
        if g in expected(case):
            passed[case["step"]] += 1
        else:
            print(f"MISS {case['step']:13} {case['say']!r}: expected {expected(case)!r}, got {g!r}")
    for step in total:
        print(f"{step:13} {passed[step]}/{total[step]}")
    print(f"{'all':13} {sum(passed.values())}/{len(cases)}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
