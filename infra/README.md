# Azure infrastructure

Nothing here creates resources automatically. This folder holds what the
resources need, plus the networking and governance setup that lives outside
the code. Next step for a real team: describe all of this in Bicep or Terraform.

| File | What it's for |
|---|---|
| `postgres-schema.sql` | Tables for Azure Database for PostgreSQL (+ pgvector) |
| `search-index.json` | The Azure AI Search index (hybrid: keyword + vector) |
| `../gateway/apim-policy.xml` | API Management policy in front of Azure OpenAI |

## How the pieces connect

```
Browser (Angular + MSAL) ── sign in ──► Microsoft Entra ID
   │
   ▼
Front Door + WAF ── /* ─────► Static Web Apps (frontend)
   │
   └── /api/* ──► Container Apps: API (FastAPI)
                    ├─ Redis (rate limits)
                    ├─ PostgreSQL (documents, feedback, scores, LangGraph checkpoints)
                    ├─ AI Search (read)        ├─ Blob Storage (upload)
                    ├─ APIM ─► Azure OpenAI    ├─ Content Safety (Prompt Shields)
                    ├─ optional: dynamic sessions, MCP server, Databricks
                    └─ PUBLISHES ─► Service Bus
                                     ├─ document-uploaded ─► Function ingest_document ─► Blob (read), APIM/OpenAI (embed),
                                     │                                                    AI Search (write), PostgreSQL
                                     ├─ document-deleted ──► Function delete_document ─► AI Search (delete), Blob (delete)
                                     └─ answer-completed ──► Function evaluate_answer ─► APIM/OpenAI (judge), PostgreSQL
Telemetry: Application Insights (+ Phoenix). Config: App Configuration. Secrets: Key Vault.
```

**Why two compute services?** Container Apps keeps the API always ready and
holds long streaming (SSE) connections. Functions wake per event, scale out
when queues fill, scale to zero when idle, and get retries + dead-lettering
from Service Bus for free.

## Network

- **VNet**: the Container Apps environment runs in a VNet subnet; the Function App
  uses VNet integration (Flex Consumption supports it).
- **Private endpoints** for PostgreSQL, Storage, Service Bus, Redis, AI Search,
  Key Vault, App Configuration, Azure OpenAI, Content Safety and Container Registry,
  each with its Private DNS zone linked to the VNet. Then **disable public network
  access** on each. The code doesn't change: hostnames resolve to private IPs.
- **Front Door + WAF**: the only public entry. Managed rule set (OWASP) + a rate-limit
  rule. Lock the API's ingress to Front Door (Container Apps IP restrictions on the
  `AzureFrontDoor.Backend` service tag + check the `X-Azure-FDID` header).
- **Functions** have no HTTP triggers, so nothing about them is public.

## Governance and security

- **Defender for Cloud**: enable plans for Containers, App Service (covers Functions),
  Storage, Databases, Key Vault, Resource Manager and AI services.
- **Purview**: register Storage and PostgreSQL, scan them, apply sensitivity labels
  (student notes are personal data).
- **Key Vault**: soft delete + purge protection on; RBAC permission model.
- **Diagnostics**: send resource logs (Service Bus, Front Door/WAF, PostgreSQL, Key Vault)
  to the same Log Analytics workspace.
- **Alerts** worth having: dead-letter message count > 0, Function failures, API 5xx rate,
  APIM token-limit hits, groundedness average dropping (query `answer_evaluations`).

## Order to create resources

1. Resource group, Log Analytics + Application Insights
2. Entra ID app registrations (see SETUP-AZURE.md)
3. VNet + subnets, Private DNS zones
4. Key Vault, App Configuration
5. Azure OpenAI (deployments), API Management
6. Storage, Service Bus (+ 3 queues), Redis, PostgreSQL (+ schema), AI Search (+ index), Content Safety
7. Container Registry, Container Apps environment + API app
8. Function App (Flex Consumption)
9. Static Web Apps, Front Door + WAF
10. Private endpoints (then disable public access), role assignments, Defender, Purview, alerts
