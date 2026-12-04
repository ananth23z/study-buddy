"""
services/tools.py - OPTIONAL tools. Each one is created only if its setting is
filled in; otherwise it's None and its endpoint answers 503 "not configured".

  DynamicSessionsSandbox  - Azure Container Apps dynamic sessions (safe code execution)
                            Role: "Azure ContainerApps Session Executor"
  RemoteMCPClient         - a remote MCP server (Streamable HTTP)
  DatabricksWarehouse     - Azure Databricks SQL warehouse, Entra ID token
                            (for Microsoft Fabric: its SQL endpoint via pyodbc, same token idea)
"""

import asyncio
from typing import Any

import httpx

from app.config import Settings
from app.services.identity import credential


class DynamicSessionsSandbox:
    API_VERSION = "2024-02-02-preview"

    def __init__(self, settings: Settings):
        self.endpoint = settings.dynamic_sessions_pool_endpoint.rstrip("/")

    async def run_python(self, code: str, session_id: str) -> dict[str, Any]:
        """Runs untrusted Python in an isolated Hyper-V sandbox; one session per user."""
        token = await credential.get_token("https://dynamicsessions.io/.default")
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{self.endpoint}/code/execute",
                params={"api-version": self.API_VERSION, "identifier": session_id},
                headers={"Authorization": f"Bearer {token.token}"},
                json={"properties": {"codeInputType": "inline", "executionType": "synchronous", "code": code}},
            )
            response.raise_for_status()
            return response.json()


class RemoteMCPClient:
    def __init__(self, settings: Settings):
        self.url = settings.mcp_server_url

    async def _with_session(self, action):
        """Opens a connection + MCP session, runs `action(session)`, then closes everything."""
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        async with streamablehttp_client(self.url) as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()   # MCP handshake
            return await action(session)

    async def list_tools(self) -> list[dict[str, Any]]:
        async def action(session):
            result = await session.list_tools()
            return [{"name": t.name, "description": t.description, "input_schema": t.inputSchema}
                    for t in result.tools]

        return await self._with_session(action)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def action(session):
            result = await session.call_tool(name, arguments)
            texts = [c.text for c in result.content if getattr(c, "text", None)]
            return {"content": texts, "is_error": result.isError}

        return await self._with_session(action)


class DatabricksWarehouse:
    # Fixed application ID of Azure Databricks; tokens are requested for it.
    DATABRICKS_SCOPE = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d/.default"

    def __init__(self, settings: Settings):
        self.hostname = settings.databricks_server_hostname
        self.http_path = settings.databricks_http_path

    async def query(self, sql: str) -> list[dict[str, Any]]:
        """Runs SQL that ALREADY passed the SQL access gate."""
        from databricks import sql as dbsql

        token = (await credential.get_token(self.DATABRICKS_SCOPE)).token

        def run() -> list[dict[str, Any]]:   # The connector is blocking, so it runs in a thread
            with dbsql.connect(server_hostname=self.hostname, http_path=self.http_path,
                               access_token=token) as conn, conn.cursor() as cur:
                cur.execute(sql)
                columns = [c[0] for c in cur.description]
                return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]

        return await asyncio.to_thread(run)
