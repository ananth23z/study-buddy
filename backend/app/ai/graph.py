"""
ai/graph.py - The tutor agent, built with LangGraph.

THE GRAPH
---------
    START
      |
  check_input ---(blocked)---> END
      |
   retrieve        (search the user's notes)
      |
   generate        (stream the answer from the LLM)
      |
  check_output     (safety check on the finished answer)
      |
   remember        (add this Q&A to the conversation history)
      |
     END

STATE AND CHECKPOINTS
---------------------
The "state" is a dictionary that every step can read and update.
Each conversation is a "thread". After every step, LangGraph saves the state
to a CHECKPOINTER:
PostgreSQL (AsyncPostgresSaver, set up in main.py). So a follow-up question in
the same conversation "remembers" earlier turns, even after a restart, and
every API replica sees the same conversations.

STREAMING
---------
Steps call `get_stream_writer()` to push events (sources, tokens, blocked)
straight to the browser while the graph is still running.
"""

# ---------------------------------------------------------------- imports
import operator                                     # operator.add = "+" as a function
from typing import Annotated, Any, TypedDict

from langgraph.config import get_stream_writer      # Sends live events to the caller
from langgraph.graph import END, START, StateGraph  # Building blocks of a graph

from app.ai import rag
from app.ai.safety import check_model_output, check_user_input
from app.config import Settings
from app.services.container import Services


class TutorState(TypedDict, total=False):
    """Everything the graph remembers. total=False = no field is required."""
    question: str                   # The student's question
    user_id: str                    # Who is asking (used to filter search)
    blocked: bool                   # True if a safety check stopped it
    block_reason: str | None        # Why it was blocked
    sources: list[dict[str, Any]]   # Notes found by the search
    answer: str                     # The AI's full answer
    # Annotated[..., operator.add] means: new items are ADDED to the saved list
    # (old + new) instead of replacing it. That's how history grows each turn.
    history: Annotated[list[dict[str, str]], operator.add]


def build_tutor_graph(services: Services, settings: Settings, checkpointer: Any):
    """Builds the graph once at startup. Each step is a small async function."""

    # =================================================================
    # STEPS (called "nodes"). Each one gets the state and returns the
    # fields it wants to change.
    # =================================================================

    async def check_input(state: TutorState) -> dict:
        """Step 1: is the question safe?"""
        result = await check_user_input(state["question"], services.safety, settings)
        if not result.allowed:
            # Tell the browser right away, then mark the state as blocked.
            get_stream_writer()({"type": "blocked", "reason": result.reason})
            return {"blocked": True, "block_reason": result.reason}
        return {"blocked": False, "block_reason": None}

    async def retrieve(state: TutorState) -> dict:
        """Step 2: find the best-matching notes for this user."""
        # Turn the question into a vector (for the vector half of hybrid search).
        query_vector = await services.llm.embed_query(state["question"])
        # Search ONLY this user's notes.
        hits = await services.search.search(state["question"], query_vector, owner_id=state["user_id"])
        sources = rag.hits_to_sources(hits)
        # Send short previews (200 characters) of the sources to the browser.
        get_stream_writer()(
            {"type": "sources", "sources": [{**s, "text": s["text"][:200]} for s in sources]}
        )
        return {"sources": sources}

    async def generate(state: TutorState) -> dict:
        """Step 3: ask the AI, streaming each piece to the browser."""
        writer = get_stream_writer()
        # Build the prompt: instructions + sources + recent history + question.
        messages = rag.build_messages(state["question"], state["sources"], state.get("history", []))
        pieces: list[str] = []
        async for token in services.llm.stream(messages):
            pieces.append(token)                      # Keep it for the full answer
            writer({"type": "token", "token": token})  # Send it to the browser now
        # Save the complete answer in the state.
        return {"answer": "".join(pieces).strip()}

    async def check_output(state: TutorState) -> dict:
        """Step 4: is the finished answer safe?"""
        result = await check_model_output(state["answer"], services.safety)
        if not result.allowed:
            # The text was already streamed, so tell the browser to hide it.
            get_stream_writer()({"type": "blocked", "reason": result.reason})
            return {"blocked": True, "block_reason": result.reason, "answer": ""}
        return {"blocked": False}

    async def remember(state: TutorState) -> dict:
        """Step 5: add this question and answer to the conversation history."""
        if state.get("blocked"):
            return {"history": []}  # Adding an empty list changes nothing
        return {"history": [{"question": state["question"], "answer": state["answer"]}]}

    # =================================================================
    # EDGES - which step comes after which
    # =================================================================
    def after_input_check(state: TutorState) -> str:
        """Decides where to go after step 1: stop if blocked, else search."""
        return END if state.get("blocked") else "retrieve"

    graph = StateGraph(TutorState)

    # Register the steps by name.
    graph.add_node("check_input", check_input)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_node("check_output", check_output)
    graph.add_node("remember", remember)

    # Connect them.
    graph.add_edge(START, "check_input")                                          # Always start here
    graph.add_conditional_edges("check_input", after_input_check, ["retrieve", END])  # Branch
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", "check_output")
    graph.add_edge("check_output", "remember")
    graph.add_edge("remember", END)

    # "Compile" = turn the description into a runnable graph that saves checkpoints.
    return graph.compile(checkpointer=checkpointer)


def thread_id_for(user_id: str, conversation_id: str) -> str:
    """The conversation's ID in the checkpointer. Prefixing with the user ID
    means one user can never load another user's conversation."""
    return f"{user_id}:{conversation_id}"
