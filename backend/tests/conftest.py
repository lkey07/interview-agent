"""Shared PostgreSQL fixtures for backend tests."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_app.database import upgrade

# Some tests build a real LLM client without calling it; the client only needs a non-empty key.
os.environ.setdefault("LLM_API_KEY", "test-placeholder")


@pytest.fixture
def memory_store():
    """Use an isolated PostgreSQL schema for tests that need session storage."""
    database_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL or DATABASE_URL is required for session-store tests")

    admin_engine = create_engine(database_url, pool_pre_ping=True)
    schema = f"test_{uuid4().hex}"
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    test_engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"options": f"-csearch_path={schema},public"},
    )
    upgrade(test_engine)
    try:
        yield PostgresSessionStore(test_engine)
    finally:
        test_engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()
