"""LLM task prompts for each interview step. Spoken wording comes from the profile."""

from loba.config import Profile

# The bot must say scripted lines word for word: an instruction with any freedom ("thank them,
# then ask") once let the LLM drop a question. The hesitant_caller eval checks every question.
SAY = 'Say exactly this and nothing else: "{}"'


def consent(p: Profile) -> str:
    return (
        f"{SAY.format(p.text.greeting_consent)} Only a clear yes or no counts: then call "
        "record_consent without saying anything. If they ask you to repeat, or the reply is "
        f"unclear or cut off, {SAY.format(p.text.reask_consent)}"
    )


def unheard(p: Profile) -> str:
    return (
        "The respondent said something that was not recognized. Briefly ask them, in "
        f"{p.language}, to say it again, and repeat your last question."
    )


def age(p: Profile, reask: bool) -> str:
    t = p.text
    return (
        f"{SAY.format(t.reask_age if reask else f'{t.thanks} {t.ask_age}')} When they reply, call "
        "record_age with their age in years, without saying anything. If they give no clear "
        "number, including when they are unsure or ask you to repeat, call record_age with -1: "
        "never ask again on your own. Do not comment on whether they qualify."
    )


def question(p: Profile, index: int) -> str:
    return (
        f"{SAY.format(f'{p.text.thanks} {p.questions[index].text}')} Let them answer fully, then "
        "call record_answer without saying anything. If they ask you to repeat the question, "
        "say it again word for word."
    )


def follow_up(p: Profile) -> str:
    return (
        f"Ask one short, natural follow-up in {p.language} about what they just said: ask them "
        "to explain more or give an example. Keep it open and neutral: never suggest an answer, "
        "as in 'don't you think...'. Do not repeat the question. When they answer, "
        "call record_answer."
    )
