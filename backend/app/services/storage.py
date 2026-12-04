"""
services/storage.py - Azure Blob Storage, UPLOAD side.

The API only saves new files. Reading them (ingest) and deleting them is the
Functions service's job.
Role needed (API identity): "Storage Blob Data Contributor" on the `uploads` container.
"""

from azure.storage.blob.aio import BlobServiceClient

from app.config import Settings
from app.services.identity import credential


class AzureBlobStore:
    def __init__(self, settings: Settings):
        # Connection string if given, otherwise account URL + managed identity.
        if settings.azure_storage_connection_string:
            service = BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)
        else:
            service = BlobServiceClient(account_url=settings.azure_blob_account_url, credential=credential)
        self.service = service
        self.container = service.get_container_client(settings.azure_blob_container)

    async def put(self, name: str, data: bytes) -> None:
        """Saves a file (overwrites if the name already exists)."""
        await self.container.upload_blob(name=name, data=data, overwrite=True)

    async def close(self) -> None:
        await self.service.close()
