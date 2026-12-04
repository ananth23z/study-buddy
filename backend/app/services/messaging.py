"""
services/messaging.py - Publishes events to Azure Service Bus.

The API is a PUBLISHER only. It never receives messages; the Functions
service subscribes to the queues.
Role needed (API identity): "Azure Service Bus Data Sender".
"""

from azure.servicebus import ServiceBusMessage
from azure.servicebus.aio import ServiceBusClient
from pydantic import BaseModel

from app.config import Settings
from app.services.identity import credential


class ServiceBusPublisher:
    def __init__(self, settings: Settings):
        # Connection string if given, otherwise namespace + managed identity.
        if settings.azure_servicebus_connection_string:
            self.client = ServiceBusClient.from_connection_string(settings.azure_servicebus_connection_string)
        else:
            self.client = ServiceBusClient(
                fully_qualified_namespace=settings.azure_servicebus_namespace, credential=credential
            )

    async def publish(self, queue: str, event: BaseModel) -> None:
        """Sends one event (a pydantic model from events/contracts.py) as JSON."""
        message = ServiceBusMessage(
            event.model_dump_json(),          # The event as JSON text
            content_type="application/json",
            subject=type(event).__name__,     # e.g. "DocumentUploaded" - handy when browsing the queue
        )
        async with self.client.get_queue_sender(queue) as sender:
            await sender.send_messages(message)

    async def close(self) -> None:
        await self.client.close()
