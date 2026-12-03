"""
api/documents.py - Upload study notes and see their processing status.

POST /api/documents   (multipart form, field "file")  -> saves file, queues a job
GET  /api/documents                                   -> your documents and their status

Only .txt and .md files are accepted to keep the project simple. To support
PDFs later, extract the text in the worker (e.g. with `pypdf` or Azure AI
Document Intelligence) before chunking.
"""

# ---------------------------------------------------------------- imports
import uuid
from dataclasses import asdict
from pathlib import PurePath                          # Safe file-name handling

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.services.container import Services
from app.services.interfaces import DocumentRecord
from app.workers.ingest_worker import process_pending_jobs

router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {".txt", ".md"}     # File types we accept
MAX_BYTES = 2 * 1024 * 1024              # 2 MB size limit


@router.post("", status_code=status.HTTP_202_ACCEPTED)   # 202 = "accepted, processing later"
async def upload_document(
    file: UploadFile,                                     # The uploaded file
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> dict:

    # ---- 1. Clean the file name. Keep only the last part, so "../../etc/passwd" becomes "passwd".
    filename = PurePath(file.filename or "notes.txt").name

    # ---- 2. Check the file type.
    if PurePath(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only .txt and .md files are supported")

    # ---- 3. Read the file, but at most 2 MB + 1 byte (so we can tell if it's too big
    #         without reading a huge file into memory).
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File is larger than 2 MB")

    # ---- 4. Create the document record. Files go under the user's own folder.
    doc_id = uuid.uuid4().hex
    doc = DocumentRecord(id=doc_id, owner_id=user.object_id, filename=filename,
                         blob_name=f"{user.object_id}/{doc_id}/{filename}")

    # ---- 5. Save the file, save the record, and queue the processing job.
    await services.blobs.put(doc.blob_name, data)
    await services.repo.save_document(doc)
    await services.queue.send({"document_id": doc_id})

    # ---- 6. DUMMY MODE: no separate worker is running, so process the job right now.
    if services.is_dummy:
        await process_pending_jobs(services)
        doc = await services.repo.get_document(doc_id) or doc   # Re-read to get the new status

    return asdict(doc)


@router.get("")
async def list_documents(
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> list[dict]:
    """Returns only the caller's own documents."""
    return [asdict(d) for d in await services.repo.list_documents(user.object_id)]
