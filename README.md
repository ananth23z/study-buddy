# Study Buddy

Upload your study notes, ask questions, and get streamed answers that cite
the notes they came from. A learning project that uses a production-style
Azure AI stack end to end.

**Two modes, one setting** (`USE_DUMMY_SERVICES` in `backend/.env`):

| | Dummy mode | Azure mode |
|---|---|---|
| Runs | Entirely on your machine | Against real Azure services |
| Sign-in | None (you're "local-user") | Microsoft Entra ID |
| LLM | Ollama (local) or canned text | Azure OpenAI via API Management |
| Data | In memory (lost on restart) | PostgreSQL, Blob Storage, AI Search |
| Setup guide | [SETUP-DUMMY.md](SETUP-DUMMY.md) | [SETUP-AZURE.md](SETUP-AZURE.md) |

Start with dummy mode.

## How a question is answered

```
Angular --(SSE)--> FastAPI /api/chat --> rate limit (Redis)
                                     --> LangGraph tutor graph:
                                           check_input  (Content Safety / Prompt Shields)
                                           retrieve     (AI Search, hybrid, your notes only)
                                           generate     (Azure OpenAI via APIM, streamed)
                                           check_output (Content Safety)
                                           remember     (checkpoint in PostgreSQL)
```

Uploads: `POST /api/documents` -> Blob Storage -> Service Bus job -> ingest worker
-> LangChain text splitter -> embeddings -> AI Search.

## Where each technology lives

| Technology | File(s) | Dummy stand-in |
|---|---|---|
| Angular | `frontend/src/app/` | (same) |
| MSAL Angular + Entra ID | `frontend/src/app/auth/`, `backend/app/auth/entra.py` | No sign-in |
| Azure Static Web Apps | `frontend/public/staticwebapp.config.json` | `ng serve` |
| Front Door + WAF | `infra/README.md` | - |
| Python + FastAPI + SSE | `backend/app/main.py`, `backend/app/api/chat.py` | (same) |
| Azure Container Apps | `backend/Dockerfile` | `uvicorn` |
| Azure OpenAI (AI Foundry) | `backend/app/services/azure.py` `AzureOpenAILLM` | Ollama / canned |
| LangGraph (+ Postgres checkpoints) | `backend/app/ai/graph.py`, `backend/app/main.py` | In-memory checkpoints |
| LangChain text splitters | `backend/app/ai/rag.py` | (same) |
| Azure API Management | `gateway/apim-policy.xml` | - |
| Azure AI Search (hybrid) | `AzureSearchIndex`, `infra/search-index.json` | Keyword + toy vectors |
| MCP servers | `RemoteMCPClient` | Glossary tool |
| Databricks / Fabric | `DatabricksWarehouse` | SQLite |
| PLEXOS APIs | `HttpPlexosClient` | Sample scenarios |
| Container Apps dynamic sessions | `DynamicSessionsSandbox`, `api/progress.py` | Never runs code |
| Content Safety / Prompt Shields | `AzureSafetyChecker` | Pattern checks |
| LLM Guard | `backend/app/ai/safety.py` | Off by default |
| SQL access gate | `backend/app/ai/sql_gate.py` | (same) |
| Azure AI Evaluation | `backend/evals/run_evals.py --azure` | Word-overlap score |
| User feedback loop | `backend/app/api/feedback.py`, 👍/👎 in UI | In memory |
| Garak | `security/garak/`, `.github/workflows/ci.yml` | Disabled |
| Application Insights | `backend/app/observability.py` | Off |
| Arize Phoenix | `backend/app/observability.py` | Optional local |
| PostgreSQL + pgvector | `PostgresRepository`, `infra/postgres-schema.sql` | Lists |
| Blob Storage | `AzureBlobStore` | Dictionary |
| Azure Cache for Redis | `RedisCache` (rate limiting) | Dictionary |
| Service Bus + workers | `ServiceBusJobQueue`, `backend/app/workers/ingest_worker.py` | In-memory queue |
| App Configuration + Key Vault | `backend/app/config.py` | `.env` file |
| VNet, private endpoints, Defender, Purview | `infra/README.md` | - |

All Azure classes are in `backend/app/services/azure.py`; all dummy classes
are in `backend/app/services/dummy.py`. Both follow the contracts in
`backend/app/services/interfaces.py`, and `backend/app/services/container.py`
picks one set based on the mode.

## Project layout

```
backend/
  app/
    main.py              startup, CORS, routers
    config.py            all settings (+ App Configuration / Key Vault)
    observability.py     Application Insights + Phoenix
    auth/entra.py        Entra ID token checks (dummy: local user)
    services/            interfaces, dummy and Azure implementations
    ai/                  RAG, LangGraph graph, safety, SQL gate
    api/                 endpoints
    workers/             ingest worker
  tests/                 pytest (dummy mode)
  evals/                 quality evaluation + dataset
  scripts/sample-notes.md
frontend/                Angular app (dummy and Azure configurations)
gateway/                 APIM policy
infra/                   Postgres schema, Search index, Azure notes
security/garak/          red-teaming config
.github/workflows/ci.yml tests, evals, build, red-team
```

## Adding an endpoint

1. Create `backend/app/api/<name>.py` with an `APIRouter`.
2. Use `Depends(get_current_user)` for signed-in users, `Depends(require_roles("Admin"))` for admins,
   and `Depends(get_services)` to reach the services.
3. Register it in `backend/app/main.py`.
4. Add a test in `backend/tests/`.
