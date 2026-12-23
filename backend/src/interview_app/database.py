"""Bring the PostgreSQL schema to the version this code expects (see interview_app/migrations)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Engine

# Any constant works; it only has to be the same for every server process.
_LOCK = 70422159


def upgrade(engine: Engine, revision: str = "head") -> None:
    """Run the missing migrations. Servers that start together take turns, and one of them does the work."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": _LOCK})
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
