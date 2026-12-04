"""
events/contracts.py - The events the API publishes, and where they go.

These are the API's copy of the EVENT CONTRACTS. The single source of truth
is contracts/events/*.schema.json at the repo root; tests/test_contracts.py
checks that the messages built here match those schemas. The Functions
service has its own copy of the models and its own contract test.

Each event goes to its own Service Bus queue (named after the event):

    document-uploaded   -> Function ingest_document
    document-deleted    -> Function delete_document
    answer-completed    -> Function evaluate_answer
"""

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- queue names
DOCUMENT_UPLOADED_QUEUE = "document-uploaded"
DOCUMENT_DELETED_QUEUE = "document-deleted"
ANSWER_COMPLETED_QUEUE = "answer-completed"

# Bump this when an event's shape changes in a way old consumers can't read.
SCHEMA_VERSION = 1


# ---------------------------------------------------------------- event models
class DocumentUploaded(BaseModel):
    """A file was saved to Blob Storage and its record created (status: queued)."""
    schema_version: int = SCHEMA_VERSION
    document_id: str


class DocumentDeleted(BaseModel):
    """The user deleted a document. Its record is gone; the file and chunks must be removed."""
    schema_version: int = SCHEMA_VERSION
    document_id: str
    owner_id: str
    blob_name: str


class AnswerSource(BaseModel):
    n: int            # Citation number: [1], [2]...
    filename: str
    text: str


class AnswerCompleted(BaseModel):
    """The tutor finished an answer (not blocked). Used for background quality scoring."""
    schema_version: int = SCHEMA_VERSION
    answer_id: str
    owner_id: str
    conversation_id: str
    question: str
    answer: str
    sources: list[AnswerSource] = Field(default_factory=list)
