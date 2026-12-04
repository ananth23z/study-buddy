"""
dependencies.py - Builds the Azure clients ONCE per Function instance.

Creating clients and opening the database pool for every message would be
slow, so the first message builds them and later messages reuse them. A lock
stops two messages that arrive together from both building them.
Handlers receive `Deps` as a parameter, so tests can pass fakes instead.
"""

import asyncio
from dataclasses import dataclass
from typing import Any

from processing.config import Settings, get_settings


@dataclass
class Deps:
    settings: Settings
    blobs: Any        # clients.storage.BlobReader
    embedder: Any     # clients.embeddings.Embedder
    index: Any        # clients.search_index.SearchIndexWriter
    db: Any           # clients.database.Database
    judge: Any        # clients.evaluator.GroundednessJudge


_deps: Deps | None = None
_lock = asyncio.Lock()


async def get_deps() -> Deps:
    global _deps
    async with _lock:
        if _deps is None:
            # Imported here so tests (which use fakes) don't need these SDKs to be importable.
            from processing.clients.database import Database
            from processing.clients.embeddings import Embedder
            from processing.clients.evaluator import GroundednessJudge
            from processing.clients.search_index import SearchIndexWriter
            from processing.clients.storage import BlobReader

            settings = get_settings()
            db = Database(settings)
            await db.open()
            _deps = Deps(settings=settings, blobs=BlobReader(settings), embedder=Embedder(settings),
                         index=SearchIndexWriter(settings), db=db, judge=GroundednessJudge(settings))
    return _deps
