# Setup: AZURE mode

Uses the real Azure services and Microsoft Entra ID sign-in. Do the
[dummy setup](SETUP-DUMMY.md) first so you know the app works.

> **Note:** The Azure code paths have not been run against real resources yet.
> Connect and test **one service at a time** and expect small fixes along the way.

Every value in `.env.azure.example` and `environment.azure.ts` is an example.
Replace each one with your own.

---

## Step 1 - Entra ID app registrations (sign-in)

You need **two** app registrations: one for the API, one for the Angular app.

**A. The API** (Entra ID > App registrations > New registration)
1. Name: `study-buddy-api`. Supported accounts: this directory only.
2. Copy **Application (client) ID** -> `AZURE_API_CLIENT_ID`, and **Directory (tenant) ID** -> `AZURE_TENANT_ID`.
3. **Expose an API**: set the Application ID URI to `api://<api-client-id>`, then
   **Add a scope** named `access_as_user`.
4. **Manifest**: set `"requestedAccessTokenVersion": 2` (the API checks for v2.0 tokens).
5. **App roles**: create a role `Admin` (allowed member types: Users/Groups).
   Assign it to yourself under Enterprise applications > study-buddy-api > Users and groups.
   Admin is needed for `/api/feedback` (list) and `/api/data/*`.

**B. The frontend (SPA)**
1. Name: `study-buddy-web`.
2. **Authentication** > Add a platform > **Single-page application**.
   Redirect URIs: `http://localhost:4200` and your Static Web Apps / Front Door URL.
3. **API permissions** > Add > My APIs > `study-buddy-api` > `access_as_user` > Grant admin consent.
4. Copy its client ID into `frontend/src/environments/environment.azure.ts`:
   ```ts
   clientId: '<spa-client-id>',
   tenantId: '<tenant-id>',
   apiScope: 'api://<api-client-id>/access_as_user',
   ```

## Step 2 - Create the Azure resources

Follow the order in [infra/README.md](infra/README.md). For each one, put the value in `backend/.env`:

| Resource | Setting(s) | Extra setup |
|---|---|---|
| Azure OpenAI (AI Foundry) | `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | Deploy a chat model and `text-embedding-3-small` (1536 dimensions) |
| API Management | `AZURE_OPENAI_ENDPOINT` = the APIM gateway URL | Import the Azure OpenAI API, apply `gateway/apim-policy.xml` |
| Azure AI Search | `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_INDEX` | Create the index from `infra/search-index.json` |
| Storage account | `AZURE_BLOB_ACCOUNT_URL`, `AZURE_BLOB_CONTAINER` | Create container `uploads` |
| Service Bus | `AZURE_SERVICEBUS_NAMESPACE`, `AZURE_SERVICEBUS_QUEUE` | Create queue `ingest-jobs` |
| Azure Cache for Redis | `REDIS_URL` | Store in Key Vault |
| PostgreSQL Flexible Server | `POSTGRES_DSN` | Allow the `VECTOR` extension, run `infra/postgres-schema.sql`, store DSN in Key Vault |
| Content Safety | `AZURE_CONTENT_SAFETY_ENDPOINT` | |
| Container Apps dynamic sessions | `DYNAMIC_SESSIONS_POOL_ENDPOINT` | Create a Python code-interpreter session pool |
| Application Insights | `APPLICATIONINSIGHTS_CONNECTION_STRING` | |
| MCP server / Databricks / PLEXOS | `MCP_SERVER_URL`, `DATABRICKS_*`, `PLEXOS_BASE_URL` | Optional - only needed for `/api/data/*` |

## Step 3 - Permissions (roles)

The app signs in to Azure services with **Entra ID**, not keys. Locally that's
your `az login` account; in Azure it's the Container App's **managed identity**.
Give that identity these roles:

| Resource | Role |
|---|---|
| Azure OpenAI | Cognitive Services OpenAI User (for APIM's identity too) |
| Content Safety | Cognitive Services User |
| AI Search | Search Index Data Contributor |
| Storage | Storage Blob Data Contributor |
| Service Bus | Azure Service Bus Data Sender + Data Receiver |
| Dynamic sessions pool | Azure ContainerApps Session Executor |
| App Configuration | App Configuration Data Reader |
| Key Vault | Key Vault Secrets User |

## Step 4 - Run locally against Azure

```bash
az login
cd backend
pip install -r requirements.txt -r requirements-azure.txt
cp .env.azure.example .env     # then fill in your real values
uvicorn app.main:app --reload --port 8000
# In another terminal - the worker that processes uploads:
python -m app.workers.ingest_worker
```

Check http://localhost:8000/health shows `"mode":"azure"`.

Frontend:

```bash
cd frontend
npm install
npm run start:azure
```

Open http://localhost:4200. You'll see a **Sign in** button (Entra ID).

## Step 5 - Optional: App Configuration + Key Vault

Instead of a full `.env`, set only these two on the Container App:

```
USE_DUMMY_SERVICES=false
AZURE_APP_CONFIG_ENDPOINT=https://<name>.azconfig.io
```

In App Configuration, add keys named like the env vars (`AZURE_SEARCH_ENDPOINT`, ...).
For secrets (`POSTGRES_DSN`, `REDIS_URL`), add **Key Vault references** instead of values.

## Step 6 - Deploy

```bash
# Build and push the image (one image for both API and worker)
az acr build -r <acr-name> -t study-buddy-api:1 ./backend
```

- **API Container App**: image `study-buddy-api:1`, port 8000, managed identity on,
  health probe `/health`.
- **Worker Container App**: same image, command `python -m app.workers.ingest_worker`, no ingress.
- **Static Web Apps**: `npm run build:azure`, deploy `frontend/dist/study-buddy/browser`.
- **Front Door + WAF**: route `/api/*` to the API, everything else to Static Web Apps.
  Set `CORS_ALLOWED_ORIGINS` and `apiBaseUrl` to the Front Door URL.

Then add the network and governance pieces from [infra/README.md](infra/README.md).

## Step 7 - Quality and security checks

```bash
cd backend
python -m evals.run_evals --azure     # Azure AI Evaluation groundedness judge
```

Enable the Garak red-team job: see [security/garak/README.md](security/garak/README.md).
