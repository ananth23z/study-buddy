"""
api/feedback.py - Thumbs up / thumbs down on answers.

This is the "user feedback loop": every rating is stored (PostgreSQL in
Azure mode). Answers rated "down" are good candidates to add to the
evaluation dataset in backend/evals/dataset.jsonl.
"""

# ---------------------------------------------------------------- imports
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user, require_roles
from app.services.container import Services

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackIn(BaseModel):
    """What the browser sends when you click 👍 or 👎."""
    conversation_id: str = Field(max_length=100)
    question: str = Field(max_length=4000)
    answer: str = Field(max_length=20000)
    rating: Literal["up", "down"]                                  # Only these two values allowed
    comment: str | None = Field(default=None, max_length=2000)     # Optional text


@router.post("", status_code=201)   # 201 = "created"
async def give_feedback(
    body: FeedbackIn,
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> dict:
    # Add an ID and the user, then save. model_dump() turns the request into a dict.
    item = {"id": uuid.uuid4().hex, "owner_id": user.object_id, **body.model_dump()}
    await services.repo.save_feedback(item)
    return {"id": item["id"]}


@router.get("", dependencies=[Depends(require_roles("Admin"))])   # Admins only
async def list_feedback(services: Services = Depends(get_services)) -> list[dict]:
    """Admins review what users rated."""
    return await services.repo.list_feedback()
