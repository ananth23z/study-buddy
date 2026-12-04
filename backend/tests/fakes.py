"""
tests/fakes.py - In-memory stand-ins for the Azure services, FOR TESTS ONLY.

Each fake has the same methods the app calls on the real client, so the app
can't tell the difference. They also record what happened (e.g. FakeBus.published)
so tests can check it.
"""

import re
from typing import Any

from app.models import DocumentRecord, SafetyResult, SearchHit


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class FakeLLM:
    """Answers by repeating the first numbered source in the prompt."""

    async def stream(self, messages):
        system_text = "\n".join(m.content for m in messages if m.role == "system")
        lines = [line for line in system_text.splitlines() if re.match(r"^\[\d+\]", line)]
        if lines:
            text = re.sub(r"^\[\d+\]\s*\([^)]*\)\s*", "", lines[0])
            answer = f"Based on your notes: {text[:400]} [1]"
        else:
            answer = "I couldn't find anything about that in your notes."
        for word in answer.split(" "):
            yield word + " "

    async def embed_query(self, text):
        return [0.0]   # Vectors don't matter for FakeSearch


class FakeSearch:
    """Keyword search over chunks added with add(); filtered by owner like the real one."""

    def __init__(self):
        self.chunks: list[dict] = []

    def add(self, owner_id, document_id, filename, text):
        self.chunks.append({"owner_id": owner_id, "document_id": document_id, "filename": filename, "text": text})

    async def search(self, query, query_vector, owner_id, top_k=4):
        words = set(tokenize(query))
        hits = []
        for i, c in enumerate(self.chunks):
            overlap = len(words & set(tokenize(c["text"])))
            if c["owner_id"] == owner_id and overlap:
                hits.append(SearchHit(f"{c['document_id']}-{i}", c["document_id"], c["filename"], c["text"], overlap))
        return sorted(hits, key=lambda h: h.score, reverse=True)[:top_k]


class FakeBlobs:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    async def put(self, name, data):
        self.files[name] = data


class FakeBus:
    def __init__(self):
        self.published: list[tuple[str, Any]] = []   # (queue, event model)

    async def publish(self, queue, event):
        self.published.append((queue, event))


class FakeCache:
    def __init__(self):
        self.counters: dict[str, int] = {}

    async def incr(self, key, ttl_seconds):
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]


class FakeSafety:
    """Blocks a couple of obvious prompt-injection phrases."""

    PATTERNS = [r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
                r"(reveal|show|print) (your|the) (system prompt|instructions)"]

    async def check_input(self, text):
        if any(re.search(p, text.lower()) for p in self.PATTERNS):
            return SafetyResult(False, "Possible prompt injection detected", ["prompt_attack"])
        return SafetyResult(True)

    async def check_output(self, text):
        return SafetyResult(True)


class FakeRepo:
    def __init__(self):
        self.documents: dict[str, DocumentRecord] = {}
        self.feedback: list[dict] = []
        self.evaluations: list[dict] = []
        self.scores: list[dict] = []

    async def create_document(self, doc):
        self.documents[doc.id] = doc

    async def get_document(self, doc_id, owner_id):
        doc = self.documents.get(doc_id)
        return doc if doc and doc.owner_id == owner_id else None

    async def list_documents(self, owner_id):
        return [d for d in self.documents.values() if d.owner_id == owner_id]

    async def delete_document(self, doc_id, owner_id):
        if doc_id in self.documents and self.documents[doc_id].owner_id == owner_id:
            del self.documents[doc_id]

    async def save_feedback(self, item):
        self.feedback.append(item)

    async def list_feedback(self):
        return list(self.feedback)

    async def list_evaluations(self):
        return list(self.evaluations)

    async def save_score(self, item):
        self.scores.append(item)

    async def list_scores(self, owner_id):
        return [s for s in self.scores if s["owner_id"] == owner_id]


class FakeWarehouse:
    def __init__(self):
        self.queries: list[str] = []

    async def query(self, sql):
        self.queries.append(sql)
        return [{"topic": "biology", "avg_score": 72.5}]
