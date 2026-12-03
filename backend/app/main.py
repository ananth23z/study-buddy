"""
main.py - Starts the API.

Run it (from the backend/ folder):
    uvicorn app.main:app --reload --port 8000
Then open http://localhost:8000/docs to try every endpoint in the browser.

STARTUP (the "lifespan" function):
  1. turn on tracing (Application Insights / Phoenix) if configured
  2. build the services (dummy or Azure, based on USE_DUMMY_SERVICES)
  3. create the LangGraph checkpointer (memory or PostgreSQL)
  4. build the tutor graph
SHUTDOWN: close database connections.
"""

# ---------------------------------------------------------------- imports
import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.graph import build_tutor_graph
from app.api import chat, data, documents, feedback, health, progress   # Endpoint groups
from app.config import get_settings
from app.observability import configure_telemetry
from app.services.container import build_services

# Show INFO-level log messages (and above) in the console.
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Code before `yield` runs at startup; code after it runs at shutdown."""

    # ---- 1. Settings and tracing.
    settings = get_settings()
    configure_telemetry(settings)

    # ---- 2. Services (dummy or Azure).
    services = build_services(settings)

    # AsyncExitStack collects things to close, and closes them all when the app stops.
    async with AsyncExitStack() as stack:

        # ---- 3. Conversation memory for LangGraph.
        if services.is_dummy:
            # Dummy: keep conversations in memory.
            from langgraph.checkpoint.memory import InMemorySaver

            checkpointer = InMemorySaver()
        else:
            # Azure: keep conversations in PostgreSQL.
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

            # Open our own database pool, and close it at shutdown.
            await services.repo.pool.open()  # type: ignore[attr-defined]
            stack.push_async_callback(services.repo.pool.close)  # type: ignore[attr-defined]
            # Open LangGraph's Postgres saver (closed automatically at shutdown).
            checkpointer = await stack.enter_async_context(
                AsyncPostgresSaver.from_conn_string(settings.postgres_dsn)
            )
            await checkpointer.setup()  # Creates LangGraph's checkpoint tables if missing

        # ---- 4. Store everything on app.state so endpoints can use it (see api/deps.py).
        services.checkpointer = checkpointer
        app.state.services = services
        app.state.tutor_graph = build_tutor_graph(services, settings, checkpointer)
        logger.info("Study Buddy started in %s mode", "DUMMY" if services.is_dummy else "AZURE")

        # ---- The app runs here, handling requests, until it is stopped.
        yield


def create_app() -> FastAPI:
    """Creates the FastAPI app and plugs in everything."""
    settings = get_settings()

    # The app itself. `lifespan` runs the startup/shutdown code above.
    app = FastAPI(title="Study Buddy API", version="1.0.0", lifespan=lifespan)

    # CORS: allow the Angular app (a different address) to call this API from the browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,   # Which websites may call us
        allow_credentials=True,
        allow_methods=["*"],                         # GET, POST, ...
        allow_headers=["*"],                         # Including Authorization
    )

    # Register every group of endpoints (each file in app/api/ has a `router`).
    for module in (health, chat, documents, feedback, progress, data):
        app.include_router(module.router)
    return app


# The object Uvicorn loads ("app.main:app" = the variable `app` in app/main.py).
app = create_app()
