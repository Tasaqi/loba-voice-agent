"""LLM task prompts for each interview step. Spoken wording comes from the profile."""

from loba.config import Profile


def consent(p: Profile) -> str:
    return (
        f'Greet the respondent and ask for consent by saying exactly: "{p.text.greeting_consent}" '
        "Only a clear yes or no counts: call record_consent then. If they ask you to repeat, "
        f'or the reply is unclear or cut off, say exactly: "{p.text.reask_consent}"'
    )


def unheard(p: Profile) -> str:
    return (
        "The respondent said something that was not recognized. Briefly ask them, in "
        f"{p.language}, to say it again, and repeat your last question."
    )


def age(p: Profile, reask: bool) -> str:
    if reask:
        lead, line = "Their age was unclear. Ask again", p.text.reask_age
    else:
        lead, line = "Thank them briefly, then ask", p.text.ask_age
    return (
        f'{lead}, saying exactly: "{line}" '
        "When they reply, call record_age with their age in years. If they give no clear number, "
        "including when they are unsure or ask you to repeat, call record_age with -1: never ask "
        "again on your own. Do not comment on whether they qualify."
    )


def question(p: Profile, index: int) -> str:
    lead = "Thank them in a few words, then ask" if index else "Ask"
    return (
        f'{lead} this question exactly: "{p.questions[index].text}" '
        "Let them answer fully. Then call record_answer."
    )


def follow_up(p: Profile) -> str:
    return (
        f"Ask one short, natural follow-up in {p.language} about what they just said: ask them "
        "to explain more or give an example. Do not repeat the question. When they answer, "
        "call record_answer."
    )
