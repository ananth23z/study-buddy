# Event contracts

The API service and the Functions service share **no code**. They agree only
on these message formats, one JSON Schema per event:

| Event | Queue | Publisher | Consumer |
|---|---|---|---|
| [DocumentUploaded](events/document-uploaded.schema.json) | `document-uploaded` | API `POST /api/documents` | Function `ingest_document` |
| [DocumentDeleted](events/document-deleted.schema.json) | `document-deleted` | API `DELETE /api/documents/{id}` | Function `delete_document` |
| [AnswerCompleted](events/answer-completed.schema.json) | `answer-completed` | API `POST /api/chat` | Function `evaluate_answer` |

Each service keeps its own pydantic models of these events
(`backend/app/events/contracts.py`, `functions/processing/events.py`) and a
**contract test** that checks them against these schemas. If one side changes
an event without the other, CI fails.

## Changing an event

- **Adding an optional field** is safe: add it to the schema, then to the
  publisher, then to the consumer (consumers ignore fields they don't use).
- **Renaming, removing, or making a field required** breaks old messages that
  are still waiting in the queue. Instead, bump `schema_version` to 2, make the
  consumer accept both 1 and 2, deploy the consumer first, then the publisher.
