"""
tests/test_contracts.py - The events this API PUBLISHES must match the shared
contracts in contracts/events/*.schema.json.

If someone changes an event model here without updating the contract (and
the Functions service that reads it), this test fails before deployment.
"""

import json
from pathlib import Path

import jsonschema
import pytest

from app.events.contracts import AnswerCompleted, AnswerSource, DocumentDeleted, DocumentUploaded

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts" / "events"

SAMPLES = {
    "document-uploaded": DocumentUploaded(document_id="d1"),
    "document-deleted": DocumentDeleted(document_id="d1", owner_id="u1", blob_name="u1/d1/a.txt"),
    "answer-completed": AnswerCompleted(
        answer_id="a1", owner_id="u1", conversation_id="c1", question="q", answer="a",
        sources=[AnswerSource(n=1, filename="a.txt", text="t")],
    ),
}


@pytest.mark.parametrize("name", SAMPLES)
def test_published_events_match_the_contract(name):
    schema = json.loads((CONTRACTS / f"{name}.schema.json").read_text())
    message = json.loads(SAMPLES[name].model_dump_json())   # Exactly what goes on the queue
    jsonschema.validate(message, schema)                    # Raises if it doesn't match
