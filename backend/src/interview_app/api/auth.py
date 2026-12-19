"""REST endpoints for email/password authentication, OTP verification, and password reset."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import FastAPI, Request
from interview_core.errors import CoreError
from pydantic import BaseModel

from interview_app.features.auth.service import AuthService


class RegisterInput(BaseModel):
    email: str
    password: str


class VerifyEmailInput(BaseModel):
    email: str
    otp: str


class ResendOtpInput(BaseModel):
    email: str
    purpose: Literal["verify_email", "reset_password"]


class LoginInput(BaseModel):
    email: str
    password: str


class ForgotPasswordInput(BaseModel):
    email: str


class ResetPasswordInput(BaseModel):
    email: str
    otp: str
    new_password: str


class DeleteAccountInput(BaseModel):
    password: str


def register_auth_routes(
    app: FastAPI,
    *,
    auth_service: AuthService,
    delete_cleanup: Callable[[str], Awaitable[None]] | None = None,
) -> None:
    @app.post("/api/v1/auth/register", status_code=201)
    async def register(body: RegisterInput):
        return await auth_service.register(body.email, body.password)

    @app.post("/api/v1/auth/verify-email")
    async def verify_email(body: VerifyEmailInput):
        return await auth_service.verify_email(body.email, body.otp)

    @app.post("/api/v1/auth/resend-otp")
    async def resend_otp(body: ResendOtpInput):
        return await auth_service.resend_otp(body.email, body.purpose)

    @app.post("/api/v1/auth/login")
    async def login(body: LoginInput):
        return await auth_service.login(body.email, body.password)

    @app.post("/api/v1/auth/forgot-password")
    async def forgot_password(body: ForgotPasswordInput):
        return await auth_service.forgot_password(body.email)

    @app.post("/api/v1/auth/reset-password")
    async def reset_password(body: ResetPasswordInput):
        return await auth_service.reset_password(body.email, body.otp, body.new_password)

    @app.get("/api/v1/auth/me")
    async def me(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        return await auth_service.get_current_user(authorization[7:])

    @app.delete("/api/v1/auth/me")
    async def delete_me(body: DeleteAccountInput, request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        return await auth_service.delete_account(
            authorization[7:], body.password, cleanup=delete_cleanup
        )
