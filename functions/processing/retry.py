"""
retry.py - Should a failed message be delivered again?

TEMPORARY failure (service busy, timeout, network)
    -> the handler RE-RAISES, the Function fails, Service Bus redelivers later.
PERMANENT failure (bad message, empty file, unsupported version)
    -> the handler records it and RETURNS, so the message is removed.
On the LAST allowed attempt, even temporary failures are treated as final.
"""

# HTTP status codes that usually mean "try again later".
TRANSIENT_STATUS_CODES = {408, 429, 500, 502, 503, 504}

# Error class names (httpx, openai, Azure SDK) that mean a network/timeout problem.
TRANSIENT_ERROR_NAMES = {
    "ConnectError", "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout",
    "APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError",
    "ServiceRequestError", "ServiceResponseError", "OperationalError",   # last one: psycopg connection issues
}


class PermanentError(Exception):
    """Raise inside a handler for problems that retrying can't fix."""


class FileNotFound(PermanentError):
    """The uploaded file isn't in Blob Storage (retrying won't make it appear)."""


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, PermanentError):
        return False
    if type(exc).__name__ in TRANSIENT_ERROR_NAMES:
        return True
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return status in TRANSIENT_STATUS_CODES


def should_retry(exc: BaseException, attempt: int, max_attempts: int) -> bool:
    return is_transient(exc) and attempt < max_attempts
