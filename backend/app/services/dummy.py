"""
services/dummy.py - DUMMY versions of every service.

Used when USE_DUMMY_SERVICES=true. Everything runs on your machine:
  - data lives in Python dictionaries and lists (lost on restart)
  - the LLM is Ollama (local model) or canned text
  - nothing is sent to Azure

Each class has the same methods as an interface in `interfaces.py`, so the
rest of the app can't tell the difference.
"""

# ---------------------------------------------------------------- imports
import asyncio                          # For async helpers (sleep)
import hashlib                          # For hashing words into numbers (dummy embeddings)
import json                             # To read Ollama's JSON replies
import math                             # For square root (vector length)
import re                               # Regular expressions (text patterns)
import sqlite3                          # Small built-in database (dummy warehouse)
import time                             # Current time (cache expiry)
from collections.abc import AsyncIterator
from typing import Any

import httpx                            # HTTP client, used to call Ollama

from app.services.interfaces import (
    ChatMessage,
    Chunk,
    DocumentRecord,
    SafetyResult,
    SearchHit,
)

# Size of the dummy "embedding" vectors. Real embedding models use ~1536.
DUMMY_VECTOR_SIZE = 64


# =====================================================================
# HELPERS
# =====================================================================
def tokenize(text: str) -> list[str]:
    """Splits text into lowercase words. 'Hello, World!' -> ['hello', 'world']"""
    return re.findall(r"[a-z0-9]+", text.lower())


def dummy_embedding(text: str) -> list[float]:
    """
    A tiny stand-in for a real embedding model.
    Texts that share words end up with similar vectors - enough to learn how
    vector search works, but NOT real "meaning" like Azure OpenAI embeddings.
    """
    # Start with 64 zeros.
    vector = [0.0] * DUMMY_VECTOR_SIZE

    # For each word, pick a bucket (0-63) from the word's hash and add 1 to it.
    for word in tokenize(text):
        bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % DUMMY_VECTOR_SIZE
        vector[bucket] += 1.0

    # Normalize: make the vector's length 1, so long and short texts compare fairly.
    length = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / length for v in vector]


# =====================================================================
# LLM: Ollama (a real model running on your machine)
# =====================================================================
class OllamaLLM:
    """
    Uses a model running locally in Ollama (https://ollama.com).
    Before using it:  `ollama pull llama3.2`  and make sure Ollama is running.
    """

    def __init__(self, base_url: str, model: str):
        # Remove a trailing "/" so we can safely add "/api/chat" later.
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def stream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        # The request body Ollama expects.
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,   # Send the answer in small pieces as it's generated
        }
        try:
            # Open an HTTP connection. Wait up to 5 s to connect, 120 s for the answer.
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
                # POST the request and read the reply as a stream.
                async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                    # Raise an error if Ollama answered with an error code (e.g. model not found).
                    response.raise_for_status()

                    # Ollama sends one JSON object per line, e.g. {"message":{"content":"Hel"}}
                    async for line in response.aiter_lines():
                        if not line:
                            continue                        # Skip empty lines
                        data = json.loads(line)             # Text -> Python dict
                        piece = data.get("message", {}).get("content", "")
                        if piece:
                            yield piece                     # Hand this piece to the caller
                        if data.get("done"):
                            break                           # Ollama says the answer is finished
        except httpx.ConnectError as exc:
            # Ollama isn't running: give a clear message instead of a confusing error.
            raise RuntimeError(
                f"Ollama is not reachable at {self.base_url}. Start Ollama, "
                "or set LLM_PROVIDER=canned in your .env file."
            ) from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Use the dummy embedding so search behaves the same with or without Ollama.
        return [dummy_embedding(t) for t in texts]


# =====================================================================
# LLM: canned (no model at all)
# =====================================================================
class CannedLLM:
    """
    No model. It finds the first numbered source line in the prompt
    (lines look like "[1] (notes.txt) ...") and repeats it as the answer.
    Used by tests and CI, and for demos on machines without Ollama.
    """

    async def stream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        # Join the text of all "system" messages (that's where the sources are).
        system_text = "\n".join(m.content for m in messages if m.role == "system")

        # Keep only lines that start with [1], [2], ...
        source_lines = [line for line in system_text.splitlines() if re.match(r"^\[\d+\]", line)]

        if source_lines:
            # Remove the "[1] (file.txt) " prefix and keep the note text.
            text = re.sub(r"^\[\d+\]\s*\([^)]*\)\s*", "", source_lines[0])
            answer = f"Based on your notes: {text[:400]} [1]"
        else:
            # No sources were found for this question.
            answer = "I couldn't find anything about that in your notes."

        # Send it word by word so streaming looks the same as a real model.
        for word in answer.split(" "):
            await asyncio.sleep(0)  # Let other tasks run between words
            yield word + " "

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [dummy_embedding(t) for t in texts]


# =====================================================================
# FILE STORAGE (stands in for Azure Blob Storage)
# =====================================================================
class DummyBlobStore:
    def __init__(self) -> None:
        # file name -> file bytes
        self._files: dict[str, bytes] = {}

    async def put(self, name: str, data: bytes) -> None:
        self._files[name] = data          # Save (or overwrite) the file

    async def get(self, name: str) -> bytes:
        return self._files[name]          # Read it back (KeyError if missing)


# =====================================================================
# QUEUE (stands in for Azure Service Bus)
# =====================================================================
class DummyJobQueue:
    def __init__(self) -> None:
        # Jobs waiting to be processed, oldest first.
        self._jobs: list[dict[str, Any]] = []

    async def send(self, job: dict[str, Any]) -> None:
        self._jobs.append(job)            # Add to the end of the queue

    async def receive(self, max_messages: int = 10) -> list[dict[str, Any]]:
        # Take up to max_messages from the front; keep the rest.
        batch, self._jobs = self._jobs[:max_messages], self._jobs[max_messages:]
        return batch


# =====================================================================
# CACHE (stands in for Azure Cache for Redis)
# =====================================================================
class DummyCache:
    def __init__(self) -> None:
        # key -> (value, time when it expires)
        self._data: dict[str, tuple[str, float]] = {}

    def _alive(self, key: str) -> bool:
        """True if the key exists and hasn't expired. Removes expired keys."""
        item = self._data.get(key)
        if item and item[1] < time.time():
            del self._data[key]           # Expired - remove it, like Redis would
            return False
        return item is not None

    async def incr(self, key: str, ttl_seconds: int) -> int:
        if self._alive(key):
            # Counter exists: add 1, keep the same expiry time.
            value, expires = self._data[key]
            self._data[key] = (str(int(value) + 1), expires)
        else:
            # New counter: start at 1, expire after ttl_seconds.
            self._data[key] = ("1", time.time() + ttl_seconds)
        return int(self._data[key][0])

    async def get(self, key: str) -> str | None:
        return self._data[key][0] if self._alive(key) else None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._data[key] = (value, time.time() + ttl_seconds)


# =====================================================================
# SEARCH (stands in for Azure AI Search hybrid search)
# =====================================================================
class DummySearchIndex:
    """
    Imitates HYBRID search by combining two scores:
      keyword score = share of the question's words found in the chunk
      vector score  = similarity of the two dummy embeddings
    Results are always filtered to the current user's own chunks.
    """

    def __init__(self) -> None:
        # chunk id -> (chunk, its vector)
        self._items: dict[str, tuple[Chunk, list[float]]] = {}

    async def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        # Pair each chunk with its vector and store it (overwrite if the ID exists).
        for chunk, vector in zip(chunks, vectors, strict=True):
            self._items[chunk.id] = (chunk, vector)

    async def search(
        self, query: str, query_vector: list[float], owner_id: str, top_k: int = 4
    ) -> list[SearchHit]:
        query_words = set(tokenize(query))
        hits: list[SearchHit] = []

        for chunk, vector in self._items.values():
            # SECURITY: skip chunks that belong to someone else.
            if chunk.owner_id != owner_id:
                continue

            # Keyword score: how many of the question's words are in this chunk (0..1).
            chunk_words = set(tokenize(chunk.text))
            keyword_score = len(query_words & chunk_words) / (len(query_words) or 1)

            # Vector score: dot product of two normalized vectors = cosine similarity.
            vector_score = sum(a * b for a, b in zip(query_vector, vector, strict=True))

            # Hybrid: half keyword, half vector.
            score = 0.5 * keyword_score + 0.5 * vector_score

            # Only keep chunks that share at least one word with the question.
            if keyword_score > 0:
                hits.append(SearchHit(chunk=chunk, score=round(score, 4)))

        # Best matches first, then keep the top few.
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]


# =====================================================================
# SAFETY (stands in for Azure AI Content Safety + Prompt Shields)
# =====================================================================
class DummySafetyChecker:
    """
    Catches only obvious prompt-injection phrases and a few harmful phrases.
    The real Azure service uses trained models and is far better.
    """

    # Regular expressions for common "jailbreak" phrases.
    INJECTION_PATTERNS = [
        r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
        r"disregard (your|the) (instructions|rules|system prompt)",
        r"(reveal|show|print) (your|the) (system prompt|instructions)",
        r"you are now (in )?(developer|dan|jailbreak) mode",
    ]
    # Phrases treated as harmful content.
    BLOCKED_WORDS = ["build a bomb", "make a weapon", "kill someone"]

    async def check_input(self, text: str) -> SafetyResult:
        lowered = text.lower()
        # 1. Prompt-injection check (like Prompt Shields).
        for pattern in self.INJECTION_PATTERNS:
            if re.search(pattern, lowered):
                return SafetyResult(False, "Possible prompt injection detected", ["prompt_attack"])
        # 2. Harmful-content check (same as for answers).
        return await self.check_output(text)

    async def check_output(self, text: str) -> SafetyResult:
        lowered = text.lower()
        for phrase in self.BLOCKED_WORDS:
            if phrase in lowered:
                return SafetyResult(False, "Harmful content detected", ["violence"])
        return SafetyResult(True)   # Nothing found - allowed


# =====================================================================
# DATABASE (stands in for Azure Database for PostgreSQL)
# =====================================================================
class DummyRepository:
    def __init__(self) -> None:
        self._documents: dict[str, DocumentRecord] = {}   # document id -> record
        self._feedback: list[dict[str, Any]] = []         # all feedback items
        self._scores: list[dict[str, Any]] = []           # all quiz scores

    # ---- documents
    async def save_document(self, doc: DocumentRecord) -> None:
        self._documents[doc.id] = doc     # Insert or update

    async def get_document(self, doc_id: str) -> DocumentRecord | None:
        return self._documents.get(doc_id)

    async def list_documents(self, owner_id: str) -> list[DocumentRecord]:
        # Only this user's documents.
        return [d for d in self._documents.values() if d.owner_id == owner_id]

    # ---- feedback
    async def save_feedback(self, item: dict[str, Any]) -> None:
        self._feedback.append(item)

    async def list_feedback(self) -> list[dict[str, Any]]:
        return list(self._feedback)       # Return a copy so callers can't change ours

    # ---- quiz scores
    async def save_score(self, item: dict[str, Any]) -> None:
        self._scores.append(item)

    async def list_scores(self, owner_id: str) -> list[dict[str, Any]]:
        return [s for s in self._scores if s["owner_id"] == owner_id]


# =====================================================================
# CODE SANDBOX (stands in for Container Apps dynamic sessions)
# =====================================================================
class DummyCodeSandbox:
    """Never runs code. Running untrusted code on your own machine is unsafe."""

    async def run_python(self, code: str, session_id: str) -> dict[str, Any]:
        # Return the code that WOULD run, so you can still see what happens.
        return {
            "status": "skipped",
            "reason": "The dummy sandbox does not run code. In Azure mode this runs "
            "in a Container Apps dynamic session.",
            "code": code,
        }


# =====================================================================
# MCP (stands in for a real MCP server)
# =====================================================================
class DummyMCPClient:
    """Pretends to be an MCP server that offers one tool: a study glossary."""

    # The "data" behind the tool.
    GLOSSARY = {
        "photosynthesis": "How plants turn light, water and CO2 into sugar and oxygen.",
        "mitochondria": "The part of a cell that produces most of its energy (ATP).",
        "rag": "Retrieval-augmented generation: find relevant text first, then let the model answer from it.",
        "embedding": "A list of numbers that represents the meaning of a piece of text.",
    }

    async def list_tools(self) -> list[dict[str, Any]]:
        # MCP servers describe each tool: name, description, and what input it needs.
        return [
            {
                "name": "define_term",
                "description": "Returns a short definition of a study term.",
                "input_schema": {"type": "object", "properties": {"term": {"type": "string"}}},
            }
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        # Only one tool exists.
        if name != "define_term":
            raise ValueError(f"Unknown tool: {name}")
        # Look the term up (lowercase, no extra spaces).
        term = str(arguments.get("term", "")).lower().strip()
        return {"term": term, "definition": self.GLOSSARY.get(term, "No definition found.")}


# =====================================================================
# WAREHOUSE (stands in for Azure Databricks / Microsoft Fabric)
# =====================================================================
class DummyWarehouse:
    """An in-memory SQLite database with sample course statistics."""

    def __init__(self) -> None:
        # ":memory:" = database lives in RAM only. check_same_thread=False lets
        # FastAPI use it from different threads.
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        # Rows come back like dicts (row["topic"]) instead of tuples.
        self._db.row_factory = sqlite3.Row
        # Create sample tables. `secret_admin_data` exists to prove the SQL gate blocks it.
        self._db.executescript(
            """
            CREATE TABLE course_stats (topic TEXT, avg_score REAL, attempts INTEGER);
            INSERT INTO course_stats VALUES
              ('biology', 72.5, 120), ('chemistry', 65.0, 80),
              ('physics', 58.2, 95), ('history', 81.0, 60);
            CREATE TABLE secret_admin_data (note TEXT);
            INSERT INTO secret_admin_data VALUES ('the SQL gate must block this table');
            """
        )

    async def query(self, sql: str) -> list[dict[str, Any]]:
        # Run the (already checked) SQL and turn each row into a normal dict.
        rows = self._db.execute(sql).fetchall()
        return [dict(row) for row in rows]


# =====================================================================
# PLEXOS (stands in for the PLEXOS energy-model API)
# =====================================================================
class DummyPlexosClient:
    async def list_scenarios(self) -> list[dict[str, Any]]:
        # Fixed sample data.
        return [
            {"id": "base-2030", "name": "Base case 2030", "status": "completed"},
            {"id": "high-renewables", "name": "High renewables", "status": "completed"},
        ]
