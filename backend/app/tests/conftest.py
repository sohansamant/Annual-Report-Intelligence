"""Shared test setup.

Every test runs against a throwaway SQLite file and a throwaway embedded Qdrant directory. Does not run against real Postgres
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import get_settings

@pytest.fixture(scope="session", autouse=True)
def _isolated_storage(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Point storage at a temp directory before anything opens a connection."""
    root = tmp_path_factory.mktemp("arr-test-data")

    os.environ["DATA_DIR"] = str(root)
    os.environ["REPORTS_DIR"] = str(root / "reports")
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{root / 'test.db'}"
    os.environ.pop("QDRANT_URL", None)
    os.environ["QDRANT_PATH"] = str(root / "qdrant")
    os.environ["QDRANT_COLLECTION"] = "test_chunks"

    (root / "reports").mkdir(parents=True, exist_ok=True)
    get_settings.cache_clear()

    yield root

    get_settings.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def _schema(_isolated_storage: Path) -> Iterator[None]:
    """Create tables once for the session."""
    from app.db import init_db, reset_cache

    reset_cache()
    asyncio.run(init_db())
    yield
    reset_cache()


@pytest.fixture(autouse=True)
def _clean_tables(_schema: None) -> Iterator[None]:
    """Truncate between tests so ordering never matters."""
    from sqlalchemy import delete

    from app.db import ChatMessage, ChatSession, Chunk, Document, session_scope

    async def _wipe() -> None:
        async with session_scope() as db:
            await db.execute(delete(ChatMessage))
            await db.execute(delete(ChatSession))
            await db.execute(delete(Chunk))
            await db.execute(delete(Document))

    asyncio.run(_wipe())
    yield
