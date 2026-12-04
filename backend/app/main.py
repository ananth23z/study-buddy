"""
main.py - The API service (runs on Azure Container Apps).

    uvicorn app.main:app --host 0.0.0.0 --port 8000

STARTUP ("lifespan"):
  1. read settings (fails fast if a required one is missing)
  2. turn on telemetry (Application Insights / Phoenix) if configured
  3. build the Azure service clients and open the database pool
  4. open the LangGraph checkpointer in PostgreSQL
  5. build the tutor graph
SHUTDOWN: close every client and connection.

This service only handles HTTP. Background work (ingesting and deleting
documents, scoring answers) is published as events and handled by the
separate Functions service (functions/).

For tests, create_app(services=..., checkpointer=...) skips steps 3-4 and uses
the given fakes instead (see tests/conftest.py).
"""

import logging
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.graph import build_tutor_graph
from app.api import chat, data, documents, feedback, health, progress
from app.config import get_settings
from app.observability import configure_telemetry
from app.services.container import Services, build_services

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def create_app(services: Services | None = None, checkpointer: Any = None) -> FastAPI:
    """Creates the app. Pass `services` and `checkpointer` only in tests."""
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_telemetry(settings)

        async with AsyncExitStack() as stack:   # Closes everything registered here at shutdown
            # ---- Services: real Azure clients, unless a test passed fakes.
            app_services = services
            if app_services is None:
                app_services = build_services(settings)
                await app_services.open()
                stack.push_async_callback(app_services.close)

            # ---- Conversation memory: PostgreSQL, unless a test passed one.
            app_checkpointer = checkpointer
            if app_checkpointer is None:
                from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

                app_checkpointer = await stack.enter_async_context(
                    AsyncPostgresSaver.from_conn_string(settings.postgres_dsn)
                )
                await app_checkpointer.setup()   # Creates LangGraph's tables if missing

            # ---- Make them available to the endpoints (see api/deps.py).
            app.state.services = app_services
            app.state.tutor_graph = build_tutor_graph(app_services, settings, app_checkpointer)
            logger.info("Study Buddy API started")
            yield
            logger.info("Study Buddy API stopping")

    app = FastAPI(title="Study Buddy API", version="2.0.0", lifespan=lifespan)

    # CORS: only the frontend's own address(es) may call this API from a browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    for module in (health, chat, documents, feedback, progress, data):
        app.include_router(module.router)
    return app


# The object Uvicorn loads ("app.main:app").
app = create_app()
