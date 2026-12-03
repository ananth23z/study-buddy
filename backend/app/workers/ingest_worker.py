"""
workers/ingest_worker.py - Turns uploaded files into searchable chunks.

WHY A SEPARATE WORKER?
Chunking and embedding a big document can take a while. Instead of making
the user wait, the upload endpoint just saves the file and puts a JOB on a
queue. This worker picks jobs up and does the slow work in the background.

    Upload endpoint --(job)--> Queue (Service Bus) --> this worker
                                                       |- read file (Blob Storage)
                                                       |- split into chunks (LangChain)
                                                       |- embed chunks (Azure OpenAI)
                                                       |- save to index (AI Search)
                                                       '- update status (PostgreSQL)

DUMMY MODE: the API calls `process_pending_jobs` right after each upload,
            so you don't need to run anything extra.
AZURE MODE: run it as its own Container App:
                python -m app.workers.ingest_worker
"""

# ---------------------------------------------------------------- imports
import asyncio
import logging

from app.ai.rag import chunk_document
from app.services.container import Services

logger = logging.getLogger(__name__)

# Embed chunks in small groups to stay under the AI service's request limits.
EMBED_BATCH_SIZE = 16


async def process_job(job: dict, services: Services) -> None:
    """Processes ONE uploaded document."""
    # ---- Find the document record. A job for a deleted document is skipped.
    doc = await services.repo.get_document(job["document_id"])
    if doc is None:
        logger.warning("Job for unknown document %s - skipping", job["document_id"])
        return

    # ---- Mark it "processing" so the user sees progress.
    doc.status = "processing"
    await services.repo.save_document(doc)

    try:
        # ---- Read the file and turn bytes into text.
        # errors="replace": strange characters become "?" instead of crashing.
        raw = await services.blobs.get(doc.blob_name)
        text = raw.decode("utf-8", errors="replace")

        # ---- Split into chunks.
        chunks = chunk_document(text, doc.id, doc.owner_id, doc.filename)

        # ---- Embed and index the chunks, one batch at a time.
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[start : start + EMBED_BATCH_SIZE]
            vectors = await services.llm.embed([c.text for c in batch])
            await services.search.upsert(batch, vectors)

        # ---- Success.
        doc.status, doc.chunk_count = "ready", len(chunks)
    except Exception as exc:  # noqa: BLE001 - record ANY failure on the document
        # ---- Failure: log it and show a short error to the user.
        logger.exception("Ingest failed for %s", doc.id)
        doc.status, doc.error = "failed", str(exc)[:500]

    # ---- Save the final status (ready or failed).
    await services.repo.save_document(doc)


async def process_pending_jobs(services: Services) -> int:
    """Processes every job currently on the queue. Returns how many were handled."""
    handled = 0
    # Keep taking batches until the queue is empty.
    while jobs := await services.queue.receive(max_messages=10):
        for job in jobs:
            await process_job(job, services)
            handled += 1
    return handled


async def run_forever() -> None:
    """AZURE MODE entry point: keep checking the queue, forever."""
    # Imported here because only this standalone mode needs them.
    from app.config import get_settings
    from app.observability import configure_telemetry
    from app.services.container import build_services

    # ---- Same setup steps as the API (see main.py).
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    configure_telemetry(settings)
    services = build_services(settings)
    # The Postgres connection pool must be opened before use.
    if hasattr(services.repo, "pool"):
        await services.repo.pool.open()

    logger.info("Ingest worker started (dummy=%s)", services.is_dummy)

    # ---- Main loop.
    while True:
        if await process_pending_jobs(services) == 0:
            await asyncio.sleep(2)  # Nothing to do - wait a little before asking again


# Runs only when started directly:  python -m app.workers.ingest_worker
if __name__ == "__main__":
    asyncio.run(run_forever())
