"""Administrator endpoints of the interview-kb question bank (UC-11).

Approving, rejecting and retiring are human actions through the app; no MCP tool can do them.
Each action is written to the append-only audit log.
"""
from __future__ import annotations

import time
import uuid
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from interview_core.errors import CoreError

from .scopes import ALL_SCOPES, RESOURCE_SCOPES, TOOL_SCOPES
from .service import KbError


class ReviewInput(BaseModel):
    note: str = Field(default="", max_length=1000)


class ApproveInput(ReviewInput):
    """Corrections the administrator makes before approving; omitted fields keep the proposal."""
    text: str | None = Field(default=None, max_length=2000)
    type: Literal["technical", "behavioral", "situational"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    expected_signals: list[str] | None = Field(default=None, max_length=10)
    follow_up_hints: list[str] | None = Field(default=None, max_length=10)


class RetireInput(BaseModel):
    reason: str = Field(default="", max_length=1000)


def register_kb_admin_routes(app: FastAPI, *, kb, identity) -> None:
    service = kb.service

    async def admin(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        try:
            principal = await identity.resolve(authorization[7:])
        except Exception:
            raise CoreError("UNAUTHORIZED", status=401) from None
        if principal.role != "admin":
            raise CoreError("ADMIN_REQUIRED", status=403)
        return principal

    async def record(principal, action: str, params: dict, result: dict, outcome: str = "ok",
                     error_code: str | None = None) -> None:
        await kb.audit.append({
            "ts": time.time(), "call_id": uuid.uuid4().hex, "client_id": f"admin:{principal.owner_id}",
            "scopes": "", "transport": "admin-api", "method": "admin", "target": action, "outcome": outcome,
            "error_code": error_code, "params": params, "result": result, "session_id": None, "run_id": None,
            "duration_ms": 0.0})

    async def act(principal, action: str, params: dict, call):
        try:
            row = await call()
        except KbError as exc:
            await record(principal, action, params, {"error": exc.code}, "invalid_params"
                         if exc.status == 422 else "error", exc.code)
            # The reviewer needs to know which fields to fix, so the detail is returned here.
            return JSONResponse({"code": exc.code, "message": exc.code.replace("_", " ").capitalize(),
                                 "detail": exc.detail}, status_code=exc.status)
        await record(principal, action, params,
                     {k: row.get(k) for k in ("status", "indexed", "edited_fields") if k in row})
        return row

    @app.get("/api/v1/admin/kb/submissions")
    async def list_submissions(request: Request,
                               status: Literal["pending_review", "approved", "rejected"] | None = None,
                               limit: int = Query(default=100, ge=1, le=500)):
        await admin(request)
        return {"submissions": await kb.submissions.list(status, limit)}

    @app.post("/api/v1/admin/kb/submissions/{submission_id}/approve")
    async def approve(request: Request, submission_id: str, body: ApproveInput | None = None):
        principal = await admin(request)
        body = body or ApproveInput()
        edits = body.model_dump(exclude={"note"}, exclude_none=True)
        return await act(principal, "approve_question", {"submission_id": submission_id,
                                                         "edited_fields": sorted(edits)},
                         lambda: service.approve(principal.owner_id, submission_id, edits, body.note))

    @app.post("/api/v1/admin/kb/submissions/{submission_id}/reject")
    async def reject(request: Request, submission_id: str, body: ReviewInput | None = None):
        principal = await admin(request)
        body = body or ReviewInput()
        return await act(principal, "reject_question", {"submission_id": submission_id},
                         lambda: service.reject(principal.owner_id, submission_id, body.note))

    @app.get("/api/v1/admin/kb/questions")
    async def approved_questions(request: Request, status: Literal["active", "retired"] | None = None):
        await admin(request)
        return {"questions": await service.approved.list(status, with_guidance=True, limit=500)}

    @app.post("/api/v1/admin/kb/questions/{question_id}/retire")
    async def retire(request: Request, question_id: str, body: RetireInput | None = None):
        principal = await admin(request)
        body = body or RetireInput()
        return await act(principal, "retire_question", {"question_id": question_id},
                         lambda: service.retire(principal.owner_id, question_id, body.reason))

    @app.get("/api/v1/admin/kb/questions/export")
    async def export(request: Request):
        principal = await admin(request)
        data = await service.export_approved()
        await record(principal, "export_approved", {}, {"count": len(data["questions"])})
        return data

    @app.get("/api/v1/admin/kb/audit")
    async def audit_log(request: Request, limit: int = Query(default=100, ge=1, le=500),
                        client_id: str | None = Query(default=None, max_length=100)):
        await admin(request)
        return {"entries": await kb.audit.recent(limit, client_id)}

    @app.get("/api/v1/admin/kb/clients")
    async def clients(request: Request):
        await admin(request)
        return {
            "transport": kb.transport,
            "clients": [{"client_id": c.client_id, "scopes": sorted(c.scopes)} for c in kb.registry.clients()],
            "scopes": list(ALL_SCOPES),
            "tool_scopes": {name: list(scopes) for name, scopes in TOOL_SCOPES.items()},
            "resource_scopes": list(RESOURCE_SCOPES),
        }
