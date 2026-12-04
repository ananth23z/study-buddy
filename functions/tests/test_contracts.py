"""
tests/test_contracts.py - This service must be able to READ every valid
message described in contracts/events/*.schema.json, and must reject bad ones.
"""

import json
from pathlib import Path

import jsonschema
import pytest

from processing.events import AnswerCompleted, DocumentDeleted, DocumentUploaded, parse_event
from processing.retry import PermanentError

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "events"

# A valid example of each event, as the API would publish it.
EXAMPLES = {
    "document-uploaded": (DocumentUploaded, {"schema_version": 1, "document_id": "d1"}),
    "document-deleted": (DocumentDeleted, {"schema_version": 1, "document_id": "d1", "owner_id": "u1",
                                           "blob_name": "u1/d1/a.txt"}),
    "answer-completed": (AnswerCompleted, {"schema_version": 1, "answer_id": "a1", "owner_id": "u1",
                                           "conversation_id": "c1", "question": "q", "answer": "a",
                                           "sources": [{"n": 1, "filename": "a.txt", "text": "t"}]}),
}


@pytest.mark.parametrize("name", EXAMPLES)
def test_valid_messages_are_understood(name):
    model, example = EXAMPLES[name]
    schema = json.loads((CONTRACTS / f"{name}.schema.json").read_text())
    jsonschema.validate(example, schema)                       # The example really follows the contract...
    parse_event(model, json.dumps(example).encode())           # ...and this service can read it


def test_unknown_version_and_garbage_are_permanent_errors():
    with pytest.raises(PermanentError):
        parse_event(DocumentUploaded, b'{"schema_version": 99, "document_id": "d1"}')
    with pytest.raises(PermanentError):
        parse_event(DocumentUploaded, b"not json")
