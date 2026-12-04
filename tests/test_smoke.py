"""Smoke tests: the package imports and the bot fails clearly without keys."""

import pytest

import loba
from loba.bot import REQUIRED_ENV, require_env


def test_package_imports():
    assert loba.__doc__


def test_require_env_names_missing_keys(monkeypatch):
    for key in REQUIRED_ENV:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        require_env()


def test_require_env_returns_keys(monkeypatch):
    for key in REQUIRED_ENV:
        monkeypatch.setenv(key, "x")
    assert require_env() == dict.fromkeys(REQUIRED_ENV, "x")
