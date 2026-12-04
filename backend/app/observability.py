"""
observability.py - See what the app is doing.

Two optional tracing targets, both based on OpenTelemetry:

1. Application Insights (Azure) - requests, errors, logs, performance.
   Turn on with APPLICATIONINSIGHTS_CONNECTION_STRING.

2. Arize Phoenix - LLM-focused traces (prompts, retrieved chunks, tokens).
   Works in BOTH modes. Run Phoenix locally with:
       pip install arize-phoenix && phoenix serve
   then set PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006/v1/traces

If neither is set, nothing is sent anywhere.
"""

# ---------------------------------------------------------------- imports
import logging

from app.config import Settings

logger = logging.getLogger(__name__)


def configure_telemetry(settings: Settings) -> None:
    """Called once at API startup (main.py). The Function App sends its own telemetry
    to Application Insights through its APPLICATIONINSIGHTS_CONNECTION_STRING app setting."""

    # ---- 1. Application Insights, only if a connection string is set.
    if settings.applicationinsights_connection_string:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            # One call sets up traces, logs and metrics for the whole app.
            configure_azure_monitor(connection_string=settings.applicationinsights_connection_string)
            logger.info("Application Insights enabled")
        except ImportError:
            # The package isn't installed (it's in requirements-azure.txt).
            logger.warning("Install requirements-azure.txt to use Application Insights")

    # ---- 2. Arize Phoenix, only if an endpoint is set.
    if settings.phoenix_collector_endpoint:
        try:
            from openinference.instrumentation.langchain import LangChainInstrumentor
            from phoenix.otel import register

            # Connect to Phoenix...
            tracer_provider = register(
                project_name=settings.app_name, endpoint=settings.phoenix_collector_endpoint
            )
            # ...and record every LangGraph/LangChain step automatically.
            LangChainInstrumentor().instrument(tracer_provider=tracer_provider)
            logger.info("Arize Phoenix tracing enabled")
        except ImportError:
            logger.warning(
                "Install arize-phoenix-otel and openinference-instrumentation-langchain to use Phoenix"
            )
