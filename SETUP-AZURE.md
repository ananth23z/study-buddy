# Setup: Azure

Everything runs in Azure. Every value in `backend/.env.example`,
`functions/local.settings.json.example` and `frontend/src/environments/` is an
example. Replace each one with your own.

Recommended: two environments, **staging** and **production**, each in its own
resource group. Do the steps below once per environment.

---

## 1. Entra ID app registrations

**A. API** (`study-buddy-api`)
1. App registrations > New registration, single tenant. Note the **client ID** and **tenant ID**.
2. **Expose an API**: Application ID URI `api://<api-client-id>`; add scope `access_as_user`.
3. **Manifest**: `"requestedAccessTokenVersion": 2`.
4. **App roles**: add `Admin` (Users/Groups). Assign it under Enterprise applications >
   study-buddy-api > Users and groups. Needed for `/api/feedback` (list), `/api/feedback/evaluations`, `/api/data/*`.
5. Optional, for running `evals/` from your laptop with `az login`: under Expose an API >
   **Authorized client applications**, add the Azure CLI (`04b07795-8ddb-461a-bbee-02f9e1bf7b46`) for `access_as_user`.

**B. Frontend** (`study-buddy-web`)
1. New registration > Authentication > **Single-page application**. Redirect URI: your Front Door URL
   (and `http://localhost:4200` if you ever run it locally).
2. API permissions > My APIs > study-buddy-api > `access_as_user` > Grant admin consent.
3. Put the IDs in `frontend/src/environments/environment.production.ts` (and `environment.ts`).

## 2. Resources

Create them in the order from [infra/README.md](infra/README.md).

| Resource | Notes |
|---|---|
| Log Analytics + Application Insights | Shared by API and Functions |
| Key Vault, App Configuration | Secrets as Key Vault references in App Configuration |
| Azure OpenAI (AI Foundry) | Deploy a chat model and `text-embedding-3-small` (1536 dimensions) |
| API Management | Import the Azure OpenAI API, apply `gateway/apim-policy.xml`, enable its managed identity |
| Azure AI Search | Create the index from `infra/search-index.json` |
| Storage account | Container `uploads` |
| Service Bus (Standard) | Queues **`document-uploaded`**, **`document-deleted`**, **`answer-completed`**, each with **Max delivery count = 5** |
| Azure Cache for Redis | Put its URL in Key Vault (`REDIS_URL`) |
| PostgreSQL Flexible Server | Allow extension `VECTOR`; run `infra/postgres-schema.sql`; DSN in Key Vault (`POSTGRES_DSN`) |
| Content Safety | |
| Container Registry | Holds the API image |
| Container Apps environment (VNet) + **API app** | Port 8000; liveness `/health/live`, readiness `/health/ready`; system-assigned identity on |
| **Function App** (Flex Consumption, Python 3.12) | VNet integration on; system-assigned identity on |
| Static Web Apps | Frontend |
| Front Door + WAF | `/api/*` → API Container App; everything else → Static Web Apps |
| Optional: dynamic sessions pool, MCP server, Databricks | Only for `/api/progress/chart` and `/api/data/*` |

Queue names must match `backend/app/events/contracts.py` and `functions/processing/events.py`;
max delivery count must match `MAX_DELIVERY_ATTEMPTS` in `functions/processing/events.py`.

## 3. Roles (who may do what)

No keys are needed when managed identity is used everywhere. Each identity gets only what it needs.

**API (Container App identity)**

| Resource | Role |
|---|---|
| Azure OpenAI | Cognitive Services OpenAI User (also for APIM's identity) |
| Content Safety | Cognitive Services User |
| AI Search | Search Index Data Reader |
| Storage (`uploads`) | Storage Blob Data Contributor |
| Service Bus | Azure Service Bus Data **Sender** |
| Container Registry | AcrPull |
| App Configuration / Key Vault | App Configuration Data Reader / Key Vault Secrets User |
| Dynamic sessions pool (optional) | Azure ContainerApps Session Executor |

**Functions (Function App identity)**

| Resource | Role |
|---|---|
| Service Bus | Azure Service Bus Data **Receiver** |
| Storage (`uploads`) | Storage Blob Data Contributor (reads and deletes files) |
| Function App's own storage account | Storage Blob Data Owner (for `AzureWebJobsStorage` without keys) |
| AI Search | Search Index Data **Contributor** (writes and deletes chunks) |
| Azure OpenAI | Cognitive Services OpenAI User (embeddings + evaluation judge) |
| App Configuration / Key Vault | App Configuration Data Reader / Key Vault Secrets User |

**Deployment (GitHub Actions identity, via OIDC)**: Contributor on the resource group and
AcrPush on the registry. For `evals/` on staging it also needs Cognitive Services OpenAI User
(the evaluation judge); it calls the API like a normal user, so no API role is needed.

## 4. Settings

**API Container App** - environment variables, names in `backend/.env.example`. Easiest:
set only `AZURE_APP_CONFIG_ENDPOINT` on the Container App and keep everything else in
App Configuration (secrets as Key Vault references). The app refuses to start if a required
setting is missing, and the error names it (check the revision's logs).

**Function App** - app settings, names in `functions/local.settings.json.example`, plus:

```
ServiceBusConnection__fullyQualifiedNamespace = <namespace>.servicebus.windows.net
AzureWebJobsStorage__accountName              = <function-storage-account>
APPLICATIONINSIGHTS_CONNECTION_STRING         = <from Application Insights>
```

Prefer connection strings? Set `AZURE_STORAGE_CONNECTION_STRING`,
`AZURE_SERVICEBUS_CONNECTION_STRING` (API) and `ServiceBusConnection` (Functions) instead of
the URL/namespace settings. Keep them in Key Vault.

## 5. Deploy

GitHub repository > Settings > Environments > `staging` / `production`: add the variables and
secret listed at the top of `.github/workflows/deploy.yml`. Then Actions > **deploy** > Run workflow.

The workflow deploys the Functions first (consumers before publishers), then the API image,
then the frontend; on staging it then runs `evals/run_evals.py` end to end.

Manual alternative:

```bash
cd functions && func azure functionapp publish <function-app>
az acr build -r <acr> -t study-buddy-api:1 ./backend
az containerapp update -g <rg> -n <api-app> --image <acr>.azurecr.io/study-buddy-api:1
cd frontend && npm install && npm run build   # then deploy dist/study-buddy/browser to Static Web Apps
```

## 6. Check it works

1. `https://<front-door>/api/...` needs sign-in; `/health/ready` on the Container App returns `{"status":"ok"}`.
2. Sign in on the site, upload `docs/sample-notes.md`: it shows **queued**, then **ready**
   (Function App > `ingest_document` > Invocations shows the run).
3. Ask *Where does photosynthesis happen?*: the answer streams with a [1] citation.
4. `GET /api/feedback/evaluations` (Admin) shows its groundedness score from `evaluate_answer`.
5. Delete the document: it disappears; `delete_document` removes its chunks and file.
6. Service Bus dead-letter queues are empty.

## 7. Network and governance

Private endpoints, WAF rules, Defender for Cloud and Purview: see [infra/README.md](infra/README.md).
