"""
api/progress.py - Quiz scores and a progress chart.

POST /api/progress/scores   save a quiz score
GET  /api/progress/scores   your scores
POST /api/progress/chart    draws a chart of your scores in the CODE SANDBOX
                            (Azure Container Apps dynamic sessions; 503 if not configured)

The chart code runs in an isolated sandbox, never inside the API process.
"""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.services.container import Services

router = APIRouter(prefix="/api/progress", tags=["progress"])


class ScoreIn(BaseModel):
    topic: str = Field(min_length=1, max_length=100)
    score: float = Field(ge=0, le=100)


@router.post("/scores", status_code=201)
async def save_score(body: ScoreIn, user: CurrentUser = Depends(get_current_user),
                     services: Services = Depends(get_services)) -> dict:
    item = {"id": uuid.uuid4().hex, "owner_id": user.object_id, **body.model_dump()}
    await services.repo.save_score(item)
    return item


@router.get("/scores")
async def list_scores(user: CurrentUser = Depends(get_current_user),
                      services: Services = Depends(get_services)) -> list[dict]:
    return await services.repo.list_scores(user.object_id)


@router.post("/chart")
async def progress_chart(user: CurrentUser = Depends(get_current_user),
                         services: Services = Depends(get_services)) -> dict:
    if services.sandbox is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Code sandbox is not configured")

    scores = await services.repo.list_scores(user.object_id)
    points = [{"topic": s["topic"], "score": float(s["score"])} for s in scores]
    # The data goes in as a JSON STRING, never pasted in as code, so a topic name can't inject code.
    code = (
        "import json, matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        f"points = json.loads({json.dumps(json.dumps(points))})\n"
        "plt.bar([p['topic'] for p in points], [p['score'] for p in points])\n"
        "plt.ylim(0, 100); plt.title('Quiz scores'); plt.show()\n"
    )
    return await services.sandbox.run_python(code, session_id=user.object_id)
