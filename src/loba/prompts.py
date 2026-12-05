"""LLM task prompts for each interview step. Spoken wording comes from the profile.

Code (flow.py) speaks every scripted line, follow-ups included: the LLM only listens and calls
a function, so each answer costs one short LLM request. The LLM itself speaks only two fixed
lines, word for word: the consent re-ask and "please say that again".
"""

from loba.config import Profile

SAY = 'Say exactly this and nothing else: "{}"'


def consent(p: Profile) -> str:
    """Task for the consent step: record a clear yes or no, or say the scripted re-ask."""
    return (
        f'You greeted the respondent and asked: "{p.text.greeting_consent}" {p.consent_hint} '
        "Only a clear yes or no counts: then call record_consent without saying anything. "
        "If they ask you to repeat, or the reply is unclear or cut off: "
        + SAY.format(p.text.reask_consent)
    )


def unheard(p: Profile) -> str:
    """Task for a caller turn STT could not transcribe: say the scripted "please repeat"."""
    return f"The respondent said something that was not recognized. {SAY.format(p.text.unheard)}"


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
        f'You just asked: "{asked}" Let them answer fully, then call record_answer without saying '
        "anything. If they ask you to repeat the question, say it again word for word."
    )
