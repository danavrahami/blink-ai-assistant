"""FastAPI app: chat (streamed as server-sent events), config and feedback."""
import json
import secrets
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import admin
import monitoring
from agent import run_chat
from config import settings

app = FastAPI(title=f"{settings.assistant_name} API")


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=50)
    level: str = "beginner"
    device_id: str | None = Field(default=None, max_length=64)


class FeedbackRequest(BaseModel):
    answer_id: str = Field(max_length=32)
    rating: Literal["up", "down"]
    reason: str | None = Field(default=None, max_length=50)
    comment: str | None = Field(default=None, max_length=1000)


@app.get("/api/health")
def health():
    return {"ok": True, "model": settings.model}


@app.get("/api/config")
def config():
    return {"assistant_name": settings.assistant_name}


@app.post("/api/chat")
def chat(req: ChatRequest):
    if req.messages[-1].role != "user":
        raise HTTPException(400, "The last message must be from the user.")

    def events():
        for event in run_chat([m.model_dump() for m in req.messages], req.level, req.device_id):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/feedback")
def feedback(req: FeedbackRequest):
    if not monitoring.save_feedback(req.answer_id, req.rating, req.reason, req.comment):
        raise HTTPException(404, "Answer not found.")
    return {"ok": True}


def _check_admin(code: str) -> None:
    if not settings.admin_code:
        raise HTTPException(503, "Set ADMIN_CODE in backend/.env to enable the admin dashboard.")
    if not secrets.compare_digest(code, settings.admin_code):
        raise HTTPException(401, "Wrong admin code.")


class CalibrationRequest(BaseModel):
    key: str = Field(max_length=120)
    verdicts: dict[str, Literal["agree", "disagree"]]
    comment: str | None = Field(default=None, max_length=1000)


@app.get("/api/admin/stats")
def admin_stats(days: int = 7, include_internal: bool = False, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return admin.stats(days=max(1, min(days, 90)), include_internal=include_internal)


@app.get("/api/admin/quality")
def admin_quality(x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return admin.quality()


@app.post("/api/admin/calibration")
def admin_calibration(req: CalibrationRequest, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    monitoring.save_calibration(req.key, req.verdicts, req.comment)
    return {"ok": True}
