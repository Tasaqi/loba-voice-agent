"""Tests for loba.config."""

import pytest
import yaml
from pydantic import ValidationError

from loba import prompts
from loba.config import DEFAULT_PROFILE, load_profile


def test_shipped_profile_loads():
    p = load_profile(DEFAULT_PROFILE)
    assert p.language_code == "ln"
    assert len(p.questions) >= 3


def test_env_selects_profile(tmp_path, monkeypatch):
    data = yaml.safe_load(open(DEFAULT_PROFILE, encoding="utf-8"))
    data["language"] = "Zulu"
    path = tmp_path / "zulu.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("LOBA_PROFILE", str(path))
    assert load_profile().language == "Zulu"


def test_unknown_key_rejected(tmp_path):
    data = yaml.safe_load(open(DEFAULT_PROFILE, encoding="utf-8"))
    data["typo_key"] = 1
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_profile(path)


def test_prompts_never_ask_the_llm_to_speak():
    """Code speaks every line, so no prompt carries a line for the LLM to say."""
    p = load_profile(DEFAULT_PROFILE)
    for prompt in (prompts.consent(p), prompts.unheard(p), prompts.age(p)):
        assert p.text.reask_consent not in prompt and p.text.unheard not in prompt
    assert "ask_again" in prompts.unheard(p)


def test_reading_hints_reach_the_prompts():
    """Lingala yes/no and number words come from the profile, not from code."""
    p = load_profile(DEFAULT_PROFILE)
    assert p.consent_hint in prompts.consent(p)
    assert p.age_hint in prompts.age(p)
