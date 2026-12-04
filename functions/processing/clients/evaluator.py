"""
evaluator.py - Azure AI Evaluation: groundedness of an answer.

An LLM "judge" (your chat deployment) reads the question, the answer and the
sources, and scores 1 (made up) to 5 (fully supported). We scale it to 0..1.
With no api_key in the model configuration, it signs in with Entra ID.
"""

import asyncio

from processing.config import Settings


class GroundednessJudge:
    NAME = "azure-ai-evaluation/groundedness"

    def __init__(self, settings: Settings):
        from azure.ai.evaluation import AzureOpenAIModelConfiguration, GroundednessEvaluator

        model_config = AzureOpenAIModelConfiguration(
            azure_endpoint=settings.azure_openai_endpoint,
            azure_deployment=settings.azure_openai_chat_deployment,
            api_version=settings.azure_openai_api_version,
        )
        self._evaluator = GroundednessEvaluator(model_config)

    async def score(self, question: str, answer: str, context: str) -> float:
        # The evaluator is blocking, so run it in a thread.
        result = await asyncio.to_thread(self._evaluator, query=question, response=answer, context=context)
        return round((float(result["groundedness"]) - 1) / 4, 3)   # 1..5 -> 0..1
