"""
services/azure.py - AZURE versions of every service.

Used only when USE_DUMMY_SERVICES=false. Nothing in this file runs in dummy mode.

AUTHENTICATION
--------------
Wherever possible we use Microsoft Entra ID instead of keys/passwords:
`DefaultAzureCredential` picks up `az login` locally and the Container App's
managed identity in Azure. Give that identity the roles listed in SETUP-AZURE.md.

The Azure SDK packages are imported INSIDE each class, so dummy mode works
without installing them (they are in requirements-azure.txt).

NOTE: This code has not been run against real Azure resources yet. Expect small
fixes when you first connect each service.
"""

# ---------------------------------------------------------------- imports
import json                             # To turn jobs into text and back (Service Bus)
from collections.abc import AsyncIterator
from typing import Any

import httpx                            # HTTP client for REST-only APIs

from app.config import Settings
from app.services.interfaces import (
    ChatMessage,
    Chunk,
    DocumentRecord,
    SafetyResult,
    SearchHit,
)


def _credential():
    """Creates an async Entra ID credential that the Azure SDK clients use to sign in."""
    from azure.identity.aio import DefaultAzureCredential

    return DefaultAzureCredential()


# =====================================================================
# AZURE OPENAI - the AI model
# =====================================================================
class AzureOpenAILLM:
    """
    Calls Azure OpenAI (Azure AI Foundry). Set AZURE_OPENAI_ENDPOINT to your
    API Management gateway URL so all calls go through APIM.
    Role needed: "Cognitive Services OpenAI User".
    """

    def __init__(self, settings: Settings):
        from azure.identity.aio import get_bearer_token_provider
        from openai import AsyncAzureOpenAI

        # A function that gets (and refreshes) Entra ID tokens for Azure OpenAI.
        token_provider = get_bearer_token_provider(
            _credential(), "https://cognitiveservices.azure.com/.default"
        )
        # The OpenAI client, set up for Azure, signing in with Entra ID (no API key).
        self.client = AsyncAzureOpenAI(
            azure_endpoint=settings.azure_openai_endpoint,
            api_version=settings.azure_openai_api_version,
            azure_ad_token_provider=token_provider,
        )
        # In Azure you call a DEPLOYMENT (your named copy of a model), not a raw model name.
        self.chat_deployment = settings.azure_openai_chat_deployment
        self.embedding_deployment = settings.azure_openai_embedding_deployment

    async def stream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        # Ask for a streamed chat answer.
        stream = await self.client.chat.completions.create(
            model=self.chat_deployment,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            stream=True,
        )
        # Yield each piece of text as it arrives (some chunks have no text, so check first).
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Turn the texts into vectors with the embedding model.
        result = await self.client.embeddings.create(model=self.embedding_deployment, input=texts)
        return [item.embedding for item in result.data]


# =====================================================================
# BLOB STORAGE - uploaded files
# =====================================================================
class AzureBlobStore:
    """Role needed: "Storage Blob Data Contributor" on the storage account."""

    def __init__(self, settings: Settings):
        from azure.storage.blob.aio import BlobServiceClient

        # Connect to the storage account, then pick the container (like a top-level folder).
        service = BlobServiceClient(account_url=settings.azure_blob_account_url, credential=_credential())
        self.container = service.get_container_client(settings.azure_blob_container)

    async def put(self, name: str, data: bytes) -> None:
        # Upload the file; overwrite if a file with this name already exists.
        await self.container.upload_blob(name=name, data=data, overwrite=True)

    async def get(self, name: str) -> bytes:
        # Download the whole file into memory.
        downloader = await self.container.download_blob(name)
        return await downloader.readall()


# =====================================================================
# SERVICE BUS - the job queue
# =====================================================================
class ServiceBusJobQueue:
    """Roles needed: "Azure Service Bus Data Sender" (API) and "... Data Receiver" (worker)."""

    def __init__(self, settings: Settings):
        from azure.servicebus.aio import ServiceBusClient

        # Connect to the Service Bus namespace with Entra ID.
        self.client = ServiceBusClient(
            fully_qualified_namespace=settings.azure_servicebus_namespace, credential=_credential()
        )
        self.queue_name = settings.azure_servicebus_queue

    async def send(self, job: dict[str, Any]) -> None:
        from azure.servicebus import ServiceBusMessage

        # Turn the job dict into JSON text and send it as one message.
        async with self.client.get_queue_sender(self.queue_name) as sender:
            await sender.send_messages(ServiceBusMessage(json.dumps(job)))

    async def receive(self, max_messages: int = 10) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        # Wait up to 5 seconds for messages to arrive.
        async with self.client.get_queue_receiver(self.queue_name, max_wait_time=5) as receiver:
            for message in await receiver.receive_messages(max_message_count=max_messages):
                # JSON text -> dict.
                jobs.append(json.loads(str(message)))
                # Remove the message from the queue. For stronger guarantees,
                # complete only AFTER the job succeeds.
                await receiver.complete_message(message)
        return jobs


# =====================================================================
# REDIS - fast cache (used for rate limits)
# =====================================================================
class RedisCache:
    """Azure Cache for Redis. REDIS_URL should come from Key Vault (via App Configuration)."""

    def __init__(self, settings: Settings):
        import redis.asyncio as redis

        # decode_responses=True: get Python strings back instead of bytes.
        self.client = redis.from_url(settings.redis_url, decode_responses=True)

    async def incr(self, key: str, ttl_seconds: int) -> int:
        # Add 1 to the counter (Redis creates it at 0 first if missing).
        value = await self.client.incr(key)
        # On the first hit, set when the counter should disappear (starts the time window).
        if value == 1:
            await self.client.expire(key, ttl_seconds)
        return int(value)

    async def get(self, key: str) -> str | None:
        return await self.client.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        # ex= sets the expiry in seconds.
        await self.client.set(key, value, ex=ttl_seconds)


# =====================================================================
# AZURE AI SEARCH - hybrid search over the notes
# =====================================================================
class AzureSearchIndex:
    """
    Hybrid search: keyword (BM25) + vector in ONE query. Azure merges the two
    result lists with Reciprocal Rank Fusion. The index schema is in
    infra/search-index.json. Role needed: "Search Index Data Contributor".
    """

    def __init__(self, settings: Settings):
        from azure.search.documents.aio import SearchClient

        # A client for one index.
        self.client = SearchClient(
            endpoint=settings.azure_search_endpoint,
            index_name=settings.azure_search_index,
            credential=_credential(),
        )

    async def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        # Build one search document per chunk; field names match infra/search-index.json.
        documents = [
            {
                "id": c.id,
                "document_id": c.document_id,
                "owner_id": c.owner_id,
                "filename": c.filename,
                "text": c.text,
                "position": c.position,
                "text_vector": v,
            }
            for c, v in zip(chunks, vectors, strict=True)
        ]
        # Insert new documents or update existing ones with the same ID.
        await self.client.merge_or_upload_documents(documents)

    async def search(
        self, query: str, query_vector: list[float], owner_id: str, top_k: int = 4
    ) -> list[SearchHit]:
        from azure.search.documents.models import VectorizedQuery

        # Escape single quotes so a user ID can't break the filter text.
        safe_owner = owner_id.replace("'", "''")

        # One request does both keyword AND vector search (= hybrid).
        results = await self.client.search(
            search_text=query,                       # keyword part
            vector_queries=[VectorizedQuery(vector=query_vector, k_nearest_neighbors=top_k,
                                            fields="text_vector")],  # vector part
            filter=f"owner_id eq '{safe_owner}'",    # SECURITY: only this user's notes
            top=top_k,
        )

        # Turn each result back into our own Chunk/SearchHit classes.
        hits: list[SearchHit] = []
        async for r in results:
            chunk = Chunk(
                id=r["id"], document_id=r["document_id"], owner_id=r["owner_id"],
                filename=r["filename"], text=r["text"], position=r["position"],
            )
            hits.append(SearchHit(chunk=chunk, score=float(r["@search.score"])))
        return hits


# =====================================================================
# CONTENT SAFETY + PROMPT SHIELDS - safety checks
# =====================================================================
class AzureSafetyChecker:
    """
    Two checks from Azure AI Content Safety:
      1. Prompt Shields - detects jailbreak / prompt-injection attempts
      2. Text analysis  - detects hate, sexual, violence, self-harm content
    Role needed: "Cognitive Services User".
    """

    # Block anything at this severity or above (Azure's scale is 0-7).
    SEVERITY_LIMIT = 2

    def __init__(self, settings: Settings):
        self.endpoint = settings.azure_content_safety_endpoint.rstrip("/")
        self.credential = _credential()

    async def _token(self) -> str:
        """Gets an Entra ID access token for calling Content Safety's REST API."""
        token = await self.credential.get_token("https://cognitiveservices.azure.com/.default")
        return token.token

    async def check_input(self, text: str) -> SafetyResult:
        # 1. Prompt Shields (only available as a REST call).
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{self.endpoint}/contentsafety/text:shieldPrompt?api-version=2024-09-01",
                headers={"Authorization": f"Bearer {await self._token()}"},
                json={"userPrompt": text, "documents": []},
            )
            response.raise_for_status()
            # attackDetected=true means it looks like a jailbreak attempt.
            if response.json().get("userPromptAnalysis", {}).get("attackDetected"):
                return SafetyResult(False, "Possible prompt injection detected", ["prompt_attack"])
        # 2. Harmful-content check.
        return await self.check_output(text)

    async def check_output(self, text: str) -> SafetyResult:
        from azure.ai.contentsafety.aio import ContentSafetyClient
        from azure.ai.contentsafety.models import AnalyzeTextOptions

        # Analyze the text (the service accepts up to 10,000 characters per call).
        async with ContentSafetyClient(self.endpoint, self.credential) as client:
            result = await client.analyze_text(AnalyzeTextOptions(text=text[:10000]))

        # Collect every category whose severity is at or above our limit.
        flagged = [
            str(c.category) for c in result.categories_analysis if (c.severity or 0) >= self.SEVERITY_LIMIT
        ]
        if flagged:
            return SafetyResult(False, "Harmful content detected", flagged)
        return SafetyResult(True)


# =====================================================================
# POSTGRESQL - the database
# =====================================================================
class PostgresRepository:
    """
    Azure Database for PostgreSQL. Tables are in infra/postgres-schema.sql.
    POSTGRES_DSN should come from Key Vault (via App Configuration).
    """

    def __init__(self, settings: Settings):
        from psycopg_pool import AsyncConnectionPool

        # A pool keeps a few database connections open and reuses them (much faster).
        # open=False: the pool is opened at app startup (see main.py).
        self.pool = AsyncConnectionPool(settings.postgres_dsn, open=False)

    async def _execute(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        """Runs one SQL statement. Returns rows as dicts (or [] if the statement returns no rows)."""
        from psycopg.rows import dict_row

        # Borrow a connection from the pool; it goes back automatically afterwards.
        async with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            # %s placeholders are filled SAFELY by the driver (prevents SQL injection).
            await cur.execute(sql, params)
            return await cur.fetchall() if cur.description else []

    # ---- documents
    async def save_document(self, doc: DocumentRecord) -> None:
        # Insert, or update the status fields if the document already exists ("upsert").
        await self._execute(
            """INSERT INTO documents (id, owner_id, filename, blob_name, status, chunk_count, error)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status,
                 chunk_count = EXCLUDED.chunk_count, error = EXCLUDED.error""",
            (doc.id, doc.owner_id, doc.filename, doc.blob_name, doc.status, doc.chunk_count, doc.error),
        )

    async def get_document(self, doc_id: str) -> DocumentRecord | None:
        rows = await self._execute(
            "SELECT id, owner_id, filename, blob_name, status, chunk_count, error FROM documents WHERE id = %s",
            (doc_id,),
        )
        # **rows[0] fills the DocumentRecord fields from the dict keys.
        return DocumentRecord(**rows[0]) if rows else None

    async def list_documents(self, owner_id: str) -> list[DocumentRecord]:
        rows = await self._execute(
            """SELECT id, owner_id, filename, blob_name, status, chunk_count, error
               FROM documents WHERE owner_id = %s ORDER BY created_at DESC""",
            (owner_id,),
        )
        return [DocumentRecord(**r) for r in rows]

    # ---- feedback
    async def save_feedback(self, item: dict[str, Any]) -> None:
        # %(name)s placeholders are filled from the dict keys.
        await self._execute(
            """INSERT INTO feedback (id, owner_id, conversation_id, question, answer, rating, comment)
               VALUES (%(id)s, %(owner_id)s, %(conversation_id)s, %(question)s, %(answer)s, %(rating)s, %(comment)s)""",
            item,
        )

    async def list_feedback(self) -> list[dict[str, Any]]:
        return await self._execute("SELECT * FROM feedback ORDER BY created_at DESC LIMIT 500")

    # ---- quiz scores
    async def save_score(self, item: dict[str, Any]) -> None:
        await self._execute(
            "INSERT INTO quiz_scores (id, owner_id, topic, score) VALUES (%(id)s, %(owner_id)s, %(topic)s, %(score)s)",
            item,
        )

    async def list_scores(self, owner_id: str) -> list[dict[str, Any]]:
        return await self._execute(
            "SELECT id, owner_id, topic, score FROM quiz_scores WHERE owner_id = %s ORDER BY created_at",
            (owner_id,),
        )


# =====================================================================
# DYNAMIC SESSIONS - safe code sandbox
# =====================================================================
class DynamicSessionsSandbox:
    """
    Azure Container Apps dynamic sessions run untrusted Python in an isolated
    Hyper-V sandbox. Role needed: "Azure ContainerApps Session Executor".
    """

    def __init__(self, settings: Settings):
        self.endpoint = settings.dynamic_sessions_pool_endpoint.rstrip("/")
        self.credential = _credential()

    async def run_python(self, code: str, session_id: str) -> dict[str, Any]:
        # Entra ID token for the dynamic sessions service.
        token = await self.credential.get_token("https://dynamicsessions.io/.default")
        async with httpx.AsyncClient(timeout=60) as client:
            # identifier = which sandbox session to use (one per user here).
            response = await client.post(
                f"{self.endpoint}/code/execute",
                params={"api-version": "2024-02-02-preview", "identifier": session_id},
                headers={"Authorization": f"Bearer {token.token}"},
                json={"properties": {"codeInputType": "inline", "executionType": "synchronous", "code": code}},
            )
            response.raise_for_status()
            return response.json()   # Contains the output, errors and any images


# =====================================================================
# MCP - tools from a real MCP server
# =====================================================================
class RemoteMCPClient:
    """Connects to a real MCP server over Streamable HTTP using the `mcp` Python SDK."""

    def __init__(self, settings: Settings):
        self.url = settings.mcp_server_url

    async def _with_session(self, action):
        """Opens a connection + MCP session, runs `action(session)`, then closes everything."""
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        async with streamablehttp_client(self.url) as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()          # MCP handshake
            return await action(session)

    async def list_tools(self) -> list[dict[str, Any]]:
        async def action(session):
            result = await session.list_tools()
            # Keep only the fields our app uses.
            return [{"name": t.name, "description": t.description, "input_schema": t.inputSchema} for t in result.tools]

        return await self._with_session(action)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def action(session):
            result = await session.call_tool(name, arguments)
            # A tool result is a list of content items; keep the text ones.
            texts = [c.text for c in result.content if getattr(c, "text", None)]
            return {"content": texts, "is_error": result.isError}

        return await self._with_session(action)


# =====================================================================
# DATABRICKS / FABRIC - the data warehouse
# =====================================================================
class DatabricksWarehouse:
    """
    Azure Databricks SQL warehouse, signed in with an Entra ID token.
    For Microsoft Fabric, you would use its SQL endpoint with `pyodbc` and the
    same Entra token approach instead.
    """

    # The fixed application ID of Azure Databricks; tokens are requested for it.
    DATABRICKS_SCOPE = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d/.default"

    def __init__(self, settings: Settings):
        self.hostname = settings.databricks_server_hostname
        self.http_path = settings.databricks_http_path
        self.credential = _credential()

    async def query(self, sql: str) -> list[dict[str, Any]]:
        import asyncio

        from databricks import sql as dbsql

        # Get an Entra ID token for Databricks.
        token = (await self.credential.get_token(self.DATABRICKS_SCOPE)).token

        def run() -> list[dict[str, Any]]:
            # The Databricks connector is synchronous (blocking), so this runs in a thread.
            with dbsql.connect(server_hostname=self.hostname, http_path=self.http_path, access_token=token) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    # Column names + row values -> list of dicts.
                    columns = [c[0] for c in cur.description]
                    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]

        # Run the blocking function without freezing the web server.
        return await asyncio.to_thread(run)


# =====================================================================
# PLEXOS - energy-model API
# =====================================================================
class HttpPlexosClient:
    """
    Calls a PLEXOS REST API. The path below is an EXAMPLE - check your PLEXOS
    API documentation for the real routes and auth method.
    """

    def __init__(self, settings: Settings):
        self.base_url = settings.plexos_base_url.rstrip("/")

    async def list_scenarios(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{self.base_url}/scenarios")
            response.raise_for_status()
            return response.json()
