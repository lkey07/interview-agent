"""Scopes and client identities of the ``interview-kb`` MCP server.

Every client authenticates with a bearer token. The token maps to one client identity and the
scopes it was granted; nothing in a request can widen them. The tool and resource scope table
below is the single source of truth.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

QUESTIONS_READ = "questions:read"
RUBRIC_READ = "rubric:read"
QUESTIONS_WRITE = "questions:write"
DOCS_READ = "docs:read"
ALL_SCOPES = (QUESTIONS_READ, RUBRIC_READ, QUESTIONS_WRITE, DOCS_READ)

# Scopes a caller needs for each tool; a call needs every scope listed.
TOOL_SCOPES: dict[str, tuple[str, ...]] = {
    "search_questions": (QUESTIONS_READ,),
    "get_question": (QUESTIONS_READ,),
    "get_rubric": (RUBRIC_READ,),
    "submit_question": (QUESTIONS_WRITE,),
    "list_docs": (DOCS_READ,),
    "search_docs": (DOCS_READ,),
}
# Resources (competency frameworks, list of roles) are question-side material.
RESOURCE_SCOPES: tuple[str, ...] = (QUESTIONS_READ,)

# Built-in clients: who gets which scopes. Interviewer and grader are separate identities so the
# interviewer can never reach rubric:read material. The fact checker and the coach read what candidates
# wrote, so their identity reaches the documentation and nothing of the bank.
BUILTIN_CLIENTS: dict[str, tuple[str, tuple[str, ...]]] = {
    # env var holding the token -> (client_id, scopes)
    "INTERVIEW_KB_INTERVIEWER_TOKEN": ("interviewer-agent", (QUESTIONS_READ,)),
    "INTERVIEW_KB_GRADER_TOKEN": ("grader-agent", (QUESTIONS_READ, RUBRIC_READ)),
    "INTERVIEW_KB_DOCS_TOKEN": ("docs-agent", (DOCS_READ,)),
    "INTERVIEW_KB_EXTERNAL_TOKEN": ("external-client", (QUESTIONS_READ, DOCS_READ)),
    "INTERVIEW_KB_CONTRIBUTOR_TOKEN": ("question-contributor", (QUESTIONS_READ, QUESTIONS_WRITE)),
}
# The app's own agents; without a token in the environment they get one for this process.
AGENT_TOKENS = ("INTERVIEW_KB_INTERVIEWER_TOKEN", "INTERVIEW_KB_GRADER_TOKEN", "INTERVIEW_KB_DOCS_TOKEN")
CLIENTS_FILE_ENV = "INTERVIEW_KB_CLIENTS_FILE"


@dataclass(frozen=True)
class ClientIdentity:
    client_id: str
    scopes: frozenset[str] = field(default_factory=frozenset)

    def missing(self, needed: tuple[str, ...]) -> list[str]:
        return [scope for scope in needed if scope not in self.scopes]


def token_fingerprint(token: str) -> str:
    """Short, non-reversible id of a token for audit rows (never log the token itself)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


class TokenRegistry:
    """Bearer token -> client identity. Tokens are kept only as SHA-256 digests."""

    def __init__(self) -> None:
        self._by_digest: dict[str, ClientIdentity] = {}

    def __len__(self) -> int:
        return len(self._by_digest)

    def add(self, token: str, client_id: str, scopes) -> ClientIdentity:
        token = (token or "").strip()
        if len(token) < 16:
            raise ValueError(f"Token for {client_id!r} must be at least 16 characters")
        unknown = sorted(set(scopes) - set(ALL_SCOPES))
        if unknown:
            raise ValueError(f"Unknown scopes for {client_id!r}: {unknown}")
        identity = ClientIdentity(client_id, frozenset(scopes))
        self._by_digest[self._digest(token)] = identity
        return identity

    def resolve(self, token: str | None) -> ClientIdentity | None:
        if not token:
            return None
        digest = self._digest(token.strip())
        for known, identity in self._by_digest.items():
            if hmac.compare_digest(known, digest):
                return identity
        return None

    def clients(self) -> list[ClientIdentity]:
        return sorted(self._by_digest.values(), key=lambda c: c.client_id)

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def from_env(cls, *, ephemeral_builtins: bool = False) -> tuple[TokenRegistry, dict[str, str]]:
        """Build the registry from the environment.

        Returns the registry and the tokens of the built-in clients that are present (env var ->
        token), so an in-process backend can hand each agent its own token. With
        ``ephemeral_builtins`` an unset token of ``AGENT_TOKENS`` is replaced by a random one that
        lives only in this process (in-process mode needs no shared secret).
        """
        registry = cls()
        tokens: dict[str, str] = {}
        for env, (client_id, scopes) in BUILTIN_CLIENTS.items():
            token = os.getenv(env, "").strip()
            if not token and ephemeral_builtins and env in AGENT_TOKENS:
                token = secrets.token_urlsafe(32)
            if token:
                registry.add(token, client_id, scopes)
                tokens[env] = token
        path = os.getenv(CLIENTS_FILE_ENV, "").strip()
        if path:
            registry.load_file(path)
        return registry, tokens

    def load_file(self, path: str | Path) -> None:
        """Extra clients: ``[{"client_id": ..., "token_sha256": ..., "scopes": [...]}]``."""
        rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        for row in rows:
            digest = str(row["token_sha256"]).strip().lower()
            scopes = list(row.get("scopes") or [])
            unknown = sorted(set(scopes) - set(ALL_SCOPES))
            if len(digest) != 64 or unknown:
                raise ValueError(f"Invalid client entry {row.get('client_id')!r} in {path}")
            self._by_digest[digest] = ClientIdentity(str(row["client_id"]), frozenset(scopes))
