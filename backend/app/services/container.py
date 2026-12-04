"""
services/container.py - Builds every service client ONCE at startup.

main.py calls build_services(settings) and then services.open(); on shutdown
it calls services.close(). Tests skip all of this and pass in fakes
(see tests/fakes.py) - that's why main.create_app() accepts `services`.
"""

import logging
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.services.cache import RedisCache
from app.services.database import PostgresRepository
from app.services.llm import AzureOpenAILLM
from app.services.messaging import ServiceBusPublisher
from app.services.safety import ContentSafetyChecker
from app.services.search import AzureSearchReader
from app.services.storage import AzureBlobStore
from app.services.tools import DatabricksWarehouse, DynamicSessionsSandbox, RemoteMCPClient

logger = logging.getLogger(__name__)


@dataclass
class Services:
    llm: Any                 # AzureOpenAILLM
    search: Any              # AzureSearchReader
    blobs: Any               # AzureBlobStore
    bus: Any                 # ServiceBusPublisher
    cache: Any               # RedisCache
    repo: Any                # PostgresRepository
    safety: Any              # ContentSafetyChecker
    # Optional tools: None = not configured
    sandbox: Any = None      # DynamicSessionsSandbox
    mcp: Any = None          # RemoteMCPClient
    warehouse: Any = None    # DatabricksWarehouse

    async def open(self) -> None:
        """Connects what needs connecting before the first request."""
        if hasattr(self.repo, "open"):
            await self.repo.open()

    async def close(self) -> None:
        """Closes every client that holds connections. One failure doesn't stop the rest."""
        for name in ("llm", "search", "blobs", "bus", "cache", "repo", "safety"):
            client = getattr(self, name)
            if hasattr(client, "close"):
                try:
                    await client.close()
                except Exception:  # noqa: BLE001
                    logger.exception("Error closing %s", name)


def build_services(settings: Settings) -> Services:
    return Services(
        llm=AzureOpenAILLM(settings),
        search=AzureSearchReader(settings),
        blobs=AzureBlobStore(settings),
        bus=ServiceBusPublisher(settings),
        cache=RedisCache(settings),
        repo=PostgresRepository(settings),
        safety=ContentSafetyChecker(settings),
        sandbox=DynamicSessionsSandbox(settings) if settings.dynamic_sessions_pool_endpoint else None,
        mcp=RemoteMCPClient(settings) if settings.mcp_server_url else None,
        warehouse=(DatabricksWarehouse(settings)
                   if settings.databricks_server_hostname and settings.databricks_http_path else None),
    )
