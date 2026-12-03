"""
tests/test_security.py - Security rules that must never break.
"""

import pytest

from app.ai.sql_gate import SQLGateError, check_sql
from app.config import Settings, get_settings
from app.main import app


# ---------------------------------------------------------------- SQL gate
# parametrize = run the same test once for EACH SQL string below.
@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM course_stats",                                   # Not a SELECT
        "DROP TABLE course_stats",                                    # Not a SELECT
        "SELECT * FROM course_stats; DROP TABLE course_stats",        # Two statements
        "SELECT * FROM secret_admin_data",                            # Table not allowed
        "SELECT * FROM course_stats JOIN secret_admin_data ON 1=1",   # Hidden in a JOIN
        "SELECT * FROM (SELECT * FROM secret_admin_data) AS t",       # Hidden in a subquery
        "UPDATE course_stats SET avg_score = 0",                      # Not a SELECT
    ],
)
def test_sql_gate_blocks_dangerous_queries(sql):
    # Each of these must raise SQLGateError.
    with pytest.raises(SQLGateError):
        check_sql(sql)


def test_sql_gate_adds_a_row_limit():
    assert "LIMIT 100" in check_sql("SELECT * FROM course_stats")              # No LIMIT -> added
    assert "LIMIT 100" in check_sql("SELECT * FROM course_stats LIMIT 100000")  # Too big -> lowered
    assert "LIMIT 5" in check_sql("SELECT * FROM course_stats LIMIT 5")        # Small -> kept


# ---------------------------------------------------------------- Azure-mode sign-in
def test_azure_mode_requires_a_token(client):
    """The dummy-mode 'no sign-in' shortcut must NOT apply in Azure mode."""
    # Settings that say "Azure mode", with example IDs.
    azure_settings = Settings(
        use_dummy_services=False,
        azure_tenant_id="00000000-0000-0000-0000-000000000000",
        azure_api_client_id="00000000-0000-0000-0000-000000000000",
    )
    # Swap ONLY the settings that endpoints receive; the services stay dummy,
    # so no Azure call is made.
    app.dependency_overrides[get_settings] = lambda: azure_settings
    try:
        # No token -> 401.
        assert client.get("/api/me").status_code == 401
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
        # Garbage token -> 401.
        bad = client.get("/api/me", headers={"Authorization": "Bearer not-a-real-token"})
        assert bad.status_code == 401
    finally:
        # Always undo the swap so other tests are not affected.
        app.dependency_overrides.clear()


# ---------------------------------------------------------------- data separation
def test_users_only_see_their_own_notes():
    """Search must filter by owner, so user B never gets user A's chunks."""
    import asyncio

    from app.ai.rag import chunk_document
    from app.services.dummy import DummySearchIndex, dummy_embedding

    async def scenario():
        index = DummySearchIndex()
        # User A uploads a note.
        chunks = chunk_document("Secret exam answers about photosynthesis", "d1", "user-a", "a.txt")
        await index.upsert(chunks, [dummy_embedding(c.text) for c in chunks])
        # Both users search for the same word.
        query = "photosynthesis"
        own = await index.search(query, dummy_embedding(query), owner_id="user-a")
        other = await index.search(query, dummy_embedding(query), owner_id="user-b")
        return own, other

    own, other = asyncio.run(scenario())
    # A finds it; B gets nothing.
    assert len(own) == 1 and other == []


def test_upload_strips_path_from_filename(client):
    # A file name that tries to escape its folder is cleaned to just "evil.txt".
    response = client.post("/api/documents", files={"file": ("../../evil.txt", b"hello", "text/plain")})
    assert response.json()["filename"] == "evil.txt"
