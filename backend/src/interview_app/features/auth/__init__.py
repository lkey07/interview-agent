"""Authentication feature package."""

from .mail import MailConfig, MailPort, SmtpMailService, render_otp_email
from .service import AuthService, InMemoryAuthStore, PostgresAuthStore

__all__ = [
    "AuthService",
    "InMemoryAuthStore",
    "MailConfig",
    "MailPort",
    "PostgresAuthStore",
    "SmtpMailService",
    "render_otp_email",
]
