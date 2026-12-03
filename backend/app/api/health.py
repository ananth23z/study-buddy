"""
api/health.py - Health check and "who am I".

GET /health   public; Container Apps calls it to know the app is alive
GET /api/me   the signed-in user (the local user in dummy mode)
"""

# ---------------------------------------------------------------- imports
from dataclasses import asdict                    # Dataclass -> dict (so it can become JSON)

from fastapi import APIRouter, Depends

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.services.container import Services

# A router is a group of endpoints; main.py plugs it into the app.
router = APIRouter(tags=["health"])


@router.get("/health")
def health(services: Services = Depends(get_services)) -> dict:
    """Answers "I'm alive", and which mode the app is running in."""
    return {"status": "ok", "mode": "dummy" if services.is_dummy else "azure"}


@router.get("/api/me")
def me(user: CurrentUser = Depends(get_current_user)) -> dict:
    """Returns the calling user. Good for testing sign-in."""
    return asdict(user)
