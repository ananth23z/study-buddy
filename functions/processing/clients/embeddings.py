"""
embeddings.py - Azure OpenAI embeddings (through API Management).
Role needed (Functions identity, and APIM's): "Cognitive Services OpenAI User".
"""

from azure.identity.aio import get_bearer_token_provider
from openai import AsyncAzureOpenAI

from processing.clients.identity import COGNITIVE_SERVICES_SCOPE, credential
from processing.config import Settings


class Embedder:
    def __init__(self, settings: Settings):
        self.client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_version=settings.azure_openai_api_version,
            azure_ad_token_provider=get_bearer_token_provider(credential, COGNITIVE_SERVICES_SCOPE),
            # Retries are left to Service Bus (whole message), so keep SDK retries short.
            max_retries=2,
            timeout=60.0,
        )
        self.deployment = settings.azure_openai_embedding_deployment

    async def embed(self, texts: list[str]) -> list[list[float]]:
        result = await self.client.embeddings.create(model=self.deployment, input=texts)
        return [item.embedding for item in result.data]

    async def close(self) -> None:
        await self.client.close()
