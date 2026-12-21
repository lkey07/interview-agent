"""How much AI one account, and all accounts together, may use in 24 hours.

Every use is written to its own table instead of being counted from the sessions: deleting an
account removes its sessions, and must not give the app its daily budget back.
"""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.contracts import Principal
from interview_core.errors import CoreError

# Uses allowed per allowed interview. Uploading and preparing can fail and be repeated; a long
# spoken interview is about 100 recordings and questions read aloud; up to 12 answers can be given again;
# practice gives two hints a question.
PER_INTERVIEW = {"interview": 1, "upload": 3, "prepare": 4, "speech": 150, "retry": 12, "hint": 30}
# Any constant works; it only has to differ from the one of interview_app.database.
_LOCK = 70422160


class UsageLimits:
    """Limits are in interviews per 24 hours; 0 means no limit. Admins are never limited."""

    def __init__(self, engine: Engine, *, per_account: int = 5, whole_app: int = 50):
        if per_account < 0 or whole_app < 0:
            raise ValueError("Usage limits must not be negative")
        self.engine, self.per_account, self.whole_app = engine, per_account, whole_app

    @classmethod
    def from_env(cls, engine: Engine) -> "UsageLimits":
        return cls(engine, per_account=int(os.getenv("INTERVIEWS_PER_ACCOUNT_PER_DAY") or 5),
                   whole_app=int(os.getenv("INTERVIEWS_PER_DAY") or 50))

    async def take(self, principal: Principal, kind: str) -> None:
        """Record one use, or raise when the account or the app has none left."""
        if principal.role != "admin":
            await asyncio.to_thread(self._take, principal.owner_id, kind)

    def _take(self, owner_id: str, kind: str) -> None:
        with self.engine.begin() as db:
            # One at a time, so that simultaneous requests cannot share the last place.
            db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": _LOCK})
            self._check(db, owner_id, kind)
            if kind == "upload":  # Documents are of no use when no interview can follow.
                self._check(db, owner_id, "interview")
            db.execute(text("INSERT INTO ai_usage (owner_id, kind) VALUES (:owner, :kind)"),
                       {"owner": owner_id, "kind": kind})

    def _check(self, db, owner_id: str, kind: str) -> None:
        for limit, owner, code in ((self.per_account, owner_id, "ACCOUNT_LIMIT_REACHED"),
                                   (self.whole_app, None, "APP_LIMIT_REACHED")):
            if not limit:
                continue
            # The use that must expire before there is room again, if there is none now.
            free_at = db.execute(text("""
                SELECT extract(epoch FROM created_at + interval '1 day') FROM ai_usage
                WHERE kind = :kind AND created_at > now() - interval '1 day'
                  AND (CAST(:owner AS text) IS NULL OR owner_id = :owner)
                ORDER BY created_at DESC OFFSET :last LIMIT 1
            """), {"kind": kind, "owner": owner, "last": limit * PER_INTERVIEW[kind] - 1}).scalar()
            if free_at is not None:
                # A spoken interview goes on in writing; the message for speech says so.
                raise CoreError("SPEECH_RATE_LIMITED" if kind == "speech" else code, status=429,
                                detail={"available_at": float(free_at)})
