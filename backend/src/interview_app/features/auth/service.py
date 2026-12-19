"""Authentication store, password hashing, OTP verification, and rate-limiting service."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.errors import CoreError
from interview_core.ports import Clock

from .mail import MailPort

EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
OTP_RE = re.compile(r"^\d{6}$")

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_hex, digest_hex = encoded.split("$", 5)
        if scheme != "scrypt":
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(bytes.fromhex(digest_hex)),
        )
        return hmac.compare_digest(derived, bytes.fromhex(digest_hex))
    except (ValueError, TypeError):
        return False


def normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not email or len(email) > 254 or not EMAIL_RE.match(email):
        raise CoreError("INVALID_EMAIL", status=400)
    return email


def validate_password(raw: str) -> str:
    if not isinstance(raw, str) or len(raw) < 8 or len(raw) > 128:
        raise CoreError("WEAK_PASSWORD", status=400)
    return raw


def validate_otp_format(raw: str) -> str:
    code = (raw or "").strip()
    if not OTP_RE.match(code):
        raise CoreError("INVALID_OTP_FORMAT", status=400)
    return code


@dataclass
class AuthUser:
    id: str
    email: str
    password_hash: str
    is_verified: bool
    failed_login_attempts: int
    locked_until: float | None
    created_at: float
    updated_at: float
    token_version: int = 1
    consented_at: float | None = None
    speech_consent: bool = False
    role: Literal["member", "admin"] = "member"


@dataclass
class OtpRecord:
    email: str
    purpose: str
    code_hash: str
    expires_at: float
    attempts: int
    sent_at: float
    send_window_start: float
    send_count: int


class AuthStore(Protocol):
    async def get_user_by_email(self, email: str) -> AuthUser | None: ...
    async def get_user_by_id(self, user_id: str) -> AuthUser | None: ...
    async def upsert_unverified_user(self, email: str, password_hash: str, now: float) -> AuthUser: ...
    def seed_admin(self, raw_email: str, raw_password: str, now: float | None = None) -> AuthUser: ...
    async def mark_user_verified(self, user_id: str, now: float) -> None: ...
    async def update_password(self, user_id: str, password_hash: str, now: float) -> None: ...
    async def record_consent(self, user_id: str, speech_consent: bool, now: float) -> None: ...
    async def delete_user(self, user_id: str, email: str) -> None: ...
    async def record_login_failure(
        self, user_id: str, failed_attempts: int, locked_until: float | None, now: float
    ) -> None: ...
    async def reset_login_failures(self, user_id: str, now: float) -> None: ...
    async def get_otp(self, email: str, purpose: str) -> OtpRecord | None: ...
    async def save_otp(self, record: OtpRecord) -> None: ...
    async def update_otp_attempts(
        self, email: str, purpose: str, attempts: int, expires_at: float
    ) -> None: ...
    async def delete_otp(self, email: str, purpose: str) -> None: ...


class InMemoryAuthStore:
    """In-memory AuthStore for unit tests and local development without PostgreSQL."""

    def __init__(self) -> None:
        self._users_by_id: dict[str, AuthUser] = {}
        self._user_id_by_email: dict[str, str] = {}
        self._otps: dict[tuple[str, str], OtpRecord] = {}

    async def get_user_by_email(self, email: str) -> AuthUser | None:
        user_id = self._user_id_by_email.get(email)
        return self._users_by_id.get(user_id) if user_id else None

    async def get_user_by_id(self, user_id: str) -> AuthUser | None:
        return self._users_by_id.get(user_id)

    async def upsert_unverified_user(self, email: str, password_hash: str, now: float) -> AuthUser:
        existing = await self.get_user_by_email(email)
        if existing is not None:
            existing.password_hash = password_hash
            existing.updated_at = now
            return existing
        user = AuthUser(
            id=str(uuid4()),
            email=email,
            password_hash=password_hash,
            is_verified=False,
            failed_login_attempts=0,
            locked_until=None,
            created_at=now,
            updated_at=now,
        )
        self._users_by_id[user.id] = user
        self._user_id_by_email[email] = user.id
        return user

    def seed_admin(self, raw_email: str, raw_password: str, now: float | None = None) -> AuthUser:
        email = normalize_email(raw_email)
        password = validate_password(raw_password)
        ts = time.time() if now is None else now
        existing_id = self._user_id_by_email.get(email)
        if existing_id is not None:
            existing = self._users_by_id[existing_id]
            existing.role = "admin"
            existing.is_verified = True
            existing.updated_at = ts
            return existing
        user = AuthUser(
            id=str(uuid4()),
            email=email,
            password_hash=hash_password(password),
            is_verified=True,
            failed_login_attempts=0,
            locked_until=None,
            created_at=ts,
            updated_at=ts,
            role="admin",
        )
        self._users_by_id[user.id] = user
        self._user_id_by_email[email] = user.id
        return user

    async def mark_user_verified(self, user_id: str, now: float) -> None:
        user = self._users_by_id.get(user_id)
        if user is not None:
            user.is_verified = True
            user.updated_at = now

    async def update_password(self, user_id: str, password_hash: str, now: float) -> None:
        user = self._users_by_id.get(user_id)
        if user is not None:
            user.password_hash = password_hash
            user.failed_login_attempts = 0
            user.locked_until = None
            user.token_version += 1
            user.updated_at = now

    async def record_consent(self, user_id: str, speech_consent: bool, now: float) -> None:
        user = self._users_by_id.get(user_id)
        if user is not None:
            user.consented_at = now
            user.speech_consent = speech_consent
            user.updated_at = now

    async def delete_user(self, user_id: str, email: str) -> None:
        self._users_by_id.pop(user_id, None)
        self._user_id_by_email.pop(email, None)
        for purpose in ("verify_email", "reset_password"):
            self._otps.pop((email, purpose), None)

    async def record_login_failure(
        self, user_id: str, failed_attempts: int, locked_until: float | None, now: float
    ) -> None:
        user = self._users_by_id.get(user_id)
        if user is not None:
            user.failed_login_attempts = failed_attempts
            user.locked_until = locked_until
            user.updated_at = now

    async def reset_login_failures(self, user_id: str, now: float) -> None:
        user = self._users_by_id.get(user_id)
        if user is not None and (user.failed_login_attempts or user.locked_until is not None):
            user.failed_login_attempts = 0
            user.locked_until = None
            user.updated_at = now

    async def get_otp(self, email: str, purpose: str) -> OtpRecord | None:
        return self._otps.get((email, purpose))

    async def save_otp(self, record: OtpRecord) -> None:
        self._otps[(record.email, record.purpose)] = record

    async def update_otp_attempts(
        self, email: str, purpose: str, attempts: int, expires_at: float
    ) -> None:
        record = self._otps.get((email, purpose))
        if record is not None:
            record.attempts = attempts
            record.expires_at = expires_at

    async def delete_otp(self, email: str, purpose: str) -> None:
        self._otps.pop((email, purpose), None)


class PostgresAuthStore:
    """PostgreSQL implementation of AuthStore using the shared SQLAlchemy engine."""

    USER_COLUMNS = (
        "id, email, password_hash, is_verified, failed_login_attempts, "
        "locked_until, created_at, updated_at, token_version, consented_at, speech_consent, role"
    )

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL is required for auth storage")
        self.engine = engine
        with self.engine.begin() as db:
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS auth_users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
                    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until DOUBLE PRECISION,
                    created_at DOUBLE PRECISION NOT NULL,
                    updated_at DOUBLE PRECISION NOT NULL,
                    token_version INTEGER NOT NULL DEFAULT 1,
                    consented_at DOUBLE PRECISION,
                    speech_consent BOOLEAN NOT NULL DEFAULT FALSE,
                    role TEXT NOT NULL DEFAULT 'member'
                )
            """))
            db.execute(text("""
                ALTER TABLE auth_users
                ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1
            """))
            db.execute(text("""
                ALTER TABLE auth_users
                ADD COLUMN IF NOT EXISTS consented_at DOUBLE PRECISION
            """))
            db.execute(text("""
                ALTER TABLE auth_users
                ADD COLUMN IF NOT EXISTS speech_consent BOOLEAN NOT NULL DEFAULT FALSE
            """))
            db.execute(text("""
                ALTER TABLE auth_users
                ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member'
            """))
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS auth_otps (
                    email TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    expires_at DOUBLE PRECISION NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    sent_at DOUBLE PRECISION NOT NULL,
                    send_window_start DOUBLE PRECISION NOT NULL,
                    send_count INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (email, purpose)
                )
            """))

    @staticmethod
    def _row_to_user(row) -> AuthUser:
        return AuthUser(
            id=row.id,
            email=row.email,
            password_hash=row.password_hash,
            is_verified=bool(row.is_verified),
            failed_login_attempts=int(row.failed_login_attempts),
            locked_until=row.locked_until,
            created_at=float(row.created_at),
            updated_at=float(row.updated_at),
            token_version=int(row.token_version),
            consented_at=row.consented_at,
            speech_consent=bool(row.speech_consent),
            role="admin" if row.role == "admin" else "member",
        )

    @staticmethod
    def _row_to_otp(row) -> OtpRecord:
        return OtpRecord(
            email=row.email,
            purpose=row.purpose,
            code_hash=row.code_hash,
            expires_at=float(row.expires_at),
            attempts=int(row.attempts),
            sent_at=float(row.sent_at),
            send_window_start=float(row.send_window_start),
            send_count=int(row.send_count),
        )

    async def get_user_by_email(self, email: str) -> AuthUser | None:
        with self.engine.connect() as db:
            row = db.execute(
                text(f"SELECT {self.USER_COLUMNS} FROM auth_users WHERE email = :email"),
                {"email": email},
            ).first()
            return self._row_to_user(row) if row is not None else None

    async def get_user_by_id(self, user_id: str) -> AuthUser | None:
        with self.engine.connect() as db:
            row = db.execute(
                text(f"SELECT {self.USER_COLUMNS} FROM auth_users WHERE id = :id"),
                {"id": user_id},
            ).first()
            return self._row_to_user(row) if row is not None else None

    async def upsert_unverified_user(self, email: str, password_hash: str, now: float) -> AuthUser:
        user_id = str(uuid4())
        with self.engine.begin() as db:
            row = db.execute(
                text(f"""
                    INSERT INTO auth_users
                        (id, email, password_hash, is_verified, failed_login_attempts,
                         locked_until, created_at, updated_at, token_version, consented_at, speech_consent)
                    VALUES (:id, :email, :password_hash, FALSE, 0, NULL, :now, :now, 1, NULL, FALSE)
                    ON CONFLICT (email) DO UPDATE
                    SET password_hash = EXCLUDED.password_hash,
                        updated_at = EXCLUDED.updated_at
                    WHERE auth_users.is_verified = FALSE
                    RETURNING {self.USER_COLUMNS}
                """),
                {"id": user_id, "email": email, "password_hash": password_hash, "now": now},
            ).first()
            if row is None:
                raise CoreError("EMAIL_ALREADY_REGISTERED", status=409)
            return self._row_to_user(row)

    def seed_admin(self, raw_email: str, raw_password: str, now: float | None = None) -> AuthUser:
        email = normalize_email(raw_email)
        password = validate_password(raw_password)
        ts = time.time() if now is None else now
        with self.engine.begin() as db:
            row = db.execute(
                text(f"""
                    INSERT INTO auth_users
                        (id, email, password_hash, is_verified, failed_login_attempts,
                         locked_until, created_at, updated_at, token_version, consented_at,
                         speech_consent, role)
                    VALUES (:id, :email, :password_hash, TRUE, 0, NULL, :now, :now, 1, NULL, FALSE, 'admin')
                    ON CONFLICT (email) DO UPDATE
                    SET role = 'admin',
                        is_verified = TRUE,
                        updated_at = EXCLUDED.updated_at
                    RETURNING {self.USER_COLUMNS}
                """),
                {
                    "id": str(uuid4()),
                    "email": email,
                    "password_hash": hash_password(password),
                    "now": ts,
                },
            ).one()
            return self._row_to_user(row)

    async def mark_user_verified(self, user_id: str, now: float) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("UPDATE auth_users SET is_verified = TRUE, updated_at = :now WHERE id = :id"),
                {"id": user_id, "now": now},
            )

    async def update_password(self, user_id: str, password_hash: str, now: float) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    UPDATE auth_users
                    SET password_hash = :password_hash,
                        failed_login_attempts = 0,
                        locked_until = NULL,
                        token_version = token_version + 1,
                        updated_at = :now
                    WHERE id = :id
                """),
                {"id": user_id, "password_hash": password_hash, "now": now},
            )

    async def record_consent(self, user_id: str, speech_consent: bool, now: float) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    UPDATE auth_users
                    SET consented_at = :now,
                        speech_consent = :speech_consent,
                        updated_at = :now
                    WHERE id = :id
                """),
                {"id": user_id, "speech_consent": speech_consent, "now": now},
            )

    async def delete_user(self, user_id: str, email: str) -> None:
        with self.engine.begin() as db:
            db.execute(text("DELETE FROM auth_otps WHERE email = :email"), {"email": email})
            db.execute(text("DELETE FROM auth_users WHERE id = :id"), {"id": user_id})

    async def record_login_failure(
        self, user_id: str, failed_attempts: int, locked_until: float | None, now: float
    ) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    UPDATE auth_users
                    SET failed_login_attempts = :attempts,
                        locked_until = :locked_until,
                        updated_at = :now
                    WHERE id = :id
                """),
                {
                    "id": user_id,
                    "attempts": failed_attempts,
                    "locked_until": locked_until,
                    "now": now,
                },
            )

    async def reset_login_failures(self, user_id: str, now: float) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    UPDATE auth_users
                    SET failed_login_attempts = 0,
                        locked_until = NULL,
                        updated_at = :now
                    WHERE id = :id AND (failed_login_attempts <> 0 OR locked_until IS NOT NULL)
                """),
                {"id": user_id, "now": now},
            )

    async def get_otp(self, email: str, purpose: str) -> OtpRecord | None:
        with self.engine.connect() as db:
            row = db.execute(
                text("""
                    SELECT email, purpose, code_hash, expires_at, attempts,
                           sent_at, send_window_start, send_count
                    FROM auth_otps
                    WHERE email = :email AND purpose = :purpose
                """),
                {"email": email, "purpose": purpose},
            ).first()
            return self._row_to_otp(row) if row is not None else None

    async def save_otp(self, record: OtpRecord) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    INSERT INTO auth_otps
                        (email, purpose, code_hash, expires_at, attempts,
                         sent_at, send_window_start, send_count)
                    VALUES
                        (:email, :purpose, :code_hash, :expires_at, :attempts,
                         :sent_at, :send_window_start, :send_count)
                    ON CONFLICT (email, purpose) DO UPDATE SET
                        code_hash = EXCLUDED.code_hash,
                        expires_at = EXCLUDED.expires_at,
                        attempts = EXCLUDED.attempts,
                        sent_at = EXCLUDED.sent_at,
                        send_window_start = EXCLUDED.send_window_start,
                        send_count = EXCLUDED.send_count
                """),
                {
                    "email": record.email,
                    "purpose": record.purpose,
                    "code_hash": record.code_hash,
                    "expires_at": record.expires_at,
                    "attempts": record.attempts,
                    "sent_at": record.sent_at,
                    "send_window_start": record.send_window_start,
                    "send_count": record.send_count,
                },
            )

    async def update_otp_attempts(
        self, email: str, purpose: str, attempts: int, expires_at: float
    ) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    UPDATE auth_otps
                    SET attempts = :attempts, expires_at = :expires_at
                    WHERE email = :email AND purpose = :purpose
                """),
                {"email": email, "purpose": purpose, "attempts": attempts, "expires_at": expires_at},
            )

    async def delete_otp(self, email: str, purpose: str) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("DELETE FROM auth_otps WHERE email = :email AND purpose = :purpose"),
                {"email": email, "purpose": purpose},
            )


def seed_admin_from_env(store: AuthStore, *, now: float | None = None) -> AuthUser | None:
    raw_email = (os.getenv("ADMIN_EMAIL") or "").strip()
    raw_password = os.getenv("ADMIN_PASSWORD") or ""
    if not raw_email or not raw_password.strip():
        return None
    return store.seed_admin(raw_email, raw_password, now=now)


class AuthService:
    OTP_TTL = 600
    OTP_MAX_ATTEMPTS = 5
    OTP_COOLDOWN = 60
    OTP_HOURLY_LIMIT = 5
    OTP_WINDOW = 3600
    LOGIN_MAX_ATTEMPTS = 5
    LOGIN_LOCK_SECONDS = 900
    TOKEN_TTL = 7 * 24 * 60 * 60

    def __init__(self, store: AuthStore, identity, mail: MailPort, clock: Clock) -> None:
        self.store = store
        self.identity = identity
        self.mail = mail
        self.clock = clock

    def _hash_otp(self, email: str, purpose: str, otp: str) -> str:
        secret = getattr(self.identity, "secret", None) or b"interview-agent-otp-secret"
        msg = f"{email}:{purpose}:{otp}".encode()
        return hmac.new(secret, msg, hashlib.sha256).hexdigest()

    async def _check_otp_send_limit(
        self, email: str, purpose: str, now: float
    ) -> tuple[float, int]:
        existing = await self.store.get_otp(email, purpose)
        if existing is None:
            return now, 1
        if now - existing.sent_at < self.OTP_COOLDOWN:
            raise CoreError("OTP_COOLDOWN", status=429, retryable=True)
        if now - existing.send_window_start < self.OTP_WINDOW:
            if existing.send_count >= self.OTP_HOURLY_LIMIT:
                raise CoreError("OTP_RATE_LIMITED", status=429, retryable=True)
            return existing.send_window_start, existing.send_count + 1
        return now, 1

    async def _issue_and_send_otp(self, email: str, purpose: str, now: float) -> None:
        window_start, send_count = await self._check_otp_send_limit(email, purpose, now)
        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        await self.mail.send_otp_email(email, otp_code, purpose, self.OTP_TTL // 60)
        await self.store.save_otp(
            OtpRecord(
                email=email,
                purpose=purpose,
                code_hash=self._hash_otp(email, purpose, otp_code),
                expires_at=now + self.OTP_TTL,
                attempts=0,
                sent_at=now,
                send_window_start=window_start,
                send_count=send_count,
            )
        )

    async def _verify_and_consume_otp(
        self, email: str, purpose: str, otp: str, now: float
    ) -> None:
        record = await self.store.get_otp(email, purpose)
        if record is not None and record.attempts >= self.OTP_MAX_ATTEMPTS:
            raise CoreError("OTP_MAX_ATTEMPTS", status=429)
        if record is None or now > record.expires_at:
            raise CoreError("OTP_EXPIRED", status=400)
        expected_hash = self._hash_otp(email, purpose, otp)
        if not hmac.compare_digest(record.code_hash, expected_hash):
            new_attempts = record.attempts + 1
            if new_attempts >= self.OTP_MAX_ATTEMPTS:
                await self.store.update_otp_attempts(email, purpose, new_attempts, expires_at=0.0)
                raise CoreError("OTP_MAX_ATTEMPTS", status=429)
            await self.store.update_otp_attempts(
                email, purpose, new_attempts, expires_at=record.expires_at
            )
            raise CoreError("INVALID_OTP", status=400)
        await self.store.delete_otp(email, purpose)

    def _build_auth_response(self, user: AuthUser) -> dict:
        issued = self.identity.issue_for(
            user.id,
            email=user.email,
            token_version=user.token_version,
            ttl_seconds=self.TOKEN_TTL,
        )
        return {
            "token": issued["token"],
            "expires_at": issued["expires_at"],
            "user": {"id": user.id, "email": user.email},
        }

    async def register(self, raw_email: str, raw_password: str) -> dict:
        email = normalize_email(raw_email)
        password = validate_password(raw_password)
        now = self.clock.now()
        existing = await self.store.get_user_by_email(email)
        if existing is not None and existing.is_verified:
            raise CoreError("EMAIL_ALREADY_REGISTERED", status=409)
        await self._check_otp_send_limit(email, "verify_email", now)
        await self.store.upsert_unverified_user(email, hash_password(password), now)
        await self._issue_and_send_otp(email, "verify_email", now)
        return {
            "email": email,
            "requires_verification": True,
            "expires_in_seconds": self.OTP_TTL,
            "message": "Đã gửi mã xác thực 6 số đến email của bạn.",
        }

    async def verify_email(self, raw_email: str, raw_otp: str) -> dict:
        email = normalize_email(raw_email)
        otp = validate_otp_format(raw_otp)
        now = self.clock.now()
        user = await self.store.get_user_by_email(email)
        if user is None:
            raise CoreError("INVALID_OTP", status=400)
        if user.is_verified:
            raise CoreError("ACCOUNT_ALREADY_VERIFIED", status=400)
        await self._verify_and_consume_otp(email, "verify_email", otp, now)
        await self.store.mark_user_verified(user.id, now)
        return self._build_auth_response(user)

    async def resend_otp(self, raw_email: str, purpose: str) -> dict:
        email = normalize_email(raw_email)
        if purpose not in {"verify_email", "reset_password"}:
            raise CoreError("INVALID_OTP_PURPOSE", status=400)
        now = self.clock.now()
        user = await self.store.get_user_by_email(email)
        if purpose == "verify_email":
            if user is None:
                raise CoreError("INVALID_EMAIL", status=400)
            if user.is_verified:
                raise CoreError("ACCOUNT_ALREADY_VERIFIED", status=400)
        elif user is None or not user.is_verified:
            return {
                "message": "Nếu email tồn tại trong hệ thống, mã OTP đặt lại mật khẩu đã được gửi.",
                "expires_in_seconds": self.OTP_TTL,
            }
        await self._issue_and_send_otp(email, purpose, now)
        return {
            "message": "Đã gửi lại mã OTP đến email của bạn.",
            "expires_in_seconds": self.OTP_TTL,
        }

    async def login(self, raw_email: str, raw_password: str) -> dict:
        email = normalize_email(raw_email)
        if not isinstance(raw_password, str) or not raw_password:
            raise CoreError("INVALID_CREDENTIALS", status=401)
        now = self.clock.now()
        user = await self.store.get_user_by_email(email)
        if user is None:
            raise CoreError("INVALID_CREDENTIALS", status=401)
        if user.locked_until is not None and now < user.locked_until:
            raise CoreError("ACCOUNT_LOCKED", status=429, retryable=True)
        if not verify_password(raw_password, user.password_hash):
            attempts = user.failed_login_attempts + 1
            if attempts >= self.LOGIN_MAX_ATTEMPTS:
                await self.store.record_login_failure(
                    user.id,
                    failed_attempts=0,
                    locked_until=now + self.LOGIN_LOCK_SECONDS,
                    now=now,
                )
                raise CoreError("ACCOUNT_LOCKED", status=429, retryable=True)
            await self.store.record_login_failure(
                user.id, failed_attempts=attempts, locked_until=None, now=now
            )
            raise CoreError("INVALID_CREDENTIALS", status=401)
        await self.store.reset_login_failures(user.id, now)
        if not user.is_verified:
            raise CoreError("EMAIL_NOT_VERIFIED", status=403)
        return self._build_auth_response(user)

    async def forgot_password(self, raw_email: str) -> dict:
        email = normalize_email(raw_email)
        now = self.clock.now()
        user = await self.store.get_user_by_email(email)
        if user is not None and user.is_verified:
            await self._issue_and_send_otp(email, "reset_password", now)
        return {
            "message": "Nếu email tồn tại trong hệ thống, mã OTP đặt lại mật khẩu đã được gửi.",
            "expires_in_seconds": self.OTP_TTL,
        }

    async def reset_password(self, raw_email: str, raw_otp: str, raw_new_password: str) -> dict:
        email = normalize_email(raw_email)
        otp = validate_otp_format(raw_otp)
        new_password = validate_password(raw_new_password)
        now = self.clock.now()
        await self._verify_and_consume_otp(email, "reset_password", otp, now)
        user = await self.store.get_user_by_email(email)
        if user is None or not user.is_verified:
            raise CoreError("INVALID_OTP", status=400)
        await self.store.update_password(user.id, hash_password(new_password), now)
        return {
            "message": "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.",
        }

    async def _resolve_verified_user(self, bearer_token: str) -> AuthUser:
        payload = self.identity.resolve_payload(bearer_token)
        user = await self.store.get_user_by_id(payload["owner"])
        if user is None or not user.is_verified or payload.get("tv") != user.token_version:
            raise CoreError("UNAUTHORIZED", status=401)
        return user

    async def get_current_user(self, bearer_token: str) -> dict:
        user = await self._resolve_verified_user(bearer_token)
        return {"id": user.id, "email": user.email, "role": user.role,
                "speech_consent": bool(user.consented_at is not None and user.speech_consent)}

    async def record_consent(self, user_id: str, speech_consent: bool) -> dict:
        now = self.clock.now()
        await self.store.record_consent(user_id, speech_consent, now)
        return {
            "consented": True,
            "consented_at": now,
            "speech_consent": speech_consent,
        }

    async def delete_account(
        self,
        bearer_token: str,
        raw_password: str,
        cleanup: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict:
        user = await self._resolve_verified_user(bearer_token)
        if not isinstance(raw_password, str) or not verify_password(
            raw_password, user.password_hash
        ):
            raise CoreError("INVALID_CREDENTIALS", status=401)
        if cleanup is not None:
            await cleanup(user.id)
        await self.store.delete_user(user.id, user.email)
        return {"deleted": True}
