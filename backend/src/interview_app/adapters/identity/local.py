"""Signed identity and privacy adapters (local testing and DB-backed user auth)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time
from uuid import uuid4

from interview_core.contracts import Principal
from interview_core.errors import CoreError

from interview_app.adapters.rag.redaction import redact_pii

PLACEHOLDER_SECRETS = {"replace-with-a-long-random-secret", "changeme", "secret"}
DEFAULT_RESUME_LINK_TTL_SECONDS = 24 * 60 * 60


def is_strong_secret(value: str | None) -> bool:
    trimmed = (value or "").strip()
    return len(trimmed) >= 16 and trimmed.lower() not in PLACEHOLDER_SECRETS


def redact(text: str) -> str:
    return redact_pii(text).text


class LocalIdentity:
    demo_only = True

    def __init__(self, *, require_strong_secret: bool = False):
        configured = (os.getenv("LOCAL_TOKEN_SECRET") or os.getenv("DEMO_TOKEN_SECRET") or "").strip()
        self.has_strong_secret = is_strong_secret(configured)
        if require_strong_secret and not self.has_strong_secret:
            raise RuntimeError(
                "LOCAL_TOKEN_SECRET must be set to a strong random value (>=16 chars)"
            )
        self.secret = configured.encode() if configured else secrets.token_bytes(32)

    def sign(self, payload: dict) -> str:
        raw = (
            base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode())
            .decode()
            .rstrip("=")
        )
        signature = hmac.new(self.secret, raw.encode(), hashlib.sha256).hexdigest()
        return raw + "." + signature

    def verify(self, token: str) -> dict:
        try:
            raw, signature = token.split(".", 1)
            expected = hmac.new(self.secret, raw.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError
            payload = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            if payload["exp"] < time.time():
                raise ValueError
            return payload
        except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
            raise CoreError("UNAUTHORIZED", status=401) from exc

    def issue_for(
        self,
        owner_id: str,
        *,
        email: str | None = None,
        token_version: int = 1,
        ttl_seconds: int = 7 * 24 * 60 * 60,
    ) -> dict:
        expiry = int(time.time()) + ttl_seconds
        identity_payload: dict = {
            "kind": "identity",
            "owner": owner_id,
            "tv": token_version,
            "exp": expiry,
        }
        if email:
            identity_payload["email"] = email
        return {
            "token": self.sign(identity_payload),
            "consent_ref": self.sign({"kind": "consent", "owner": owner_id, "exp": expiry}),
            "expires_at": expiry,
        }

    def issue(self) -> dict:
        return self.issue_for(str(uuid4()), ttl_seconds=24 * 60 * 60)

    def resolve_payload(self, bearer_token: str) -> dict:
        payload = self.verify(bearer_token)
        if payload.get("kind") != "identity":
            raise CoreError("UNAUTHORIZED", status=401)
        return payload

    async def resolve(self, bearer_token: str) -> Principal:
        payload = self.resolve_payload(bearer_token)
        return Principal(owner_id=payload["owner"])

    def issue_resume_token(
        self,
        session_id: str,
        owner_id: str,
        *,
        ttl_seconds: int = DEFAULT_RESUME_LINK_TTL_SECONDS,
        now: float | None = None,
    ) -> dict[str, str | int]:
        ts = int(time.time() if now is None else now)
        expiry = ts + ttl_seconds
        token = self.sign({
            "kind": "resume_link",
            "sid": session_id,
            "owner": owner_id,
            "exp": expiry,
        })
        return {
            "resume_token": token,
            "expires_at": expiry,
            "ttl_seconds": ttl_seconds,
        }

    def verify_resume_token(
        self,
        token: str,
        *,
        session_id: str,
        owner_id: str,
        now: float | None = None,
    ) -> dict:
        try:
            raw, signature = token.split(".", 1)
            expected = hmac.new(self.secret, raw.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise CoreError("RESUME_LINK_INVALID", status=403)
            payload = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            if not isinstance(payload, dict) or payload.get("kind") != "resume_link":
                raise CoreError("RESUME_LINK_INVALID", status=403)
            exp = payload["exp"]
        except CoreError:
            raise
        except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
            raise CoreError("RESUME_LINK_INVALID", status=403) from exc

        current_ts = time.time() if now is None else now
        if exp < current_ts:
            raise CoreError("RESUME_LINK_EXPIRED", status=410)
        if payload.get("sid") != session_id or payload.get("owner") != owner_id:
            raise CoreError("RESUME_LINK_FORBIDDEN", status=403)
        return payload


class UserIdentity:
    """DB-backed user identity verifying token signature, verification status, and token_version."""

    demo_only = False

    def __init__(self, local: LocalIdentity, store) -> None:
        self.local = local
        self.store = store
        self.secret = local.secret
        self.has_strong_secret = local.has_strong_secret

    def sign(self, payload: dict) -> str:
        return self.local.sign(payload)

    def verify(self, token: str) -> dict:
        return self.local.verify(token)

    def issue_for(
        self,
        owner_id: str,
        *,
        email: str | None = None,
        token_version: int = 1,
        ttl_seconds: int = 7 * 24 * 60 * 60,
    ) -> dict:
        return self.local.issue_for(
            owner_id, email=email, token_version=token_version, ttl_seconds=ttl_seconds
        )

    def issue(self) -> dict:
        return self.local.issue()

    def resolve_payload(self, bearer_token: str) -> dict:
        return self.local.resolve_payload(bearer_token)

    def issue_resume_token(
        self,
        session_id: str,
        owner_id: str,
        *,
        ttl_seconds: int = DEFAULT_RESUME_LINK_TTL_SECONDS,
        now: float | None = None,
    ) -> dict[str, str | int]:
        return self.local.issue_resume_token(
            session_id,
            owner_id,
            ttl_seconds=ttl_seconds,
            now=now,
        )

    def verify_resume_token(
        self,
        token: str,
        *,
        session_id: str,
        owner_id: str,
        now: float | None = None,
    ) -> dict:
        return self.local.verify_resume_token(
            token,
            session_id=session_id,
            owner_id=owner_id,
            now=now,
        )

    async def resolve(self, bearer_token: str) -> Principal:
        payload = self.local.resolve_payload(bearer_token)
        user = await self.store.get_user_by_id(payload["owner"])
        if user is None or not user.is_verified or payload.get("tv") != user.token_version:
            raise CoreError("UNAUTHORIZED", status=401)
        return Principal(owner_id=user.id, role="admin" if user.role == "admin" else "member")


class LocalPrivacy:
    demo_only = True

    def __init__(self, identity: LocalIdentity):
        self.identity = identity

    async def check_consent(self, principal: Principal, consent_ref: str) -> bool:
        try:
            payload = self.identity.verify(consent_ref)
            return payload.get("kind") == "consent" and payload.get("owner") == principal.owner_id
        except CoreError:
            return False

    async def redact_text(self, text: str) -> str:
        return redact(text)


class UserPrivacy:
    """DB-backed privacy adapter verifying per-user consent stored on auth_users."""

    demo_only = False

    def __init__(self, store) -> None:
        self.store = store

    async def check_consent(self, principal: Principal, consent_ref: str) -> bool:
        user = await self.store.get_user_by_id(principal.owner_id)
        return bool(user is not None and user.is_verified and user.consented_at is not None)

    async def check_speech_consent(self, principal: Principal) -> bool:
        """Voice answers need the speech option ticked on the latest consent screen."""
        user = await self.store.get_user_by_id(principal.owner_id)
        return bool(user is not None and user.is_verified and user.consented_at is not None
                    and user.speech_consent)

    async def redact_text(self, text: str) -> str:
        return redact(text)


class LocalClock:
    def now(self) -> float:
        return time.time()
