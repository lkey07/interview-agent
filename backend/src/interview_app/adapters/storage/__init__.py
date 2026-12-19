"""Session and long-term candidate memory storage adapters."""

from .memory_store import InMemoryCandidateMemoryStore, PostgresMemoryStore

__all__ = [
    "InMemoryCandidateMemoryStore",
    "PostgresMemoryStore",
    "PostgresSessionStore",
]


def __getattr__(name: str):
    if name == "PostgresSessionStore":
        from .postgres import PostgresSessionStore

        return PostgresSessionStore
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
