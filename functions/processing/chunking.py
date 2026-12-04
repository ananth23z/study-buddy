"""
chunking.py - Splits a document into overlapping chunks (LangChain text splitter).

The splitter cuts at paragraphs first, then lines, then words, so chunks end
at natural places. Overlap repeats the end of one chunk at the start of the
next, so a sentence cut at the edge still appears whole once.
"""

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter


@dataclass
class Chunk:
    id: str            # "<document_id>-<position>": the SAME on every retry (idempotent)
    document_id: str
    owner_id: str      # Search results are filtered by this, so users only see their own notes
    filename: str
    text: str
    position: int


def chunk_document(text: str, document_id: str, owner_id: str, filename: str,
                   chunk_size: int = 800, chunk_overlap: int = 100) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    return [
        Chunk(id=f"{document_id}-{i}", document_id=document_id, owner_id=owner_id,
              filename=filename, text=piece, position=i)
        for i, piece in enumerate(splitter.split_text(text))
    ]
