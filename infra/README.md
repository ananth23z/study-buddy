# Azure infrastructure (Azure mode only)

Nothing here creates resources automatically. This folder holds the pieces
you'll need when you set up Azure, plus notes on the networking and
governance services that live outside the code.

| File | What it's for |
|---|---|
| `postgres-schema.sql` | Tables for Azure Database for PostgreSQL (+ pgvector) |
| `search-index.json` | The Azure AI Search index (hybrid: keyword + vector) |
| `../gateway/apim-policy.xml` | API Management policy in front of Azure OpenAI |

## How the pieces connect

```
Browser (Angular + MSAL)
   |  1. Sign in with Entra ID, get an access token
   v
Azure Front Door + WAF  ---- static files ----> Azure Static Web Apps (Angular)
   |  /api/*
   v
Azure Container Apps: API (FastAPI)  ------ jobs ------> Azure Service Bus
   |   |   |   |                                            |
   |   |   |   '--> Azure Cache for Redis (rate limits)     v
   |   |   '------> Azure AI Search (hybrid)          Container Apps: ingest worker
   |   '----------> Azure Database for PostgreSQL           |
   |                (+ LangGraph checkpoints)               '--> Blob Storage, AI Search
   '--> Azure API Management --> Azure OpenAI (AI Foundry)
   '--> Azure AI Content Safety (Prompt Shields)
   '--> Container Apps dynamic sessions (code sandbox)
   '--> MCP server, Databricks/Fabric, PLEXOS (tools)

Everything sends telemetry to Application Insights (and optionally Phoenix).
Config comes from App Configuration; secrets from Key Vault.
```

## Network and governance (no code needed)

These are configured in Azure, not in the app:

- **VNet + private endpoints.** Put the Container Apps environment in a VNet. Give
  PostgreSQL, Storage, Service Bus, Redis, AI Search, Key Vault, Azure OpenAI and
  Content Safety **private endpoints**, then turn off their public network access.
  The app's code doesn't change: the same hostnames resolve to private IPs through
  Private DNS zones.
- **Front Door + WAF.** One public entry point. Turn on the managed WAF rule set
  (OWASP) and a rate-limit rule. Route `/api/*` to the Container App and everything
  else to Static Web Apps. Then lock the Container App's ingress so it only accepts
  traffic from Front Door.
- **Defender for Cloud.** Turn on the Defender plans for Containers, Storage,
  Databases, Key Vault and AI services. It flags misconfigurations and threats.
- **Purview.** Register the Storage account and PostgreSQL as data sources, scan them,
  and apply sensitivity labels so you know where student data lives.
- **AKS.** Not used. Container Apps runs both the API and the worker. Move to AKS only
  if you later need full Kubernetes control.

## Suggested order to create resources

1. Resource group, Log Analytics + Application Insights
2. Entra ID app registrations (API + SPA) - see SETUP-AZURE.md
3. Key Vault, App Configuration
4. Azure OpenAI (chat + embedding deployments), API Management
5. Storage account, Service Bus, Redis, PostgreSQL, AI Search, Content Safety
6. Container Apps environment (in a VNet), API app, worker app, dynamic sessions pool
7. Static Web Apps, Front Door + WAF
8. Private endpoints, Defender for Cloud, Purview

When you're comfortable with the manual setup, describe these resources in
Bicep or Terraform so you can recreate them with one command.
