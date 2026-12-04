"""
api/data.py - Tools and data sources (Admin only). Each answers 503 if not configured.

POST /api/data/sql          run a SELECT through the SQL access gate (Databricks)
GET  /api/data/tools        list tools from the MCP server
POST /api/data/tools/call   call an MCP tool

In a bigger version, the LangGraph agent would call these as tools itself.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.ai.sql_gate import SQLGateError, check_sql
from app.api.deps import get_services
from app.auth.entra import require_roles
from app.services.container import Services

# The Admin check applies to EVERY endpoint in this router.
router = APIRouter(prefix="/api/data", tags=["data"], dependencies=[Depends(require_roles("Admin"))])


class SQLRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=5000)


class ToolCall(BaseModel):
    name: str = Field(max_length=100)
    arguments: dict[str, Any] = {}


def _not_configured(feature: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"{feature} is not configured")


@router.post("/sql")
async def run_sql(body: SQLRequest, services: Services = Depends(get_services)) -> dict:
    if services.warehouse is None:
        raise _not_configured("Databricks")
    try:
        safe_sql = check_sql(body.sql, dialect="databricks")   # Parse + rules; unsafe SQL stops here
    except SQLGateError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Blocked by SQL gate: {exc}") from exc
    return {"sql": safe_sql, "rows": await services.warehouse.query(safe_sql)}


@router.get("/tools")
async def list_tools(services: Services = Depends(get_services)) -> list[dict]:
    if services.mcp is None:
        raise _not_configured("MCP server")
    return await services.mcp.list_tools()


@router.post("/tools/call")
async def call_tool(body: ToolCall, services: Services = Depends(get_services)) -> dict:
    if services.mcp is None:
        raise _not_configured("MCP server")
    return await services.mcp.call_tool(body.name, body.arguments)
