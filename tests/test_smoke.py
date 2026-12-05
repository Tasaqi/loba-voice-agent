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


async def test_http_session_closes_when_call_setup_fails(monkeypatch):
    from loba import bot as bot_module

    seen = []

    async def failing_setup(runner_args, http):
        seen.append(http)
        raise RuntimeError("turn model failed to load")

    monkeypatch.setattr(bot_module, "run_bot", failing_setup)
    with pytest.raises(RuntimeError):
        await bot_module.bot(None)
    assert seen[0].closed
