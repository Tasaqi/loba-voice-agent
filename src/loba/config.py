"""Load and validate a language profile (config/<language>.yaml).

Everything language-specific lives in the profile, so adding a language is a new YAML file.
"""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PROFILE = "config/lingala.yaml"


class _Strict(BaseModel):
    """A frozen model that rejects unknown keys, so a typo in the YAML fails at load."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class FollowUp(_Strict):
    """A scripted follow-up for one kind of answer.

    Parameters:
        when: The kind of answer it fits, in English, for the LLM that picks it.
        text: The follow-up, spoken word for word.
    """

    when: str
    text: str


class Question(_Strict):
    """One open interview question.

    Parameters:
        id: Key for the answer in the call record.
        text: The question, spoken word for word.
        follow_ups: Follow-ups by kind; the LLM picks the one that fits the answer, or none.
    """

    id: str
    text: str
    follow_ups: dict[str, FollowUp] = Field(min_length=1)


class Texts(_Strict):
    """Lines the bot speaks word for word.

    Parameters:
        greeting_consent: Greeting and request for consent.
        reask_consent: Asked when the consent reply is unclear.
        thanks: Spoken before the age question and each interview question.
        ask_age: The age question.
        reask_age: Asked when no clear age was given.
        unheard: Asked when speech could not be transcribed.
        declined: Close when consent is refused.
        ineligible: Close for a caller under 18.
        no_age: Close when no age was given after the retries.
        close: Warm close after the last answer.
        explain: Why the interview asks, said when the caller asks instead of answering.
        apology: Spoken before ending the call on a provider error.
    """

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
    explain: str
    apology: str


class Profile(_Strict):
    """Everything language-specific about the interview.

    Parameters:
        language: Human-readable name, used in the prompts.
        language_code: ISO 639-1 code for STT and TTS.
        stt_secondary_languages: Other languages STT accepts within a turn.
        tts_model: ElevenLabs TTS model id.
        min_words_interrupt: Words the caller must say to interrupt the bot.
        max_turn_wait_secs: Silence before Smart Turn ends the caller's turn.
        max_consent_retries: How many times an unclear consent reply is asked again.
        max_age_retries: How many times the age question is asked again.
        max_follow_ups: Follow-ups per question.
        consent_hint: English note on the yes and no words, for reading the consent reply.
        age_hint: English note on the number words, for reading the age.
        role: System instruction for the LLM.
        text: Fixed lines the bot speaks.
        questions: The open interview questions, in order.
    """

    language: str
    language_code: str
    stt_secondary_languages: list[str] = []
    tts_model: str
    min_words_interrupt: int = Field(ge=1)
    max_turn_wait_secs: float = Field(gt=0)
    max_consent_retries: int = Field(ge=0)
    max_age_retries: int = Field(ge=0)
    max_follow_ups: int = Field(ge=0)
    consent_hint: str
    age_hint: str
    role: str
    text: Texts
    questions: list[Question] = Field(min_length=1)


def load_profile(path: str | Path | None = None) -> Profile:
    """Load and validate a language profile.

    Args:
        path: The YAML file to load. Defaults to ``$LOBA_PROFILE``, then the Lingala profile.

    Returns:
        The validated profile.

    Raises:
        pydantic.ValidationError: If the file has a missing, unknown or invalid key.
    """
    path = Path(path or os.getenv("LOBA_PROFILE") or DEFAULT_PROFILE)
    return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
