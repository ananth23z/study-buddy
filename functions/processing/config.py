"""
config.py - Settings for the Functions service.

In Azure these are the Function App's "app settings" (environment variables),
or, if AZURE_APP_CONFIG_ENDPOINT is set, they're loaded from Azure App
Configuration (secrets via Key Vault references). Fields without a default
are REQUIRED: the first message fails with a clear error if one is missing.

The Service Bus connection for the TRIGGERS is not here: the Functions
runtime reads it itself from the "ServiceBusConnection" settings
(see local.settings.json.example).
"""

import logging
import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # ---- Azure OpenAI (through API Management): embeddings + the evaluation judge
    azure_openai_endpoint: str
    azure_openai_embedding_deployment: str
    azure_openai_chat_deployment: str           # Used as the groundedness "judge"
    azure_openai_api_version: str = "2024-10-21"

    # ---- Azure AI Search (write side)
    azure_search_endpoint: str
    azure_search_index: str = "study-chunks"

    # ---- Blob Storage: account URL (managed identity) OR connection string
    azure_blob_account_url: str = ""
    azure_storage_connection_string: str = ""
    azure_blob_container: str = "uploads"

    # ---- PostgreSQL (keep in Key Vault)
    postgres_dsn: str

    # ---- Chunking
    chunk_size: int = 800        # Characters per chunk
    chunk_overlap: int = 100     # Characters repeated between neighbouring chunks
    embed_batch_size: int = 16   # Chunks per embeddings request

    @model_validator(mode="after")
    def _need_storage(self):
        if not (self.azure_blob_account_url or self.azure_storage_connection_string):
            raise ValueError("Set AZURE_BLOB_ACCOUNT_URL or AZURE_STORAGE_CONNECTION_STRING")
        return self


def _load_from_app_configuration(endpoint: str) -> None:
    """Copies App Configuration keys (and resolved Key Vault secrets) into env vars."""
    from azure.appconfiguration.provider import AzureAppConfigurationKeyVaultOptions, load
    from azure.identity import DefaultAzureCredential

    credential = DefaultAzureCredential()
    config = load(endpoint=endpoint, credential=credential,
                  keyvault_options=AzureAppConfigurationKeyVaultOptions(credential=credential))
    for key, value in config.items():
        os.environ.setdefault(key.upper(), str(value))
    logger.info("Loaded %d settings from Azure App Configuration", len(config))


@lru_cache
def get_settings() -> Settings:
    endpoint = os.getenv("AZURE_APP_CONFIG_ENDPOINT", "")
    if endpoint:
        _load_from_app_configuration(endpoint)
    return Settings()
