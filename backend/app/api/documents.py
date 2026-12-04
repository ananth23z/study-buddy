"""
api/documents.py - Upload, list and delete study notes.

POST   /api/documents        save the file + record, PUBLISH document-uploaded
GET    /api/documents        your documents and their status
DELETE /api/documents/{id}   delete the record, PUBLISH document-deleted

This API never processes documents. The Functions service reacts to the events:
  document-uploaded -> ingest_document: split, embed, index, set status ready/failed
  document-deleted  -> delete_document: remove the chunks from the index and the file

Only .txt and .md are accepted to keep the project simple. To support PDFs,
extract their text in the Functions service (e.g. Azure AI Document Intelligence).
"""

import uuid
from dataclasses import asdict
from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status

from app.api.deps import get_services
from app.auth.entra import CurrentUser, get_current_user
from app.events.contracts import (
    DOCUMENT_DELETED_QUEUE,
    DOCUMENT_UPLOADED_QUEUE,
    DocumentDeleted,
    DocumentUploaded,
)
from app.models import DocumentRecord
from app.services.container import Services

router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {".txt", ".md"}
MAX_BYTES = 2 * 1024 * 1024   # 2 MB


@router.post("", status_code=status.HTTP_202_ACCEPTED)   # 202 = accepted, processed later
async def upload_document(
    file: UploadFile,
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> dict:
    # ---- 1. Keep only the last part of the name: "../../x.txt" -> "x.txt".
    filename = PurePath(file.filename or "notes.txt").name

    # ---- 2. Type and size checks (read at most 2 MB + 1 byte).
    if PurePath(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only .txt and .md files are supported")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File is larger than 2 MB")

    # ---- 3. The record; the file goes under the user's own folder.
    doc_id = uuid.uuid4().hex
    doc = DocumentRecord(id=doc_id, owner_id=user.object_id, filename=filename,
                         blob_name=f"{user.object_id}/{doc_id}/{filename}")

    # ---- 4. File first, record second, event LAST - so the Function always finds both.
    await services.blobs.put(doc.blob_name, data)
    await services.repo.create_document(doc)
    await services.bus.publish(DOCUMENT_UPLOADED_QUEUE, DocumentUploaded(document_id=doc_id))

    # Status is "queued"; the browser polls GET /api/documents until ready/failed.
    return asdict(doc)


@router.get("")
async def list_documents(
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> list[dict]:
    return [asdict(d) for d in await services.repo.list_documents(user.object_id)]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    user: CurrentUser = Depends(get_current_user),
    services: Services = Depends(get_services),
) -> Response:
    # ---- 1. Only the owner can delete. Someone else's ID looks exactly like "not found".
    doc = await services.repo.get_document(document_id, user.object_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")

    # ---- 2. Remove the record now, so it disappears from the list immediately...
    await services.repo.delete_document(document_id, user.object_id)

    # ---- 3. ...and let the Functions service clean up the file and the search chunks.
    #         Until that runs (usually seconds), its chunks can still appear in answers:
    #         this is "eventual consistency", normal in event-driven systems.
    await services.bus.publish(
        DOCUMENT_DELETED_QUEUE,
        DocumentDeleted(document_id=doc.id, owner_id=doc.owner_id, blob_name=doc.blob_name),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
