"""
events.py - The events this service CONSUMES.

This is the Functions service's own copy of the contracts in
contracts/events/*.schema.json (tests/test_contracts.py checks they match).

`extra="ignore"`: if the publisher later ADDS an optional field, old consumer
code keeps working (it just ignores the new field). That's how you change
events without breaking a running system.
"""

from typing import TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from processing.retry import PermanentError

# ---------------------------------------------------------------- queues this service listens to
DOCUMENT_UPLOADED_QUEUE = "document-uploaded"
DOCUMENT_DELETED_QUEUE = "document-deleted"
ANSWER_COMPLETED_QUEUE = "answer-completed"

# Service Bus delivers a message at most this many times, then dead-letters it.
# MUST match each queue's "Max delivery count" in Azure.
MAX_DELIVERY_ATTEMPTS = 5

# Event versions this code understands.
SUPPORTED_SCHEMA_VERSIONS = {1}


class Event(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: int


class DocumentUploaded(Event):
    document_id: str


class DocumentDeleted(Event):
    document_id: str
    owner_id: str
    blob_name: str


class AnswerSource(BaseModel):
    model_config = ConfigDict(extra="ignore")
    n: int
    filename: str
    text: str


class AnswerCompleted(Event):
    answer_id: str
    owner_id: str
    conversation_id: str
    question: str
    answer: str
    sources: list[AnswerSource] = Field(default_factory=list)


E = TypeVar("E", bound=Event)


def parse_event(model: type[E], body: bytes) -> E:
    """
    Message body (JSON bytes) -> event object.
    A message that can't be read, or has a version we don't support, is a
    PERMANENT problem: retrying the same bytes would fail the same way.
    """
    try:
        event = model.model_validate_json(body)
    except ValidationError as exc:
        raise PermanentError(f"Invalid {model.__name__} message: {exc}") from exc
    if event.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise PermanentError(f"Unsupported {model.__name__} schema_version {event.schema_version}")
    return event
