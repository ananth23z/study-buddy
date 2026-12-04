"""
database.py - PostgreSQL: document status updates and answer evaluations.
POSTGRES_DSN should come from Key Vault (through App Configuration).
"""

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from processing.config import Settings


class Database:
    def __init__(self, settings: Settings):
        # Small pool: each Function instance handles only a few messages at once (host.json).
        self.pool = AsyncConnectionPool(settings.postgres_dsn, min_size=1, max_size=4, open=False)

    async def open(self) -> None:
        await self.pool.open(wait=True)

    async def get_document(self, document_id: str) -> dict[str, Any] | None:
        async with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT id, owner_id, filename, blob_name, status FROM documents WHERE id = %s",
                              (document_id,))
            return await cur.fetchone()

    async def set_document_status(self, document_id: str, status: str,
                                  chunk_count: int = 0, error: str | None = None) -> bool:
        """Updates the status. Returns False if the document no longer exists (deleted meanwhile)."""
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                "UPDATE documents SET status = %s, chunk_count = %s, error = %s WHERE id = %s",
                (status, chunk_count, error, document_id),
            )
            return cur.rowcount > 0

    async def save_evaluation(self, item: dict[str, Any]) -> None:
        """ON CONFLICT DO NOTHING: a redelivered event can't create a duplicate row."""
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """INSERT INTO answer_evaluations
                     (answer_id, owner_id, conversation_id, question, answer, source_count, groundedness, evaluator)
                   VALUES (%(answer_id)s, %(owner_id)s, %(conversation_id)s, %(question)s, %(answer)s,
                           %(source_count)s, %(groundedness)s, %(evaluator)s)
                   ON CONFLICT (answer_id) DO NOTHING""",
                item,
            )

    async def close(self) -> None:
        await self.pool.close()
