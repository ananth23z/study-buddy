"""
services/search.py - Azure AI Search, READ side (hybrid search).

The API only SEARCHES. Writing and deleting chunks is the Functions service's job.
Role needed (API identity): "Search Index Data Reader".
Index schema: infra/search-index.json.
"""

from azure.search.documents.aio import SearchClient
from azure.search.documents.models import VectorizedQuery

from app.config import Settings
from app.models import SearchHit
from app.services.identity import credential


class AzureSearchReader:
    def __init__(self, settings: Settings):
        self.client = SearchClient(
            endpoint=settings.azure_search_endpoint,
            index_name=settings.azure_search_index,
            credential=credential,
        )

    async def search(self, query: str, query_vector: list[float], owner_id: str, top_k: int = 4) -> list[SearchHit]:
        """
        HYBRID search: keyword (BM25) + vector in ONE request. Azure merges the
        two result lists (Reciprocal Rank Fusion). Only this user's chunks.
        """
        safe_owner = owner_id.replace("'", "''")   # Escape quotes for the OData filter
        results = await self.client.search(
            search_text=query,                                         # keyword part
            vector_queries=[VectorizedQuery(vector=query_vector, k_nearest_neighbors=top_k,
                                            fields="text_vector")],    # vector part
            filter=f"owner_id eq '{safe_owner}'",                      # SECURITY: own notes only
            select=["id", "document_id", "filename", "text"],
            top=top_k,
        )
        return [
            SearchHit(chunk_id=r["id"], document_id=r["document_id"], filename=r["filename"],
                      text=r["text"], score=float(r["@search.score"]))
            async for r in results
        ]

    async def close(self) -> None:
        await self.client.close()
