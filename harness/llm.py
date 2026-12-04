"""GPT-4o for the eval judge and the simulated caller, so evals need no local Ollama.

Scenario files point here with `factory: harness.llm.openai`.
"""

import os

from pipecat.services.openai.llm import OpenAILLMService

from loba.bot import LLM_MODEL


def openai(config: dict) -> OpenAILLMService:
    return OpenAILLMService(
        api_key=os.environ["OPENAI_API_KEY"],
        settings=OpenAILLMService.Settings(model=config.get("model", LLM_MODEL)),
    )
