"""
handlers/delete.py - Reacts to DocumentDeleted.

The API already deleted the database record. Here we remove what's left:
the chunks in Azure AI Search and the file in Blob Storage.

Both steps are safe to repeat (deleting something already gone is fine), so
on ANY error we simply re-raise: Service Bus retries, and if it still fails
after the last attempt, the message lands in the dead-letter queue where an
operator can see it. Deletes must never be silently dropped (privacy).
"""

import logging

from processing.dependencies import Deps
from processing.events import DocumentDeleted

logger = logging.getLogger(__name__)


async def handle_document_deleted(event: DocumentDeleted, deps: Deps,
                                  attempt: int = 1, max_attempts: int = 1) -> None:
    removed = await deps.index.delete_document_chunks(event.document_id)   # 1. search chunks
    await deps.blobs.delete(event.blob_name)                               # 2. the file
    logger.info("Deleted document %s: %d chunks + file (attempt %d)", event.document_id, removed, attempt)
