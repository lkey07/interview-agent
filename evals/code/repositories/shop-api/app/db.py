from contextlib import contextmanager

from sqlalchemy import create_engine, text

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_size=5, max_overflow=0)


@contextmanager
def locked_wallets(*user_ids):
    """One transaction that holds the rows of these wallets until it ends."""
    with engine.begin() as db:
        rows = db.execute(
            text("SELECT user_id, balance FROM wallets WHERE user_id = ANY(:ids) ORDER BY user_id FOR UPDATE"),
            {"ids": list(user_ids)},
        )
        yield db, {row.user_id: row.balance for row in rows}
