"""Tests for loba.record and loba.themes."""

import json
from types import SimpleNamespace

from loba.record import CallRecord, Turn, write_record
from loba.themes import extract_themes


def test_record_round_trips(tmp_path):
    record = CallRecord(profile="Lingala", outcome="completed", age=30)
    record.transcript.append(Turn(role="user", text="Ee, nalingi", language="lin", t=3.2))
    record.answers["trust"] = ["Nazali kotyela motema"]
    path = write_record(record, tmp_path)
    assert path.name == f"{record.call_id}.json"
    assert CallRecord.model_validate_json(path.read_text()) == record


def fake_client(reply=None, error=None):
    async def generate_content(**kwargs):
        if error:
            raise error
        return SimpleNamespace(text=reply)

    models = SimpleNamespace(generate_content=generate_content)
    return SimpleNamespace(aio=SimpleNamespace(models=models))


async def test_themes_parsed():
    client = fake_client(json.dumps(["trust in nurses", "side effects"]))
    assert await extract_themes({"q": ["a"]}, client, "m") == ["trust in nurses", "side effects"]


async def test_themes_empty_on_error():
    assert await extract_themes({"q": ["a"]}, fake_client(error=TimeoutError()), "m") == []
    assert await extract_themes({"q": ["a"]}, fake_client('{"not": "a list"}'), "m") == []


async def test_themes_skip_llm_without_answers():
    assert await extract_themes({}, fake_client(error=AssertionError("called")), "m") == []
