"""GPT-4o for the eval judge and the simulated caller, so evals need no local Ollama.

Scenario files point here with `factory: harness.llm.openai`.
"""

import os

from pipecat.services.openai.llm import OpenAILLMService

from loba.bot import LLM_MODEL


def openai(config: dict) -> OpenAILLMService:
    """Build GPT-4o (or the configured model) for the judge or the simulated caller.

    Args:
        config: The scenario's LLM config; ``model`` is optional.

    Returns:
        An OpenAI LLM service.
    """
    return OpenAILLMService(
        api_key=os.environ["OPENAI_API_KEY"],
        settings=OpenAILLMService.Settings(model=config.get("model", LLM_MODEL)),
    )
