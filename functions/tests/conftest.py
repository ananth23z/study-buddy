"""
tests/conftest.py - Fake clients for the handlers (no Azure needed).
"""

import pytest

from processing.config import Settings
from processing.dependencies import Deps
from processing.retry import FileNotFound


class FakeBlobs:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    async def get(self, name):
        if name not in self.files:
            raise FileNotFound(name)
        return self.files[name]

    async def delete(self, name):
        self.files.pop(name, None)


class FakeEmbedder:
    def __init__(self, error: Exception | None = None):
        self.error = error   # Set to make every call fail with this error

    async def embed(self, texts):
        if self.error:
            raise self.error
        return [[float(len(t))] for t in texts]


class FakeIndex:
    def __init__(self):
        self.chunks: dict[str, object] = {}

    async def upsert(self, chunks, vectors):
        for c in chunks:
            self.chunks[c.id] = c

    async def delete_document_chunks(self, document_id):
        ids = [i for i, c in self.chunks.items() if c.document_id == document_id]
        for i in ids:
            del self.chunks[i]
        return len(ids)


class FakeDb:
    def __init__(self):
        self.documents: dict[str, dict] = {}
        self.evaluations: dict[str, dict] = {}

    async def get_document(self, document_id):
        return self.documents.get(document_id)

    async def set_document_status(self, document_id, status, chunk_count=0, error=None):
        doc = self.documents.get(document_id)
        if doc is None:
            return False
        doc.update(status=status, chunk_count=chunk_count, error=error)
        return True

    async def save_evaluation(self, item):
        self.evaluations.setdefault(item["answer_id"], item)


class FakeJudge:
    NAME = "fake-judge"

    def __init__(self, error: Exception | None = None):
        self.error = error

    async def score(self, question, answer, context):
        if self.error:
            raise self.error
        return 0.9


class BusyError(Exception):
    """Looks like HTTP 429 from Azure OpenAI."""
    status_code = 429


@pytest.fixture
def deps() -> Deps:
    settings = Settings(
        azure_openai_endpoint="https://example-apim.azure-api.net/",
        azure_openai_embedding_deployment="embed",
        azure_openai_chat_deployment="chat",
        azure_search_endpoint="https://example-search.search.windows.net",
        azure_blob_account_url="https://examplestorage.blob.core.windows.net",
        postgres_dsn="postgresql://user:pass@localhost/test",
    )
    return Deps(settings=settings, blobs=FakeBlobs(), embedder=FakeEmbedder(), index=FakeIndex(),
                db=FakeDb(), judge=FakeJudge())


def add_document(deps: Deps, doc_id="d1", content=b"Photosynthesis happens in the chloroplasts."):
    """Puts a document record + file into the fakes, as the API would have."""
    blob_name = f"u1/{doc_id}/notes.txt"
    deps.db.documents[doc_id] = {"id": doc_id, "owner_id": "u1", "filename": "notes.txt",
                                 "blob_name": blob_name, "status": "queued"}
    deps.blobs.files[blob_name] = content
    return blob_name
