"""
api/deps.py - Shared FastAPI dependencies.

The services and the agent graph are created ONCE at startup (see main.py)
and stored on `app.state`. Endpoints get them by adding a parameter like:
    services: Services = Depends(get_services)
FastAPI calls the function and passes the result in.
"""

# ---------------------------------------------------------------- imports
from fastapi import Request                       # The incoming HTTP request

from app.services.container import Services


def get_services(request: Request) -> Services:
    """Returns the services built at startup."""
    return request.app.state.services


def get_tutor_graph(request: Request):
    """Returns the LangGraph tutor agent built at startup."""
    return request.app.state.tutor_graph
