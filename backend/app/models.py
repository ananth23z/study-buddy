"""
models.py - Small data classes passed between parts of the API.

@dataclass writes the __init__ for us, so ChatMessage("user", "hi") just works.
"""

from dataclasses import dataclass, field


@dataclass
class ChatMessage:
    """One message sent to the AI model."""
    role: str      # "system" (instructions), "user" (the student) or "assistant" (the AI)
    content: str


@dataclass
class SearchHit:
    """One chunk returned by Azure AI Search."""
    chunk_id: str
    document_id: str
    filename: str
    text: str
    score: float   # Higher = better match


@dataclass
class SafetyResult:
    """Answer from a safety check."""
    allowed: bool
    reason: str | None = None
    categories: list[str] = field(default_factory=list)


@dataclass
class DocumentRecord:
    """One uploaded document, as stored in PostgreSQL."""
    id: str
    owner_id: str            # Entra ID object ID of the uploader
    filename: str
    blob_name: str           # Path of the file in Blob Storage
    status: str = "queued"   # queued -> processing -> ready / failed   (set by the Functions)
    chunk_count: int = 0
    error: str | None = None
