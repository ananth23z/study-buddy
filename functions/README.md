# Functions service (event processing)

A separate service with its own code, settings, tests and deployment. It shares
**no code** with the API; it only reads the events described in `../contracts/`.

| Function | Queue | Handler | Does |
|---|---|---|---|
| `ingest_document` | `document-uploaded` | `processing/handlers/ingest.py` | Split, embed, index; status `ready` / `failed` |
| `delete_document` | `document-deleted` | `processing/handlers/delete.py` | Remove the document's chunks and file |
| `evaluate_answer` | `answer-completed` | `processing/handlers/evaluate.py` | Groundedness score (Azure AI Evaluation) |

## Layout

```
function_app.py          triggers: queue -> parse event -> handler
host.json                30-min timeout, 4 messages at a time per instance
processing/
  config.py              settings (required ones fail fast)
  events.py              event models + queue names + parse_event (version check)
  retry.py               temporary vs permanent errors
  chunking.py            LangChain splitter, fixed chunk IDs
  dependencies.py        builds the clients once per instance
  clients/               storage, embeddings, search_index, database, evaluator
  handlers/              ingest, delete, evaluate
tests/                   handlers with fakes + contract tests
```

## Message outcomes

| Situation | Handler does | Service Bus does |
|---|---|---|
| Success | returns | removes the message |
| Temporary error (429, timeout) and not the last attempt | re-raises | redelivers later |
| Temporary error on attempt 5 | ingest: marks `failed`; evaluate: drops | removes the message |
| Permanent error (empty file, missing file) | marks `failed`, returns | removes the message |
| Unreadable message / unknown schema_version | `function_app.py` logs and returns | removes the message |
| Delete keeps failing | re-raises every time | dead-letters after 5 deliveries |

Inspect dead-lettered messages: Service Bus > Queues > (queue) > Service Bus Explorer > Dead-letter.

## Settings

See `local.settings.json.example` for the names; in Azure they're the Function
App's app settings (or App Configuration). Required: the Azure OpenAI, AI Search,
Blob Storage and PostgreSQL settings, plus the trigger connection:

```
ServiceBusConnection__fullyQualifiedNamespace = <namespace>.servicebus.windows.net   # managed identity
# or
ServiceBusConnection = Endpoint=sb://...                                              # connection string
```

## Test and deploy

```bash
pip install -r requirements-dev.txt && pytest       # no Azure needed
func azure functionapp publish <function-app-name>  # or the GitHub `deploy` workflow
```
