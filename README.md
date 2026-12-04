# Study Buddy

Upload study notes, ask questions, and get streamed answers that cite the
notes they came from. An **Azure-native, event-driven** application built
the way a production team would build it.

## Architecture

```
                         Microsoft Entra ID (sign-in)
                                    │
Browser ──► Azure Front Door + WAF ─┼──► Static Web Apps        frontend/  (Angular + MSAL)
                                    └──► Container Apps: API    backend/   (FastAPI, SSE, LangGraph)
                                              │  publishes events
                                              ▼
                                       Azure Service Bus
               document-uploaded      document-deleted      answer-completed
                       │                      │                     │
                       ▼                      ▼                     ▼
               ingest_document        delete_document       evaluate_answer
               └──────────────── Azure Functions (Flex Consumption) ┘   functions/
```

| Service | Folder | Hosted on | Does |
|---|---|---|---|
| Frontend | `frontend/` | Static Web Apps | UI, Entra sign-in (MSAL), streams answers |
| API | `backend/` | Container Apps | Auth, uploads, chat (LangGraph + SSE), feedback; **publishes** events |
| Processing | `functions/` | Azure Functions | **Consumes** events: ingest, delete, evaluate |

The API and the Functions share **no code**. They agree only on the event
formats in [`contracts/`](contracts/README.md), and each has a contract test.

## How it works

**Upload:** API saves the file (Blob Storage) and record (PostgreSQL, status
`queued`) and publishes `DocumentUploaded`. `ingest_document` splits it
(LangChain), embeds the chunks (Azure OpenAI via APIM), writes them to Azure
AI Search, and sets `ready`. The browser polls until then.

**Ask:** API rate-limits (Redis), then the LangGraph graph runs
`check_input` (Content Safety + Prompt Shields) → `retrieve` (hybrid search,
your notes only) → `generate` (streamed) → `check_output` → `remember`
(checkpoint in PostgreSQL). Then it publishes `AnswerCompleted`, and
`evaluate_answer` scores groundedness with Azure AI Evaluation.

**Delete:** API removes the record and publishes `DocumentDeleted`;
`delete_document` removes the chunks and the file.

**Failures:** temporary errors are retried by Service Bus (5 deliveries),
then dead-lettered. Handlers are idempotent, so a retry never duplicates data.

## Where each technology lives

| Technology | Where |
|---|---|
| Angular, MSAL Angular | `frontend/src/app/` |
| Static Web Apps | `frontend/public/staticwebapp.config.json` |
| Front Door + WAF, VNet, private endpoints, Defender, Purview | `infra/README.md` |
| FastAPI, SSE | `backend/app/main.py`, `backend/app/api/chat.py` |
| Container Apps | `backend/Dockerfile` |
| Azure Functions | `functions/function_app.py` |
| Service Bus (events) | `backend/app/services/messaging.py`, `functions/processing/events.py`, `contracts/` |
| Azure OpenAI (AI Foundry) | `backend/app/services/llm.py`, `functions/processing/clients/embeddings.py` |
| API Management | `gateway/apim-policy.xml` |
| LangGraph (+ Postgres checkpoints) | `backend/app/ai/graph.py`, `backend/app/main.py` |
| LangChain text splitters | `functions/processing/chunking.py` |
| Azure AI Search (hybrid) | `backend/app/services/search.py` (read), `functions/processing/clients/search_index.py` (write) |
| Content Safety / Prompt Shields, LLM Guard | `backend/app/services/safety.py`, `backend/app/ai/safety.py` |
| SQL access gate | `backend/app/ai/sql_gate.py` |
| Container Apps dynamic sessions, MCP, Databricks | `backend/app/services/tools.py` (optional) |
| Azure AI Evaluation | `functions/processing/clients/evaluator.py` (online), `evals/` (end-to-end) |
| Feedback loop | `backend/app/api/feedback.py` |
| Garak | `security/garak/`, `.github/workflows/deploy.yml` |
| Application Insights, Phoenix | `backend/app/observability.py`, Function App settings |
| PostgreSQL + pgvector | `infra/postgres-schema.sql` |
| Blob Storage, Redis | `backend/app/services/storage.py`, `cache.py` |
| App Configuration + Key Vault | `backend/app/config.py`, `functions/processing/config.py` |
| CI/CD | `.github/workflows/ci.yml`, `deploy.yml` |

## Repository layout

```
frontend/      Angular SPA
backend/       API service (+ tests with fakes)
functions/     Functions service (+ tests with fakes)
contracts/     Event schemas shared by both services
evals/         End-to-end quality check against a deployed environment
infra/         Postgres schema, Search index, Azure resources/network/roles notes
gateway/       APIM policy
security/      Garak red-team config
docs/          Sample notes
.github/       CI (tests, builds) and deploy (OIDC to Azure, evals, red team)
```

## Getting started

Everything runs in Azure. Follow [SETUP-AZURE.md](SETUP-AZURE.md): create the
resources, assign roles, fill in the settings, then deploy with the GitHub
Actions `deploy` workflow.

Tests need no Azure:

```bash
cd backend   && pip install -r requirements-dev.txt && pytest
cd functions && pip install -r requirements-dev.txt && pytest
```
