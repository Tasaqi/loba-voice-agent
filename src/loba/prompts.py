"""LLM task prompts for each interview step. Spoken wording comes from the profile.

Code (flow.py) speaks every line, follow-ups, re-asks and "please say that again" included: the
LLM only listens and calls a function (it is never allowed to answer in text), so each turn costs
one short LLM request.
"""

from loba.config import Profile


def consent(p: Profile) -> str:
    """Task for the consent step: record yes, no, or unclear (code then asks again)."""
    return (
        f'You greeted the respondent and asked: "{p.text.greeting_consent}" {p.consent_hint} '
        "Only a clear yes or no counts: call record_consent with yes or no. If they ask you to "
        "repeat, or the reply is unclear or cut off, call record_consent with unclear."
    )


def unheard(p: Profile) -> str:
    """Task for a caller turn STT could not transcribe: code says the scripted "please repeat"."""
    return "The respondent said something that was not recognized: call ask_again."


def age(p: Profile) -> str:
    """Task for the age step: record the age, or -1 when no clear number was given."""
    return (
        "You just asked the respondent's age. When they reply, call record_age with their age in "
        "years, without saying anything. If they give no clear number, including when they are "
        "unsure or ask you to repeat, call record_age with -1: never ask again on your own. Do "
        f"not comment on whether they qualify. {p.age_hint}"
    )


def answer(asked: str) -> str:
    """Task for an open question: record the answer once the caller has finished.

    Args:
        asked: The question just asked, so the LLM can repeat it word for word.
    """
    return (
        f'You just asked: "{asked}" Let them answer fully, then call record_answer. If they ask '
        "you to repeat the question, call record_answer with repeat true. If instead of answering "
        "they ask about the interview itself (why you ask, who you are, what it is for), call "
        "record_answer with asks_why true."
    )
