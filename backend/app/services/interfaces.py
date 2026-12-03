"""
services/interfaces.py - The "contracts" for every outside service.

WHY THIS FILE EXISTS
--------------------
The rest of the app (endpoints, agent, worker) only talks to these
interfaces. It never knows whether it's talking to:
  - a DUMMY version (in memory, on your machine)  -> services/dummy.py
  - an AZURE version (the real cloud service)      -> services/azure.py

`Protocol` is Python's way of saying "any class with these methods will do".
The `...` inside a method means "no code here - this is only the shape".
"""

# ---------------------------------------------------------------- imports
from collections.abc import AsyncIterator   # Type for "something you can loop over with async for"
from dataclasses import dataclass, field    # Quick way to make simple data classes
from typing import Any, Protocol            # Any = any type; Protocol = interface


# =====================================================================
# DATA SHAPES - small classes that just hold data
# @dataclass writes __init__ for us, so ChatMessage("user", "hi") just works.
# =====================================================================
@dataclass
class ChatMessage:
    """One message sent to the AI model."""
    role: str      # "system" (instructions), "user" (the student) or "assistant" (the AI)
    content: str   # The text of the message


@dataclass
class Chunk:
    """One piece of a document, stored in the search index."""
    id: str            # Unique ID of this chunk
    document_id: str   # Which uploaded document it came from
    owner_id: str      # Only this user may see this chunk
    filename: str      # Original file name, shown as the source
    text: str          # The actual text of the chunk
    position: int      # Order of the chunk inside its document (0, 1, 2...)


@dataclass
class SearchHit:
    """One search result: a chunk plus how well it matched."""
    chunk: Chunk
    score: float       # Higher = better match


@dataclass
class SafetyResult:
    """Answer from a safety check."""
    allowed: bool                                         # True = safe to continue
    reason: str | None = None                             # Why it was blocked (if blocked)
    categories: list[str] = field(default_factory=list)   # e.g. ["prompt_attack"]


@dataclass
class DocumentRecord:
    """One uploaded document, as stored in the database."""
    id: str
    owner_id: str           # Who uploaded it
    filename: str
    blob_name: str          # Where the file is in Blob Storage
    status: str = "queued"  # queued -> processing -> ready / failed
    chunk_count: int = 0    # How many chunks it was split into
    error: str | None = None  # Error message if processing failed


# =====================================================================
# INTERFACES - what each service must be able to do
# =====================================================================
class LLM(Protocol):
    """The AI model. Azure OpenAI in Azure mode; Ollama or canned text in dummy mode."""

    def stream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        """Sends the messages and yields the answer piece by piece."""
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Turns each text into a vector (list of numbers) for vector search."""
        ...


class BlobStore(Protocol):
    """File storage. Azure Blob Storage in Azure mode; a dictionary in dummy mode."""

    async def put(self, name: str, data: bytes) -> None: ...   # Save a file
    async def get(self, name: str) -> bytes: ...               # Read a file back


class JobQueue(Protocol):
    """Job queue. Azure Service Bus in Azure mode; a list in dummy mode."""

    async def send(self, job: dict[str, Any]) -> None: ...     # Add a job to the queue
    async def receive(self, max_messages: int = 10) -> list[dict[str, Any]]: ...  # Take jobs off


class Cache(Protocol):
    """Fast temporary storage. Azure Cache for Redis in Azure mode; a dictionary in dummy mode."""

    async def incr(self, key: str, ttl_seconds: int) -> int:
        """Adds 1 to a counter (which expires after ttl_seconds) and returns it. Used for rate limits."""
        ...

    async def get(self, key: str) -> str | None: ...                          # Read a value
    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...  # Save a value for a while


class SearchIndex(Protocol):
    """Search engine. Azure AI Search (hybrid) in Azure mode; word matching in dummy mode."""

    async def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        """Adds chunks (or updates them if they already exist)."""
        ...

    async def search(
        self, query: str, query_vector: list[float], owner_id: str, top_k: int = 4
    ) -> list[SearchHit]:
        """Returns the best `top_k` chunks for the query, from this owner's notes only."""
        ...


class SafetyChecker(Protocol):
    """Content Safety + Prompt Shields in Azure mode; simple pattern checks in dummy mode."""

    async def check_input(self, text: str) -> SafetyResult: ...   # Check the user's question
    async def check_output(self, text: str) -> SafetyResult: ...  # Check the AI's answer


class Repository(Protocol):
    """The database. Azure PostgreSQL in Azure mode; Python lists in dummy mode."""

    # Documents
    async def save_document(self, doc: DocumentRecord) -> None: ...
    async def get_document(self, doc_id: str) -> DocumentRecord | None: ...
    async def list_documents(self, owner_id: str) -> list[DocumentRecord]: ...
    # Feedback (thumbs up/down)
    async def save_feedback(self, item: dict[str, Any]) -> None: ...
    async def list_feedback(self) -> list[dict[str, Any]]: ...
    # Quiz scores
    async def save_score(self, item: dict[str, Any]) -> None: ...
    async def list_scores(self, owner_id: str) -> list[dict[str, Any]]: ...


class CodeSandbox(Protocol):
    """Runs untrusted code safely. Container Apps dynamic sessions in Azure; never runs in dummy."""

    async def run_python(self, code: str, session_id: str) -> dict[str, Any]: ...


class MCPClient(Protocol):
    """Talks to an MCP server (Model Context Protocol) to use its tools."""

    async def list_tools(self) -> list[dict[str, Any]]: ...                                # What tools exist?
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...  # Use one


class Warehouse(Protocol):
    """Data warehouse. Databricks / Fabric in Azure mode; SQLite in dummy mode.
    Only ever receives SQL that already passed the SQL access gate."""

    async def query(self, sql: str) -> list[dict[str, Any]]: ...


class PlexosClient(Protocol):
    """PLEXOS energy-model API. Sample data in dummy mode."""

    async def list_scenarios(self) -> list[dict[str, Any]]: ...
