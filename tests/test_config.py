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


def test_reasks_use_scripted_lines():
    """Re-asks are spoken word for word from the profile, never improvised by the LLM."""
    p = load_profile(DEFAULT_PROFILE)
    assert p.text.reask_consent in prompts.consent(p)
    assert p.text.reask_age in prompts.age(p, reask=True)
    assert p.text.reask_age not in prompts.age(p, reask=False)
