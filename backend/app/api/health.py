"""
api/health.py - Health probes and "who am I".

GET /health/live    LIVENESS:  "is the process running?"  (no dependencies checked)
GET /health/ready   READINESS: "can I serve traffic?"     (checks the database)
GET /api/me         the signed-in user

Container Apps uses the probes: if LIVE fails it restarts the container; if
READY fails it stops sending traffic to that replica until it recovers.
"""

from dataclasses import asdict

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.services.container import Services

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(services: Services = Depends(get_services)) -> JSONResponse:
    try:
        await services.repo.list_scores("__readiness_probe__")   # Cheap query proves the DB works
    except Exception:  # noqa: BLE001
        return JSONResponse({"status": "unavailable", "database": "down"}, status_code=503)
    return JSONResponse({"status": "ok"})


@router.get("/api/me")
def me(user: CurrentUser = Depends(get_current_user)) -> dict:
    return asdict(user)
