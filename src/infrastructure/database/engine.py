"""
src/infrastructure/database/engine.py

SQLAlchemy Async Engine Configuration
--------------------------------------
Provides a single shared async engine and session factory for the entire
application. SQLite is used via aiosqlite for non-blocking I/O.

Design decision: We use a single engine instance (singleton) created at
startup and shared across requests. This avoids connection overhead and
allows SQLAlchemy's connection pool to manage SQLite file locking.
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

# ---------------------------------------------------------------------------
# Database URL resolution
# ---------------------------------------------------------------------------

def _get_database_url() -> str:
    """
    Read DATABASE_URL from environment, defaulting to a local SQLite file.
    The 'data/' directory is created if it doesn't exist.
    """
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./data/guarded_agent.db")
    # Ensure the data directory exists (only needed for file-based SQLite)
    if url.startswith("sqlite"):
        # Extract the file path from the URL
        db_path = url.split("///")[-1]
        if db_path.startswith("./"):
            db_path = Path(db_path)
        else:
            db_path = Path("." + db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
    return url


# ---------------------------------------------------------------------------
# Engine & Session Factory
# ---------------------------------------------------------------------------

DATABASE_URL: str = _get_database_url()

# SQLite requires check_same_thread=False for multithreaded access.
# echo=False in production; set to True during development for SQL logging.
engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    echo=bool(os.getenv("SQL_ECHO", "false").lower() == "true"),
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
)

AsyncSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Prevents "DetachedInstanceError" in async contexts
    autocommit=False,
    autoflush=False,
)


async def get_async_session() -> AsyncSession:  # type: ignore[return]
    """
    FastAPI dependency: yields a database session per request.

    Usage:
        @router.get("/")
        async def handler(session: AsyncSession = Depends(get_async_session)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
