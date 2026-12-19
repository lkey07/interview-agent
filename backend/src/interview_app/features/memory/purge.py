"""Scheduled retention cleanup job for expired long-term candidate memory records."""

from __future__ import annotations

import asyncio
import os

from sqlalchemy import create_engine

from interview_app.adapters.storage.memory_store import PostgresMemoryStore
from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)


async def run_purge(database_url: str | None = None) -> int:
    url = database_url or os.environ["DATABASE_URL"]
    engine = create_engine(url, pool_pre_ping=True)
    try:
        store = PostgresMemoryStore(engine)
        purged = await store.purge_expired()
        logger.info("Purged %d expired candidate memory records", purged)
        return purged
    finally:
        engine.dispose()


def main() -> None:
    count = asyncio.run(run_purge())
    print(f"Purged {count} expired candidate memory records.")


if __name__ == "__main__":
    main()
