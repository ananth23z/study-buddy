"""
services/llm.py - Azure OpenAI (through API Management).

Set AZURE_OPENAI_ENDPOINT to the APIM gateway URL so every call gets APIM's
token limits, cost metrics and semantic cache. Signs in with Entra ID.
Role needed (API identity, and APIM's identity): "Cognitive Services OpenAI User".
"""

from collections.abc import AsyncIterator

from azure.identity.aio import get_bearer_token_provider
from openai import AsyncAzureOpenAI

from app.config import Settings
from app.models import ChatMessage
from app.services.identity import COGNITIVE_SERVICES_SCOPE, credential


class AzureOpenAILLM:
    def __init__(self, settings: Settings):
        # A function that fetches (and refreshes) Entra ID tokens - no API key.
        token_provider = get_bearer_token_provider(credential, COGNITIVE_SERVICES_SCOPE)
        self.client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_version=settings.azure_openai_api_version,
            azure_ad_token_provider=token_provider,
            max_retries=3,          # The SDK retries 429/5xx with backoff
            timeout=60.0,
        )
        # In Azure you call a DEPLOYMENT (your named copy of a model).
        self.chat_deployment = settings.azure_openai_chat_deployment
        self.embedding_deployment = settings.azure_openai_embedding_deployment

    async def stream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        """Yields the answer piece by piece as the model writes it."""
        stream = await self.client.chat.completions.create(
            model=self.chat_deployment,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            stream=True,
        )
        async for chunk in stream:
            # Some chunks carry no text (e.g. the first and last), so check first.
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def embed_query(self, text: str) -> list[float]:
        """Turns the QUESTION into a vector for the vector half of hybrid search."""
        result = await self.client.embeddings.create(model=self.embedding_deployment, input=[text])
        return result.data[0].embedding

    async def close(self) -> None:
        await self.client.close()
