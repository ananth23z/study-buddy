"""
api/feedback.py - Thumbs up / thumbs down on answers, and answer quality scores.

POST /api/feedback               save a 👍/👎 for one answer
GET  /api/feedback               admins: all feedback
GET  /api/feedback/evaluations   admins: automatic groundedness scores
                                 (written in the background by the evaluate_answer Azure Function)

Together these are the quality loop: what USERS think (feedback) next to what
the AUTOMATIC JUDGE thinks (evaluations), matched by answer_id. Answers rated
"down" or scored low are good candidates for evals/dataset.jsonl.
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
    answer_id: str | None = Field(default=None, max_length=100)    # From the chat "done" event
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


@router.get("/evaluations", dependencies=[Depends(require_roles("Admin"))])   # Admins only
async def list_evaluations(services: Services = Depends(get_services)) -> list[dict]:
    """Admins review the automatic groundedness scores (0 = not supported, 1 = fully supported)."""
    return await services.repo.list_evaluations()
