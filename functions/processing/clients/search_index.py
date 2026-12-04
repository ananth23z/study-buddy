"""
search_index.py - Azure AI Search, WRITE side: add and remove chunks.
Role needed (Functions identity): "Search Index Data Contributor".
Index schema: infra/search-index.json.
"""

from azure.search.documents.aio import SearchClient

from processing.chunking import Chunk
from processing.clients.identity import credential
from processing.config import Settings


class SearchIndexWriter:
    def __init__(self, settings: Settings):
        self.client = SearchClient(endpoint=settings.azure_search_endpoint,
                                   index_name=settings.azure_search_index, credential=credential)

    async def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        """Insert or overwrite chunks. Fixed chunk IDs make retries safe (no duplicates)."""
        documents = [
            {"id": c.id, "document_id": c.document_id, "owner_id": c.owner_id, "filename": c.filename,
             "text": c.text, "position": c.position, "text_vector": v}
            for c, v in zip(chunks, vectors, strict=True)
        ]
        await self.client.merge_or_upload_documents(documents)

    async def delete_document_chunks(self, document_id: str) -> int:
        """Removes every chunk of one document. Returns how many were deleted."""
        safe_id = document_id.replace("'", "''")
        deleted = 0
        while True:
            # Find (up to) 1000 chunk IDs of this document...
            results = await self.client.search(search_text="*", filter=f"document_id eq '{safe_id}'",
                                               select=["id"], top=1000)
            ids = [{"id": r["id"]} async for r in results]
            if not ids:
                return deleted
            # ...and delete them, then look again until none are left.
            await self.client.delete_documents(ids)
            deleted += len(ids)

    async def close(self) -> None:
        await self.client.close()
