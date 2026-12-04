"""
tests/test_handlers.py - What each handler does, including retries and edge cases.

Run (from functions/):  pip install -r requirements-dev.txt && pytest
"""

import asyncio

import pytest

from processing.events import AnswerCompleted, AnswerSource, DocumentDeleted, DocumentUploaded
from processing.handlers.delete import handle_document_deleted
from processing.handlers.evaluate import handle_answer_completed
from processing.handlers.ingest import handle_document_uploaded
from processing.retry import is_transient
from tests.conftest import BusyError, FakeEmbedder, FakeJudge, add_document


def run(coro):
    return asyncio.run(coro)


UPLOADED = DocumentUploaded(schema_version=1, document_id="d1")


# ---------------------------------------------------------------- ingest
def test_ingest_indexes_chunks_and_marks_ready(deps):
    add_document(deps)
    run(handle_document_uploaded(UPLOADED, deps))
    assert deps.db.documents["d1"]["status"] == "ready"
    assert "d1-0" in deps.index.chunks                      # Fixed, predictable chunk ID


def test_ingest_twice_does_not_duplicate_chunks(deps):
    add_document(deps)
    run(handle_document_uploaded(UPLOADED, deps))
    run(handle_document_uploaded(UPLOADED, deps))           # e.g. a redelivered message
    assert len(deps.index.chunks) == deps.db.documents["d1"]["chunk_count"]


def test_empty_file_fails_permanently(deps):
    add_document(deps, content=b"   ")
    run(handle_document_uploaded(UPLOADED, deps, attempt=1, max_attempts=5))   # No exception = no retry
    assert deps.db.documents["d1"]["status"] == "failed"


def test_missing_file_fails_permanently(deps):
    blob = add_document(deps)
    del deps.blobs.files[blob]
    run(handle_document_uploaded(UPLOADED, deps, attempt=1, max_attempts=5))
    assert deps.db.documents["d1"]["status"] == "failed"


def test_busy_service_is_retried_then_fails_on_last_attempt(deps):
    add_document(deps)
    deps.embedder = FakeEmbedder(error=BusyError())
    # Attempt 1 of 5: re-raise so Service Bus redelivers; status shows "queued" again.
    with pytest.raises(BusyError):
        run(handle_document_uploaded(UPLOADED, deps, attempt=1, max_attempts=5))
    assert deps.db.documents["d1"]["status"] == "queued"
    # Attempt 5 of 5: give up and record the failure.
    run(handle_document_uploaded(UPLOADED, deps, attempt=5, max_attempts=5))
    assert deps.db.documents["d1"]["status"] == "failed"


def test_ingest_of_deleted_document_is_skipped(deps):
    run(handle_document_uploaded(UPLOADED, deps))   # No record exists
    assert deps.index.chunks == {}


# ---------------------------------------------------------------- delete
def test_delete_removes_chunks_and_file(deps):
    blob = add_document(deps)
    run(handle_document_uploaded(UPLOADED, deps))
    del deps.db.documents["d1"]                     # The API deleted the record
    run(handle_document_deleted(DocumentDeleted(schema_version=1, document_id="d1", owner_id="u1",
                                                blob_name=blob), deps))
    assert deps.index.chunks == {} and blob not in deps.blobs.files


def test_delete_twice_is_safe(deps):
    event = DocumentDeleted(schema_version=1, document_id="d1", owner_id="u1", blob_name="u1/d1/notes.txt")
    run(handle_document_deleted(event, deps))
    run(handle_document_deleted(event, deps))       # Nothing left to delete - still fine


# ---------------------------------------------------------------- evaluate
ANSWER = AnswerCompleted(schema_version=1, answer_id="a1", owner_id="u1", conversation_id="c1",
                         question="Where?", answer="In the chloroplasts [1]",
                         sources=[AnswerSource(n=1, filename="notes.txt", text="...chloroplasts...")])


def test_evaluation_is_saved_once(deps):
    run(handle_answer_completed(ANSWER, deps))
    run(handle_answer_completed(ANSWER, deps))      # Redelivered
    assert len(deps.db.evaluations) == 1
    assert deps.db.evaluations["a1"]["groundedness"] == 0.9


def test_answer_without_sources_is_saved_without_score(deps):
    run(handle_answer_completed(ANSWER.model_copy(update={"sources": [], "answer_id": "a2"}), deps))
    assert deps.db.evaluations["a2"]["groundedness"] is None


def test_busy_judge_is_retried(deps):
    deps.judge = FakeJudge(error=BusyError())
    with pytest.raises(BusyError):
        run(handle_answer_completed(ANSWER, deps, attempt=1, max_attempts=5))
    run(handle_answer_completed(ANSWER, deps, attempt=5, max_attempts=5))   # Last attempt: dropped
    assert deps.db.evaluations == {}


def test_error_classification():
    assert is_transient(BusyError())
    assert not is_transient(ValueError("bad"))
