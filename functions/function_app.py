"""
function_app.py - The Functions service: Study Buddy's event-driven processing.

    queue document-uploaded  ->  ingest_document   ->  processing/handlers/ingest.py
    queue document-deleted   ->  delete_document   ->  processing/handlers/delete.py
    queue answer-completed   ->  evaluate_answer   ->  processing/handlers/evaluate.py

Each Function wakes up when Service Bus delivers a message, runs one handler,
and sleeps again. Azure adds instances when messages pile up and scales to
zero when idle (Flex Consumption plan).

MESSAGE OUTCOMES
  Function returns         -> message completed (removed from the queue)
  Function raises          -> Service Bus redelivers it later, up to the queue's
                              "Max delivery count" (5), then dead-letters it
  Unreadable message       -> logged as an error and completed (retrying the
                              same bytes can't help)

"ServiceBusConnection" names a group of app settings. With managed identity:
    ServiceBusConnection__fullyQualifiedNamespace = <namespace>.servicebus.windows.net
or with a connection string:
    ServiceBusConnection = Endpoint=sb://...
"""

import logging

import azure.functions as func

from processing.dependencies import get_deps
from processing.events import (
    ANSWER_COMPLETED_QUEUE,
    DOCUMENT_DELETED_QUEUE,
    DOCUMENT_UPLOADED_QUEUE,
    MAX_DELIVERY_ATTEMPTS,
    AnswerCompleted,
    DocumentDeleted,
    DocumentUploaded,
    parse_event,
)
from processing.handlers.delete import handle_document_deleted
from processing.handlers.evaluate import handle_answer_completed
from processing.handlers.ingest import handle_document_uploaded
from processing.retry import PermanentError

# Azure finds this object and registers every function decorated below.
app = func.FunctionApp()


async def run_handler(msg: func.ServiceBusMessage, model, handler) -> None:
    """Shared steps for every trigger: parse -> get clients -> handle."""
    attempt = msg.delivery_count or 1
    try:
        event = parse_event(model, msg.get_body())
    except PermanentError:
        # Bad message: log it (with its ID, for finding it in the logs) and let it complete.
        logging.exception("Dropping unreadable %s message %s", model.__name__, msg.message_id)
        return
    logging.info("%s: message %s, attempt %d/%d", model.__name__, msg.message_id, attempt, MAX_DELIVERY_ATTEMPTS)
    deps = await get_deps()
    await handler(event, deps, attempt=attempt, max_attempts=MAX_DELIVERY_ATTEMPTS)


@app.function_name("ingest_document")
@app.service_bus_queue_trigger(arg_name="msg", queue_name=DOCUMENT_UPLOADED_QUEUE,
                               connection="ServiceBusConnection")
async def ingest_document(msg: func.ServiceBusMessage) -> None:
    await run_handler(msg, DocumentUploaded, handle_document_uploaded)


@app.function_name("delete_document")
@app.service_bus_queue_trigger(arg_name="msg", queue_name=DOCUMENT_DELETED_QUEUE,
                               connection="ServiceBusConnection")
async def delete_document(msg: func.ServiceBusMessage) -> None:
    await run_handler(msg, DocumentDeleted, handle_document_deleted)


@app.function_name("evaluate_answer")
@app.service_bus_queue_trigger(arg_name="msg", queue_name=ANSWER_COMPLETED_QUEUE,
                               connection="ServiceBusConnection")
async def evaluate_answer(msg: func.ServiceBusMessage) -> None:
    await run_handler(msg, AnswerCompleted, handle_answer_completed)
