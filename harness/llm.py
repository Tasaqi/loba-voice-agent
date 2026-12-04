"""Gemini for the eval judge and the simulated caller, so evals need no local Ollama.

Scenario files point here with `factory: harness.llm.gemini`.
"""

import os

from pipecat.services.google.llm import GoogleLLMService

from loba.bot import GEMINI_MODEL


def gemini(config: dict) -> GoogleLLMService:
    return GoogleLLMService(
        api_key=os.environ["GOOGLE_API_KEY"],
        settings=GoogleLLMService.Settings(model=config.get("model", GEMINI_MODEL)),
    )
