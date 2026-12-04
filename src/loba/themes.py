"""Theme extraction from interview answers: one LLM call after the call ends."""

import json

from loguru import logger

PROMPT = (
    "Below are a respondent's answers, in Lingala and/or French, to a short interview about "
    "vaccine perceptions, keyed by question id. Return a JSON object "
    '{"themes": [...]} with 2 to 6 short English theme labels that capture what they said '
    "(for example 'trust in health workers', 'fear of side effects')."
)


async def extract_themes(answers: dict[str, list[str]], client, model: str) -> list[str]:
    """Return theme labels, or [] on any failure: themes must never block saving the record.

    client is an openai.AsyncOpenAI (or anything with the same chat.completions.create).
    """
    if not answers:
        return []
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": json.dumps(answers, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
        )
        themes = json.loads(response.choices[0].message.content)["themes"]
        if not isinstance(themes, list):
            raise ValueError(f"expected a list of themes, got {type(themes).__name__}")
        return [str(t) for t in themes]
    except Exception as e:
        logger.warning(f"Theme extraction failed: {e}")
        return []
