"""
handlers/evaluate.py - Reacts to AnswerCompleted.

Scores the answer's GROUNDEDNESS (is it supported by its sources?) with
Azure AI Evaluation and saves it. This is ONLINE evaluation: every real
answer is checked in the background, and admins compare the scores with
users' 👍/👎 (same answer_id) at GET /api/feedback/evaluations.
"""

import logging

from processing.dependencies import Deps
from processing.events import AnswerCompleted
from processing.retry import should_retry

logger = logging.getLogger(__name__)


def format_sources(event: AnswerCompleted) -> str:
    """The same '[1] (file) text' format the tutor saw, so the judge sees what the model saw."""
    return "\n".join(f"[{s.n}] ({s.filename}) {' '.join(s.text.split())}" for s in event.sources)


async def handle_answer_completed(event: AnswerCompleted, deps: Deps,
                                  attempt: int = 1, max_attempts: int = 1) -> None:
    # ---- 1. Score. With no sources the answer should say "not found": nothing to judge.
    groundedness = None
    if event.sources:
        try:
            groundedness = await deps.judge.score(event.question, event.answer, format_sources(event))
        except Exception as exc:  # noqa: BLE001
            if should_retry(exc, attempt, max_attempts):
                raise
            # Quality scores are "nice to have": log and drop rather than dead-letter.
            logger.exception("Could not evaluate answer %s", event.answer_id)
            return

    # ---- 2. Save (a duplicate delivery is ignored by the database).
    await deps.db.save_evaluation({
        "answer_id": event.answer_id,
        "owner_id": event.owner_id,
        "conversation_id": event.conversation_id,
        "question": event.question,
        "answer": event.answer,
        "source_count": len(event.sources),
        "groundedness": groundedness,
        "evaluator": getattr(deps.judge, "NAME", "unknown"),
    })
