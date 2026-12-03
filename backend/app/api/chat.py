"""
api/chat.py - Ask a question, get a streamed, cited answer.

POST /api/chat  {"message": "...", "conversation_id": "..."}

The answer is sent as Server-Sent Events (SSE). Each event is one line of
JSON after "data: ", followed by a blank line:

    data: {"type": "sources", "sources": [...]}
    data: {"type": "token", "token": "Photo"}
    data: {"type": "token", "token": "synthesis"}
    data: {"type": "done"}

Other event types: "blocked" (safety check stopped it), "error".
"""

# ---------------------------------------------------------------- imports
import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse      # Sends a response piece by piece
from pydantic import BaseModel, Field                # Validates the request body

from app.ai.graph import thread_id_for
from app.api.deps import get_services, get_tutor_graph
from app.auth.entra import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.services.container import Services

logger = logging.getLogger(__name__)

# All endpoints in this file start with /api.
router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    """The JSON the browser sends. FastAPI rejects bad input with a 422 error."""
    # 1 to 4000 characters.
    message: str = Field(min_length=1, max_length=4000)
    # The browser keeps this ID for one conversation; a new ID starts a fresh chat.
    # If the browser doesn't send one, a random ID is created.
    conversation_id: str = Field(default_factory=lambda: uuid.uuid4().hex, max_length=100)


def sse(data: dict) -> str:
    """Formats one Server-Sent Event: 'data: {json}' + blank line."""
    return f"data: {json.dumps(data)}\n\n"


@router.post("/chat")
async def chat(
    body: ChatRequest,                                  # The request JSON, already validated
    user: CurrentUser = Depends(get_current_user),      # Who is asking
    services: Services = Depends(get_services),         # Dummy or Azure services
    graph=Depends(get_tutor_graph),                     # The LangGraph agent
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:

    # ---- 1. Rate limit: N requests per user per minute, counted in Redis (or the dummy cache).
    count = await services.cache.incr(f"ratelimit:chat:{user.object_id}", ttl_seconds=60)
    if count > settings.rate_limit_per_minute:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, try again in a minute")

    # ---- 2. Which conversation (thread) this belongs to, for the checkpointer.
    config = {"configurable": {"thread_id": thread_id_for(user.object_id, body.conversation_id)}}

    # ---- 3. The starting state for this question (old answer/sources are reset).
    graph_input = {
        "question": body.message,
        "user_id": user.object_id,
        "blocked": False,
        "answer": "",
        "sources": [],
    }

    # ---- 4. A generator that runs the graph and turns its events into SSE text.
    async def event_stream():
        try:
            # stream_mode="custom" gives us exactly what the steps send with get_stream_writer().
            async for event in graph.astream(graph_input, config, stream_mode="custom"):
                yield sse(event)
            # Tell the browser the answer is complete.
            yield sse({"type": "done", "conversation_id": body.conversation_id})
        except Exception as exc:  # noqa: BLE001
            logger.exception("Chat failed for user %s", user.object_id)
            # Dummy mode: show the real reason (e.g. "Ollama is not reachable").
            # Azure mode: hide internal details from users.
            message = str(exc) if services.is_dummy else "Something went wrong generating the answer"
            yield sse({"type": "error", "error": message})

    # ---- 5. Send the stream to the browser.
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",                                # This is the SSE content type
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # Don't buffer in proxies
    )
