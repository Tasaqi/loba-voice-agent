"""Load and validate a language profile (config/<language>.yaml).

Everything language-specific lives in the profile, so adding a language is a new YAML file.
"""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PROFILE = "config/lingala.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Question(_Strict):
    id: str
    text: str
    follow_up: str  # asked once if the answer is short or vague


class Texts(_Strict):
    """Lines the bot speaks word for word."""

    greeting_consent: str
    reask_consent: str
    thanks: str
    ask_age: str
    reask_age: str
    unheard: str
    declined: str
    ineligible: str
    no_age: str
    close: str
    apology: str


class Profile(_Strict):
    language: str  # human name, used in the system prompt
    language_code: str  # ISO 639-1, for STT and TTS
    stt_secondary_languages: list[str] = []
    tts_model: str
    min_words_interrupt: int = Field(ge=1)
    max_turn_wait_secs: float = Field(gt=0)
    max_age_retries: int = Field(ge=0)
    max_follow_ups: int = Field(ge=0)
    role: str
    text: Texts
    questions: list[Question] = Field(min_length=1)


def load_profile(path: str | Path | None = None) -> Profile:
    """Load the profile at path, else $LOBA_PROFILE, else the Lingala profile."""
    path = Path(path or os.getenv("LOBA_PROFILE") or DEFAULT_PROFILE)
    return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
