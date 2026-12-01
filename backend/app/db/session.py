"""Async database engine and session management."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.db.models import Base

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    settings = get_settings()
    url = settings.database_url

    kwargs: dict = {"echo": False, "future": True}
    if url.startswith("postgresql"):
        kwargs |= {"pool_size": 5, "max_overflow": 5, "pool_pre_ping": True}
    else:
        # SQLite needs the parent directory to exist before it will open.
        settings.data_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Database: %s", _redact(url))
    return create_async_engine(url, **kwargs)


@lru_cache(maxsize=1)
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Transactional scope. Commits on success, rolls back on error."""
    factory = get_sessionmaker()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        missing = await conn.run_sync(_missing_columns)

    if missing:
        raise RuntimeError(
            "The database is missing columns the models declare: "
            + "; ".join(f"{table}.{column}" for table, column in missing)
            + ". `create_all` cannot add columns to an existing table — MIGRATION does not exist yet."
        )
    logger.info("Database schema ready")


def _missing_columns(connection) -> list[tuple[str, str]]:
    """Columns present in the models but not in the live database."""
    from sqlalchemy import inspect

    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())

    missing: list[tuple[str, str]] = []
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        live = {c["name"] for c in inspector.get_columns(table.name)}
        missing.extend((table.name, c.name) for c in table.columns if c.name not in live)
    return missing


async def dispose_db() -> None:
    if get_engine.cache_info().currsize:
        await get_engine().dispose()


def reset_cache() -> None:
    """Test hook — drop cached engine/sessionmaker."""
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


def _redact(url: str) -> str:
    """Hide the password when logging a connection string."""
    if "@" not in url or "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    creds, host = rest.rsplit("@", 1)
    user = creds.split(":", 1)[0]
    return f"{scheme}://{user}:***@{host}"
