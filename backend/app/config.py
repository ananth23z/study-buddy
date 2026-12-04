"""
config.py - All settings for the API service.

WHERE VALUES COME FROM (highest priority first)
-----------------------------------------------
1. Environment variables (in Azure: set on the Container App)
2. A `.env` file in backend/ (only for running the API by hand)
3. Azure App Configuration + Key Vault, if AZURE_APP_CONFIG_ENDPOINT is set
   (loaded into environment variables before the settings are read)

FAIL FAST
---------
Fields WITHOUT a default are REQUIRED. If one is missing, the app refuses to
start and the error names the missing setting. That's better than starting
and failing later on the first request.

CONNECTION STRINGS OR MANAGED IDENTITY
--------------------------------------
For Blob Storage and Service Bus you can give EITHER:
  - the endpoint/namespace  -> the app signs in with Entra ID (managed identity)  [recommended]
  - a connection string     -> the app uses the key inside it
If the connection string is set, it wins.
"""

# ---------------------------------------------------------------- imports
import logging
import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """name: type [= default]. No default = required."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "study-buddy-api"

    # ================================================================ Entra ID (sign-in)
    azure_tenant_id: str                 # Directory (tenant) ID
    azure_api_client_id: str             # App registration that represents THIS API

    # ================================================================ Azure OpenAI (via APIM)
    azure_openai_endpoint: str           # Your API Management gateway URL (or Azure OpenAI directly)
    azure_openai_chat_deployment: str
    azure_openai_embedding_deployment: str   # Used to embed the QUESTION for vector search
    azure_openai_api_version: str = "2024-10-21"

    # ================================================================ Azure AI Search (read)
    azure_search_endpoint: str
    azure_search_index: str = "study-chunks"

    # ================================================================ Blob Storage (uploads)
    azure_blob_account_url: str = ""             # https://<account>.blob.core.windows.net
    azure_storage_connection_string: str = ""    # Alternative to the URL + managed identity
    azure_blob_container: str = "uploads"

    # ================================================================ Service Bus (publish events)
    azure_servicebus_namespace: str = ""         # <namespace>.servicebus.windows.net
    azure_servicebus_connection_string: str = "" # Alternative to the namespace + managed identity

    # ================================================================ Data
    redis_url: str                       # rediss://:<key>@<name>.redis.cache.windows.net:6380/0
    postgres_dsn: str                    # postgresql://user:pass@host:5432/studybuddy?sslmode=require

    # ================================================================ Safety
    azure_content_safety_endpoint: str
    llm_guard_enabled: bool = False      # Extra local scanners (needs `pip install llm-guard`)

    # ================================================================ Optional tools
    # Empty = the feature is "not configured": its endpoints return 503, nothing crashes.
    dynamic_sessions_pool_endpoint: str = ""
    mcp_server_url: str = ""
    databricks_server_hostname: str = ""
    databricks_http_path: str = ""

    # ================================================================ Observability (optional)
    applicationinsights_connection_string: str = ""
    phoenix_collector_endpoint: str = ""

    # ================================================================ Web
    cors_allowed_origins: str            # e.g. https://<your-front-door>.azurefd.net
    rate_limit_per_minute: int = 20      # Chat requests per user per minute

    # ---------------------------------------------------------------- checks across fields
    @model_validator(mode="after")
    def _need_storage_and_bus(self):
        """Blob Storage and Service Bus each need an endpoint OR a connection string."""
        if not (self.azure_blob_account_url or self.azure_storage_connection_string):
            raise ValueError("Set AZURE_BLOB_ACCOUNT_URL or AZURE_STORAGE_CONNECTION_STRING")
        if not (self.azure_servicebus_namespace or self.azure_servicebus_connection_string):
            raise ValueError("Set AZURE_SERVICEBUS_NAMESPACE or AZURE_SERVICEBUS_CONNECTION_STRING")
        return self

    # ---------------------------------------------------------------- calculated values
    @property
    def issuer(self) -> str:
        """The 'iss' value a valid Entra ID v2.0 token must contain."""
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/v2.0"

    @property
    def jwks_uri(self) -> str:
        """Where Microsoft publishes the public keys that sign tokens."""
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/discovery/v2.0/keys"

    @property
    def valid_audiences(self) -> list[str]:
        """Accepted 'aud' values: the client ID or api://<client ID>."""
        return [self.azure_api_client_id, f"api://{self.azure_api_client_id}"]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


def _load_from_app_configuration(endpoint: str) -> None:
    """
    Copies keys from Azure App Configuration into environment variables.
    Key Vault references are resolved to the secret values automatically.
    Name keys exactly like the environment variables (e.g. POSTGRES_DSN).
    """
    from azure.appconfiguration.provider import AzureAppConfigurationKeyVaultOptions, load
    from azure.identity import DefaultAzureCredential

    credential = DefaultAzureCredential()   # Managed identity in Azure, `az login` on a laptop
    config = load(
        endpoint=endpoint,
        credential=credential,
        keyvault_options=AzureAppConfigurationKeyVaultOptions(credential=credential),
    )
    for key, value in config.items():
        os.environ.setdefault(key.upper(), str(value))   # Real env vars still win
    logger.info("Loaded %d settings from Azure App Configuration", len(config))


@lru_cache  # Build once, reuse everywhere
def get_settings() -> Settings:
    # App Configuration must be loaded BEFORE Settings() is created, because
    # required fields may only exist there.
    endpoint = os.getenv("AZURE_APP_CONFIG_ENDPOINT", "")
    if endpoint:
        _load_from_app_configuration(endpoint)
    return Settings()  # Raises a clear error if a required setting is missing
