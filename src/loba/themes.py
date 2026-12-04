"""Theme extraction from interview answers: one LLM call after the call ends."""

import json

from loguru import logger

PROMPT = (
    "Below are a respondent's answers, in Lingala and/or French, to a short interview about "
    "vaccine perceptions, keyed by question id. Return a JSON array of 2 to 6 short English "
    "theme labels that capture what they said (for example 'trust in health workers', "
    "'fear of side effects'). Return only the JSON array.\n\n"
)


async def extract_themes(answers: dict[str, list[str]], client, model: str) -> list[str]:
    """Return theme labels, or [] on any failure: themes must never block saving the record.

    client is a google.genai.Client (or anything with the same aio.models.generate_content).
    """
    if not answers:
        return []
    try:
        response = await client.aio.models.generate_content(
            model=model,
            contents=PROMPT + json.dumps(answers, ensure_ascii=False),
            config={"response_mime_type": "application/json"},
        )
        themes = json.loads(response.text)
        if not isinstance(themes, list):
            raise ValueError(f"expected a JSON array, got {type(themes).__name__}")
        return [str(t) for t in themes]
    except Exception as e:
        logger.warning(f"Theme extraction failed: {e}")
        return []
