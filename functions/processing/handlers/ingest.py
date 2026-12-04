"""
handlers/ingest.py - Reacts to DocumentUploaded.

    read file (Blob Storage)
      -> split into chunks (LangChain)
      -> embed chunks (Azure OpenAI)
      -> write chunks (Azure AI Search)
      -> status ready / failed (PostgreSQL)

Retries: temporary errors re-raise (Service Bus redelivers); permanent errors
and the last attempt mark the document "failed".
"""

import logging

from processing.chunking import chunk_document
from processing.dependencies import Deps
from processing.events import DocumentUploaded
from processing.retry import PermanentError, should_retry

logger = logging.getLogger(__name__)


async def handle_document_uploaded(event: DocumentUploaded, deps: Deps,
                                   attempt: int = 1, max_attempts: int = 1) -> None:
    # ---- 1. The record must still exist (the user may have deleted it already).
    doc = await deps.db.get_document(event.document_id)
    if doc is None:
        logger.info("Document %s no longer exists - nothing to ingest", event.document_id)
        return
    await deps.db.set_document_status(doc["id"], "processing")

    try:
        # ---- 2. Read the file as text.
        raw = await deps.blobs.get(doc["blob_name"])   # Raises FileNotFound (permanent) if missing
        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            raise PermanentError("The file is empty")

        # ---- 3. Split. Chunk IDs are "<document_id>-<n>", so a retry overwrites, never duplicates.
        s = deps.settings
        chunks = chunk_document(text, doc["id"], doc["owner_id"], doc["filename"],
                                chunk_size=s.chunk_size, chunk_overlap=s.chunk_overlap)

        # ---- 4. Embed and index, one batch at a time.
        for start in range(0, len(chunks), s.embed_batch_size):
            batch = chunks[start : start + s.embed_batch_size]
            vectors = await deps.embedder.embed([c.text for c in batch])
            await deps.index.upsert(batch, vectors)

    except Exception as exc:  # noqa: BLE001 - every failure is either retried or recorded
        if should_retry(exc, attempt, max_attempts):
            logger.warning("Ingest %s failed (attempt %d/%d), retrying: %s", doc["id"], attempt, max_attempts, exc)
            await deps.db.set_document_status(
                doc["id"], "queued", error=f"Temporary problem, retrying (attempt {attempt} of {max_attempts})")
            raise   # Service Bus will deliver the message again
        logger.exception("Ingest %s failed permanently", doc["id"])
        await deps.db.set_document_status(doc["id"], "failed", error=str(exc)[:500])
        return

    # ---- 5. Done. If the record vanished while we worked (deleted mid-way),
    #         remove the chunks we just wrote so nothing is left behind.
    still_exists = await deps.db.set_document_status(doc["id"], "ready", chunk_count=len(chunks))
    if not still_exists:
        await deps.index.delete_document_chunks(doc["id"])
        logger.info("Document %s was deleted during ingest - removed its chunks", doc["id"])
