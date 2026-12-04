"""
services/database.py - Azure Database for PostgreSQL.

Tables: infra/postgres-schema.sql. The API writes documents (new records,
deletes), feedback and quiz scores; it READS evaluations, which the
Functions service writes.
POSTGRES_DSN should come from Key Vault (through App Configuration).
"""

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import Settings
from app.models import DocumentRecord

_DOC_COLUMNS = "id, owner_id, filename, blob_name, status, chunk_count, error"


class PostgresRepository:
    def __init__(self, settings: Settings):
        # A pool keeps a few connections open and reuses them.
        # open=False: opened at startup by Services.open() (see container.py).
        self.pool = AsyncConnectionPool(settings.postgres_dsn, min_size=1, max_size=10, open=False)

    async def _execute(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        """Runs one statement. %s / %(name)s placeholders are filled SAFELY (no SQL injection)."""
        async with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(sql, params)
            return await cur.fetchall() if cur.description else []

    # ---------------------------------------------------------------- documents
    async def create_document(self, doc: DocumentRecord) -> None:
        await self._execute(
            f"INSERT INTO documents ({_DOC_COLUMNS}) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (doc.id, doc.owner_id, doc.filename, doc.blob_name, doc.status, doc.chunk_count, doc.error),
        )

    async def get_document(self, doc_id: str, owner_id: str) -> DocumentRecord | None:
        """Only returns the document if it belongs to owner_id."""
        rows = await self._execute(
            f"SELECT {_DOC_COLUMNS} FROM documents WHERE id = %s AND owner_id = %s", (doc_id, owner_id)
        )
        return DocumentRecord(**rows[0]) if rows else None

    async def list_documents(self, owner_id: str) -> list[DocumentRecord]:
        rows = await self._execute(
            f"SELECT {_DOC_COLUMNS} FROM documents WHERE owner_id = %s ORDER BY created_at DESC", (owner_id,)
        )
        return [DocumentRecord(**r) for r in rows]

    async def delete_document(self, doc_id: str, owner_id: str) -> None:
        await self._execute("DELETE FROM documents WHERE id = %s AND owner_id = %s", (doc_id, owner_id))

    # ---------------------------------------------------------------- feedback
    async def save_feedback(self, item: dict[str, Any]) -> None:
        await self._execute(
            """INSERT INTO feedback (id, owner_id, conversation_id, answer_id, question, answer, rating, comment)
               VALUES (%(id)s, %(owner_id)s, %(conversation_id)s, %(answer_id)s, %(question)s,
                       %(answer)s, %(rating)s, %(comment)s)""",
            item,
        )

    async def list_feedback(self) -> list[dict[str, Any]]:
        return await self._execute("SELECT * FROM feedback ORDER BY created_at DESC LIMIT 500")

    # ---------------------------------------------------------------- evaluations (written by Functions)
    async def list_evaluations(self) -> list[dict[str, Any]]:
        return await self._execute("SELECT * FROM answer_evaluations ORDER BY created_at DESC LIMIT 500")

    # ---------------------------------------------------------------- quiz scores
    async def save_score(self, item: dict[str, Any]) -> None:
        await self._execute(
            "INSERT INTO quiz_scores (id, owner_id, topic, score) VALUES (%(id)s, %(owner_id)s, %(topic)s, %(score)s)",
            item,
        )

    async def list_scores(self, owner_id: str) -> list[dict[str, Any]]:
        return await self._execute(
            "SELECT id, owner_id, topic, score FROM quiz_scores WHERE owner_id = %s ORDER BY created_at", (owner_id,)
        )

    # ---------------------------------------------------------------- lifecycle
    async def open(self) -> None:
        await self.pool.open(wait=True)   # Fail at startup if the database can't be reached

    async def close(self) -> None:
        await self.pool.close()
