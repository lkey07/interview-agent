"""Alembic environment. Migrations are plain SQL: the app has no ORM models to compare with."""

import os

from alembic import context
from sqlalchemy import create_engine


def run(connection) -> None:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:  # interview_app.database.upgrade
    run(connection)
else:  # The alembic command line
    with create_engine(os.environ["DATABASE_URL"]).connect() as connection:
        run(connection)
