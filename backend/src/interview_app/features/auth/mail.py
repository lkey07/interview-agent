"""Minimal stdlib SMTP mail service for Interview Agent OTP emails."""

from __future__ import annotations

import asyncio
import html
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Protocol

from interview_core.errors import CoreError

from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

BRAND_NAME = "Interview Agent"


class MailPort(Protocol):
    async def send_otp_email(
        self,
        to_email: str,
        otp_code: str,
        purpose: str,
        expires_minutes: int = 10,
    ) -> None: ...


@dataclass(frozen=True)
class MailConfig:
    mailer: str
    host: str
    port: int
    username: str
    password: str
    encryption: str
    from_address: str
    from_name: str = BRAND_NAME

    @classmethod
    def from_env(cls) -> MailConfig:
        raw_port = (os.getenv("MAIL_PORT") or "587").strip()
        try:
            port = int(raw_port)
        except ValueError:
            port = 587
        from_address = (os.getenv("MAIL_FROM_ADDRESS") or os.getenv("MAIL_USERNAME") or "").strip().strip('"\'')
        from_name = (os.getenv("MAIL_FROM_NAME") or BRAND_NAME).strip().strip('"\'') or BRAND_NAME
        return cls(
            mailer=(os.getenv("MAIL_MAILER") or "smtp").strip().lower(),
            host=(os.getenv("MAIL_HOST") or "").strip(),
            port=port,
            username=(os.getenv("MAIL_USERNAME") or "").strip(),
            password=os.getenv("MAIL_PASSWORD") or "",
            encryption=(os.getenv("MAIL_ENCRYPTION") or "tls").strip().lower(),
            from_address=from_address,
            from_name=from_name,
        )


def render_otp_email(otp_code: str, purpose: str, expires_minutes: int = 10) -> tuple[str, str, str]:
    """Return ``(subject, plain_text, html_body)`` for an Interview Agent OTP email."""
    if purpose == "reset_password":
        subject = f"[{BRAND_NAME}] Mã đặt lại mật khẩu của bạn"
        heading = "Đặt lại mật khẩu"
        intro = f"Bạn vừa yêu cầu đặt lại mật khẩu cho tài khoản {BRAND_NAME}."
    else:
        subject = f"[{BRAND_NAME}] Mã xác thực tài khoản của bạn"
        heading = "Xác thực địa chỉ email"
        intro = f"Cảm ơn bạn đã đăng ký tài khoản tại {BRAND_NAME}."

    plain_text = (
        f"{BRAND_NAME} - {heading}\n\n"
        f"{intro}\n"
        f"Mã OTP của bạn là: {otp_code}\n\n"
        f"Mã này có hiệu lực trong {expires_minutes} phút. "
        "Vui lòng không chia sẻ mã này cho bất kỳ ai.\n"
        "Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua email.\n"
    )

    safe_code = html.escape(otp_code)
    safe_heading = html.escape(heading)
    safe_intro = html.escape(intro)
    html_body = f"""\
<!DOCTYPE html>
<html lang="vi">
<body style="margin:0;padding:24px;background:#f8fafc;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#0f172a;">
  <div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;padding:28px;">
    <div style="font-size:18px;font-weight:700;color:#0f172a;">{BRAND_NAME}</div>
    <h1 style="margin:16px 0 8px;font-size:20px;font-weight:600;color:#0f172a;">{safe_heading}</h1>
    <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#334155;">{safe_intro}</p>
    <div style="margin:0 0 20px;padding:16px;background:#f1f5f9;border-radius:10px;text-align:center;">
      <span style="font-size:30px;font-weight:700;letter-spacing:8px;color:#0f172a;">{safe_code}</span>
    </div>
    <p style="margin:0 0 8px;font-size:13px;line-height:1.5;color:#475569;">
      Mã xác thực có hiệu lực trong <strong>{expires_minutes} phút</strong>. Không chia sẻ mã này với bất kỳ ai.
    </p>
    <p style="margin:0;font-size:12px;line-height:1.5;color:#64748b;">
      Nếu bạn không thực hiện yêu cầu này, bạn có thể bỏ qua email một cách an toàn.
    </p>
  </div>
</body>
</html>"""
    return subject, plain_text, html_body


class SmtpMailService:
    """Send transactional OTP emails over SMTP using Python stdlib."""

    def __init__(self, config: MailConfig | None = None, *, timeout: float = 15.0):
        self.config = config
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> SmtpMailService:
        return cls(None)

    def _effective_config(self) -> MailConfig:
        return self.config if self.config is not None else MailConfig.from_env()

    def _send_sync(self, message: EmailMessage, cfg: MailConfig) -> None:
        if cfg.mailer != "smtp" or not cfg.host or not cfg.from_address:
            raise ValueError("SMTP mail configuration is incomplete")

        if cfg.encryption == "ssl":
            client_ctx = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=self.timeout)
        else:
            client_ctx = smtplib.SMTP(cfg.host, cfg.port, timeout=self.timeout)

        with client_ctx as server:
            server.ehlo()
            if cfg.encryption == "tls":
                server.starttls()
                server.ehlo()
            if cfg.username and cfg.password:
                server.login(cfg.username, cfg.password)
            server.send_message(message)

    async def send_otp_email(
        self,
        to_email: str,
        otp_code: str,
        purpose: str,
        expires_minutes: int = 10,
    ) -> None:
        cfg = self._effective_config()
        subject, plain_text, html_body = render_otp_email(otp_code, purpose, expires_minutes)
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((cfg.from_name, cfg.from_address))
        message["To"] = to_email
        message["Date"] = formatdate(localtime=True)
        domain = cfg.from_address.rsplit("@", 1)[-1] if "@" in cfg.from_address else None
        message["Message-ID"] = make_msgid(domain=domain)
        message.set_content(plain_text)
        message.add_alternative(html_body, subtype="html")

        try:
            await asyncio.to_thread(self._send_sync, message, cfg)
        except Exception:
            logger.exception("Failed to send OTP email (purpose=%s)", purpose)
            raise CoreError("EMAIL_DELIVERY_FAILED", status=503, retryable=True) from None
