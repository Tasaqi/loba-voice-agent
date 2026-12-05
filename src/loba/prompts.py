"""LLM task prompts for each interview step. Spoken wording comes from the profile.

Every scripted line, follow-ups included, is spoken by code (flow.py), not the LLM: the LLM
only listens and calls a function, so each answer costs one short LLM request.
"""

from loba.config import Profile

SAY = 'Say exactly this and nothing else: "{}"'


def consent(p: Profile) -> str:
    return (
        f'You greeted the respondent and asked: "{p.text.greeting_consent}" Only a clear yes or '
        "no counts: then call record_consent without saying anything. If they ask you to repeat, "
        f"or the reply is unclear or cut off, {SAY.format(p.text.reask_consent)}"
    )


def unheard(p: Profile) -> str:
    return (
        "The respondent said something that was not recognized. Briefly ask them, in "
        f"{p.language}, to say it again, and repeat your last question."
    )


def age(p: Profile) -> str:
    return (
        "You just asked the respondent's age. When they reply, call record_age with their age in "
        "years, without saying anything. If they give no clear number, including when they are "
        "unsure or ask you to repeat, call record_age with -1: never ask again on your own. Do "
        "not comment on whether they qualify."
    )


def answer(asked: str) -> str:
    return (
        f'You just asked: "{asked}" Let them answer fully, then call record_answer without saying '
        "anything. If they ask you to repeat the question, say it again word for word."
    )
