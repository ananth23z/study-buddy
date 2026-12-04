"""
tests/test_security.py - Security rules that must never break.
"""

import pytest

from app.ai.sql_gate import SQLGateError, check_sql


# ---------------------------------------------------------------- real sign-in checks
def test_requests_without_a_valid_token_are_rejected(make_client):
    client = make_client(user=None)   # None = the REAL Entra ID check, no test user
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    # Health probes stay public.
    assert client.get("/health/live").status_code == 200


# ---------------------------------------------------------------- SQL gate
@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM course_stats",
        "DROP TABLE course_stats",
        "SELECT * FROM course_stats; DROP TABLE course_stats",
        "SELECT * FROM secret_admin_data",
        "SELECT * FROM course_stats JOIN secret_admin_data ON 1=1",
        "SELECT * FROM (SELECT * FROM secret_admin_data) AS t",
        "UPDATE course_stats SET avg_score = 0",
    ],
)
def test_sql_gate_blocks_dangerous_queries(sql):
    with pytest.raises(SQLGateError):
        check_sql(sql)


def test_sql_gate_adds_a_row_limit():
    assert "LIMIT 100" in check_sql("SELECT * FROM course_stats")
    assert "LIMIT 100" in check_sql("SELECT * FROM course_stats LIMIT 100000")
    assert "LIMIT 5" in check_sql("SELECT * FROM course_stats LIMIT 5")


# ---------------------------------------------------------------- input validation
def test_conversation_id_must_be_simple(client):
    # Only letters, digits, - and _ : nothing that could confuse the checkpointer's thread IDs.
    response = client.post("/api/chat", json={"message": "hi", "conversation_id": "a:b/../c"})
    assert response.status_code == 422
