"""
api/data.py - Tools and data sources (Admin only).

POST /api/data/sql                run a SELECT through the SQL access gate
                                  (Databricks/Fabric in Azure mode, SQLite in dummy mode)
GET  /api/data/tools              list tools from the MCP server
POST /api/data/tools/call         call an MCP tool, e.g. {"name": "define_term", "arguments": {"term": "rag"}}
GET  /api/data/plexos/scenarios   list PLEXOS scenarios

In a bigger version, the LangGraph agent would call these as TOOLS by
itself. They're plain endpoints here so you can try each one directly.
"""

# ---------------------------------------------------------------- imports
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.ai.sql_gate import SQLGateError, check_sql
from app.api.deps import get_services
from app.auth.entra import require_roles
from app.services.container import Services

# dependencies=[...] on the ROUTER applies the Admin check to EVERY endpoint in this file.
router = APIRouter(prefix="/api/data", tags=["data"], dependencies=[Depends(require_roles("Admin"))])


class SQLRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=5000)


class ToolCall(BaseModel):
    name: str = Field(max_length=100)       # Tool name, e.g. "define_term"
    arguments: dict[str, Any] = {}          # Tool input, e.g. {"term": "rag"}


@router.post("/sql")
async def run_sql(body: SQLRequest, services: Services = Depends(get_services)) -> dict:
    # Different databases speak slightly different SQL ("dialects").
    dialect = "sqlite" if services.is_dummy else "databricks"

    # ---- 1. Check the SQL. Anything unsafe stops here with a 400 error.
    try:
        safe_sql = check_sql(body.sql, dialect=dialect)
    except SQLGateError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Blocked by SQL gate: {exc}") from exc

    # ---- 2. Run only the checked SQL, and show which SQL actually ran.
    rows = await services.warehouse.query(safe_sql)
    return {"sql": safe_sql, "rows": rows}


@router.get("/tools")
async def list_tools(services: Services = Depends(get_services)) -> list[dict]:
    """Asks the MCP server which tools it offers."""
    return await services.mcp.list_tools()


@router.post("/tools/call")
async def call_tool(body: ToolCall, services: Services = Depends(get_services)) -> dict:
    """Calls one MCP tool. An unknown tool name gives a 400 error."""
    try:
        return await services.mcp.call_tool(body.name, body.arguments)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/plexos/scenarios")
async def plexos_scenarios(services: Services = Depends(get_services)) -> list[dict]:
    """Lists scenarios from the PLEXOS API (sample data in dummy mode)."""
    return await services.plexos.list_scenarios()
