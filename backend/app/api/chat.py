"""
api/chat.py - Ask a question, get a streamed, cited answer.

POST /api/chat  {"message": "...", "conversation_id": "..."}

The answer is sent as Server-Sent Events (SSE), one JSON object per event:

    data: {"type": "sources", "sources": [...]}
    data: {"type": "token", "token": "Photo"}
    data: {"type": "done", "answer_id": "...", "conversation_id": "..."}

Other event types: "blocked" (a safety check stopped it), "error".

After the answer, an AnswerCompleted event is PUBLISHED to the
"answer-completed" queue; the Functions service scores its groundedness in
the background, without making the user wait.
"""

import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai.graph import thread_id_for
from app.api.deps import get_services, get_tutor_graph
from app.auth.entra import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.events.contracts import ANSWER_COMPLETED_QUEUE, AnswerCompleted, AnswerSource
from app.services.container import Services

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    # One ID per conversation (kept by the browser); a new ID starts a fresh chat.
    conversation_id: str = Field(default_factory=lambda: uuid.uuid4().hex, max_length=100,
                                 pattern=r"^[A-Za-z0-9_-]+$")


def sse(data: dict) -> str:
    """One Server-Sent Event: 'data: {json}' followed by a blank line."""
    return f"data: {json.dumps(data)}\n\n"


async def publish_answer_completed(services: Services, graph, config: dict, answer_id: str,
                                   user: CurrentUser, conversation_id: str) -> None:
    """Reads the finished state from the checkpoint and publishes it (unless blocked/empty)."""
    state = (await graph.aget_state(config)).values
    if state.get("blocked") or not state.get("answer"):
        return
    event = AnswerCompleted(
        answer_id=answer_id,
        owner_id=user.object_id,
        conversation_id=conversation_id,
        question=state["question"],
        answer=state["answer"],
        sources=[AnswerSource(n=s["n"], filename=s["filename"], text=s["text"])
                 for s in state.get("sources", [])],
    )
    await services.bus.publish(ANSWER_COMPLETED_QUEUE, event)


@router.post("/chat")
async def chat(
    body: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
    graph=Depends(get_tutor_graph),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:

    # ---- 1. Rate limit per user, counted in Redis (shared by every API replica).
    count = await services.cache.incr(f"ratelimit:chat:{user.object_id}", ttl_seconds=60)
    if count > settings.rate_limit_per_minute:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, try again in a minute",
                            headers={"Retry-After": "60"})

    # ---- 2. The conversation's thread in the Postgres checkpointer (user ID prefix = isolation).
    config = {"configurable": {"thread_id": thread_id_for(user.object_id, body.conversation_id)}}

    # ---- 3. Starting state for this question (previous answer/sources are reset).
    graph_input = {"question": body.message, "user_id": user.object_id,
                   "blocked": False, "answer": "", "sources": []}

    # ---- 4. ID for this answer; the browser sends it back with 👍/👎.
    answer_id = uuid.uuid4().hex

    async def event_stream():
        try:
            async for event in graph.astream(graph_input, config, stream_mode="custom"):
                yield sse(event)
        except Exception:  # noqa: BLE001
            # Full details go to the logs (Application Insights); users get a generic message.
            logger.exception("Chat failed for user %s, answer %s", user.object_id, answer_id)
            yield sse({"type": "error", "error": "Something went wrong generating the answer"})
            return

        yield sse({"type": "done", "answer_id": answer_id, "conversation_id": body.conversation_id})

        # ---- 5. After the user has the answer: publish for background evaluation.
        #         Failing to publish must never break the chat, so only log it.
        try:
            await publish_answer_completed(services, graph, config, answer_id, user, body.conversation_id)
        except Exception:  # noqa: BLE001
            logger.exception("Could not publish AnswerCompleted %s", answer_id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},   # Don't buffer in proxies
    )
