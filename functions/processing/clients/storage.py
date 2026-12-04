"""
storage.py - Blob Storage: READ uploaded files and DELETE them.
Role needed (Functions identity): "Storage Blob Data Contributor" on the `uploads` container.
"""

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob.aio import BlobServiceClient

from processing.clients.identity import credential
from processing.config import Settings
from processing.retry import FileNotFound


class BlobReader:
    def __init__(self, settings: Settings):
        if settings.azure_storage_connection_string:
            self.service = BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)
        else:
            self.service = BlobServiceClient(account_url=settings.azure_blob_account_url, credential=credential)
        self.container = self.service.get_container_client(settings.azure_blob_container)

    async def get(self, name: str) -> bytes:
        try:
            downloader = await self.container.download_blob(name)
            return await downloader.readall()
        except ResourceNotFoundError as exc:
            raise FileNotFound(f"The uploaded file is missing: {name}") from exc

    async def delete(self, name: str) -> None:
        """Deletes the file. Already gone counts as success (safe to run twice)."""
        try:
            await self.container.delete_blob(name)
        except ResourceNotFoundError:
            pass

    async def close(self) -> None:
        await self.service.close()
