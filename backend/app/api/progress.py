"""
api/progress.py - Quiz scores and a progress chart.

POST /api/progress/scores   save a quiz score
GET  /api/progress/scores   your scores
POST /api/progress/chart    asks the CODE SANDBOX to draw a chart of your scores

The chart endpoint shows the "dynamic sessions" pattern: code is built from
the user's data and run in an isolated sandbox (Azure Container Apps dynamic
sessions), never inside our own API process. The dummy sandbox doesn't run it.
"""

# ---------------------------------------------------------------- imports
import json
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.services.container import Services

router = APIRouter(prefix="/api/progress", tags=["progress"])


class ScoreIn(BaseModel):
    """One quiz result."""
    topic: str = Field(min_length=1, max_length=100)
    score: float = Field(ge=0, le=100)    # ge/le = greater-or-equal 0, less-or-equal 100


@router.post("/scores", status_code=201)
async def save_score(
    body: ScoreIn,
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> dict:
    # Add an ID and the owner, then save.
    item = {"id": uuid.uuid4().hex, "owner_id": user.object_id, **body.model_dump()}
    await services.repo.save_score(item)
    return item


@router.get("/scores")
async def list_scores(
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> list[dict]:
    return await services.repo.list_scores(user.object_id)


@router.post("/chart")
async def progress_chart(
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> dict:
    # ---- 1. Get this user's scores as simple data.
    scores = await services.repo.list_scores(user.object_id)
    points = [{"topic": s["topic"], "score": float(s["score"])} for s in scores]

    # ---- 2. Build Python code that draws a bar chart.
    # The data goes in as a JSON string (json.dumps twice = a safely quoted string),
    # NOT pasted in as code, so a topic name can't inject code.
    code = (
        "import json, matplotlib\n"
        "matplotlib.use('Agg')\n"                      # Draw without a screen
        "import matplotlib.pyplot as plt\n"
        f"points = json.loads({json.dumps(json.dumps(points))})\n"
        "plt.bar([p['topic'] for p in points], [p['score'] for p in points])\n"
        "plt.ylim(0, 100); plt.title('Quiz scores'); plt.show()\n"
    )

    # ---- 3. Run it in the sandbox (one session per user). Dummy returns "skipped".
    return await services.sandbox.run_python(code, session_id=user.object_id)
