"""
services/container.py - Picks DUMMY or AZURE services, based on one setting.

This is the ONLY place in the app that decides which version to use.
Everything else just asks for `Services` and uses it:
    services.blobs.put(...)      # works the same in both modes
"""

# ---------------------------------------------------------------- imports
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.services import dummy          # The dummy classes (always safe to import)
from app.services.interfaces import (
    LLM,
    BlobStore,
    Cache,
    CodeSandbox,
    JobQueue,
    MCPClient,
    PlexosClient,
    Repository,
    SafetyChecker,
    SearchIndex,
    Warehouse,
)


@dataclass
class Services:
    """A box holding one of each service. Built once at startup (see main.py)."""
    llm: LLM                    # AI model
    blobs: BlobStore            # File storage
    queue: JobQueue             # Job queue
    cache: Cache                # Fast cache (rate limits)
    search: SearchIndex         # Search engine
    safety: SafetyChecker       # Safety checks
    repo: Repository            # Database
    sandbox: CodeSandbox        # Safe code runner
    mcp: MCPClient              # MCP tools
    warehouse: Warehouse        # Data warehouse (SQL)
    plexos: PlexosClient        # PLEXOS API
    is_dummy: bool              # True in dummy mode - some code behaves slightly differently
    checkpointer: Any = None    # LangGraph conversation memory (set in main.py at startup)


def build_dummy_services(settings: Settings) -> Services:
    """Creates the in-memory versions."""
    # Pick the dummy AI: a real local model (Ollama) or fixed text (canned).
    llm = (
        dummy.OllamaLLM(settings.ollama_base_url, settings.ollama_model)
        if settings.llm_provider == "ollama"
        else dummy.CannedLLM()
    )
    return Services(
        llm=llm,
        blobs=dummy.DummyBlobStore(),
        queue=dummy.DummyJobQueue(),
        cache=dummy.DummyCache(),
        search=dummy.DummySearchIndex(),
        safety=dummy.DummySafetyChecker(),
        repo=dummy.DummyRepository(),
        sandbox=dummy.DummyCodeSandbox(),
        mcp=dummy.DummyMCPClient(),
        warehouse=dummy.DummyWarehouse(),
        plexos=dummy.DummyPlexosClient(),
        is_dummy=True,
    )


def build_azure_services(settings: Settings) -> Services:
    """Creates the real Azure versions."""
    # Imported here (not at the top) so dummy mode never loads the Azure SDKs.
    from app.services import azure

    return Services(
        llm=azure.AzureOpenAILLM(settings),
        blobs=azure.AzureBlobStore(settings),
        queue=azure.ServiceBusJobQueue(settings),
        cache=azure.RedisCache(settings),
        search=azure.AzureSearchIndex(settings),
        safety=azure.AzureSafetyChecker(settings),
        repo=azure.PostgresRepository(settings),
        sandbox=azure.DynamicSessionsSandbox(settings),
        mcp=azure.RemoteMCPClient(settings),
        warehouse=azure.DatabricksWarehouse(settings),
        plexos=azure.HttpPlexosClient(settings),
        is_dummy=False,
    )


def build_services(settings: Settings) -> Services:
    """THE SWITCH: dummy services if USE_DUMMY_SERVICES=true, otherwise Azure services."""
    return build_dummy_services(settings) if settings.use_dummy_services else build_azure_services(settings)
