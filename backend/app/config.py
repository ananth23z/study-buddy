"""
config.py - Every setting the app needs, in one place.

HOW SETTINGS ARE LOADED
-----------------------
Each field in the `Settings` class below is filled from (highest priority first):
  1. a real environment variable        e.g.  export OLLAMA_MODEL=qwen2.5
  2. the `.env` file in the folder where you start the app (backend/)
  3. the default value written in the class
Names match without caring about case: OLLAMA_MODEL fills `ollama_model`.
Text from .env is converted to the right type: "true" -> True, "20" -> 20.

In Azure mode you can ALSO set AZURE_APP_CONFIG_ENDPOINT. Then, at startup,
values are pulled from Azure App Configuration, and secrets from Azure Key Vault.

HOW OTHER FILES USE IT
----------------------
    from app.config import get_settings
    settings = get_settings()          # normal code
    settings: Settings = Depends(get_settings)   # inside a FastAPI endpoint

THE MOST IMPORTANT SETTING
--------------------------
USE_DUMMY_SERVICES=true   -> everything runs on your machine, in memory, no sign-in.
USE_DUMMY_SERVICES=false  -> the app uses the real Azure services and Entra ID sign-in.
"""

# ---------------------------------------------------------------- imports
import logging                      # To write messages to the console/log
import os                           # To read and set environment variables
from functools import lru_cache     # To create the settings only once
from typing import Literal          # To allow only certain text values

from pydantic_settings import BaseSettings, SettingsConfigDict  # Reads env vars / .env into a class

# A logger named after this file, so log lines show where they came from.
logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """All settings. Each line is: name: type = default value."""

    # Tell pydantic to also read the ".env" file, and to ignore lines it doesn't know.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Name of the app, used in logs and traces.
    app_name: str = "study-buddy"

    # ======================================================================
    # MODE SWITCH - the master switch for the whole project
    # ======================================================================
    use_dummy_services: bool = True

    # ======================================================================
    # DUMMY MODE - which local AI to use
    # ======================================================================
    # "ollama" = a real local model through Ollama (http://localhost:11434)
    # "canned" = fixed text, so the app works even without Ollama installed
    # Literal[...] means any other value is rejected at startup.
    llm_provider: Literal["ollama", "canned"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"   # Where Ollama listens
    ollama_model: str = "llama3.2"                    # Model name (must be pulled first)

    # ======================================================================
    # AZURE MODE - Microsoft Entra ID (sign-in)
    # ======================================================================
    azure_tenant_id: str = ""        # Your Entra ID tenant (directory) ID
    azure_api_client_id: str = ""    # App registration that represents THIS API

    # ======================================================================
    # AZURE MODE - Azure OpenAI (through API Management)
    # ======================================================================
    # Point this at your API Management gateway URL so every model call goes
    # through APIM (token limits, cost tracking, semantic cache).
    azure_openai_endpoint: str = ""
    azure_openai_chat_deployment: str = ""        # Deployment name of the chat model
    azure_openai_embedding_deployment: str = ""   # Deployment name of the embedding model
    azure_openai_api_version: str = "2024-10-21"  # Azure OpenAI REST API version

    # ======================================================================
    # AZURE MODE - Azure AI Search (hybrid vector + keyword search)
    # ======================================================================
    azure_search_endpoint: str = ""
    azure_search_index: str = "study-chunks"      # Name of the index (see infra/search-index.json)

    # ======================================================================
    # AZURE MODE - Storage, messaging, cache, database
    # ======================================================================
    azure_blob_account_url: str = ""           # https://<account>.blob.core.windows.net
    azure_blob_container: str = "uploads"      # Folder-like container for uploaded files
    azure_servicebus_namespace: str = ""       # <namespace>.servicebus.windows.net
    azure_servicebus_queue: str = "ingest-jobs"  # Queue the upload jobs go into
    redis_url: str = ""                        # rediss://:<key>@<name>.redis.cache.windows.net:6380/0
    postgres_dsn: str = ""                     # postgresql://user:pass@host:5432/studybuddy?sslmode=require

    # ======================================================================
    # AZURE MODE - Safety
    # ======================================================================
    azure_content_safety_endpoint: str = ""    # https://<name>.cognitiveservices.azure.com
    llm_guard_enabled: bool = False            # Extra local scanners (needs `pip install llm-guard`)

    # ======================================================================
    # AZURE MODE - Tools
    # ======================================================================
    dynamic_sessions_pool_endpoint: str = ""   # Container Apps dynamic sessions pool endpoint
    mcp_server_url: str = ""                   # e.g. https://my-mcp-server.example.com/mcp
    databricks_server_hostname: str = ""       # adb-xxxx.azuredatabricks.net
    databricks_http_path: str = ""             # /sql/1.0/warehouses/xxxx
    plexos_base_url: str = ""                  # Your PLEXOS API base URL

    # ======================================================================
    # Observability (both modes, optional)
    # ======================================================================
    applicationinsights_connection_string: str = ""  # Empty = don't send to Application Insights
    phoenix_collector_endpoint: str = ""             # e.g. http://localhost:6006/v1/traces

    # ======================================================================
    # Configuration services (Azure mode, optional)
    # ======================================================================
    azure_app_config_endpoint: str = ""        # https://<name>.azconfig.io

    # ======================================================================
    # Web
    # ======================================================================
    cors_allowed_origins: str = "http://localhost:4200"  # Frontend address(es), comma-separated
    rate_limit_per_minute: int = 20            # Chat requests allowed per user per minute

    # ---------------------------------------------------------------- helpers
    # @property means you use these like fields (settings.issuer), but they are
    # CALCULATED from other settings instead of being read from .env.

    @property
    def issuer(self) -> str:
        """The 'iss' (issuer) value a valid Entra ID token must contain."""
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/v2.0"

    @property
    def jwks_uri(self) -> str:
        """Where Microsoft publishes the public keys used to check token signatures."""
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/discovery/v2.0/keys"

    @property
    def valid_audiences(self) -> list[str]:
        """The 'aud' (audience) values we accept: plain client ID or api://<client ID>."""
        return [self.azure_api_client_id, f"api://{self.azure_api_client_id}"]

    @property
    def cors_origins_list(self) -> list[str]:
        """Turns "a, b" into ["a", "b"], skipping empty parts."""
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


def _load_from_app_configuration(endpoint: str) -> None:
    """
    AZURE MODE ONLY. Reads keys from Azure App Configuration and puts them into
    environment variables, so the Settings class picks them up.

    Key Vault references stored in App Configuration are resolved automatically
    using the same Entra ID identity (DefaultAzureCredential).
    In App Configuration, name keys exactly like the env vars, e.g. POSTGRES_DSN.
    """
    # Imported here (not at the top) so dummy mode doesn't need these packages.
    from azure.appconfiguration.provider import AzureAppConfigurationKeyVaultOptions, load
    from azure.identity import DefaultAzureCredential

    # The identity used to sign in to App Configuration and Key Vault
    # (your `az login` locally, the managed identity in Azure).
    credential = DefaultAzureCredential()

    # Download all keys; Key Vault references are turned into the real secret values.
    config = load(
        endpoint=endpoint,
        credential=credential,
        keyvault_options=AzureAppConfigurationKeyVaultOptions(credential=credential),
    )

    # Copy each key into the environment. setdefault = don't overwrite variables
    # that are already set, so you can still override a value locally.
    for key, value in config.items():
        os.environ.setdefault(key.upper(), str(value))
    logger.info("Loaded %d settings from Azure App Configuration", len(config))


@lru_cache  # Remember the result: the first call builds Settings, later calls reuse it
def get_settings() -> Settings:
    """Returns the one shared Settings object for the whole app."""
    # Read env vars + .env + defaults.
    settings = Settings()

    # Azure mode with App Configuration: load extra values, then read everything again.
    if not settings.use_dummy_services and settings.azure_app_config_endpoint:
        _load_from_app_configuration(settings.azure_app_config_endpoint)
        settings = Settings()
    return settings
