"""FastAPI app: chat (streamed as server-sent events), config and feedback."""
import json
import secrets
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import admin
import monitoring
import review
from agent import run_chat
from config import settings
from eval.judge import CRITERIA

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
    if not secrets.compare_digest(code.encode("utf-8"), settings.admin_code.encode("utf-8")):
        raise HTTPException(401, "Wrong admin code.")


class CalibrationRequest(BaseModel):
    key: str = Field(max_length=120)
    verdicts: dict[str, Literal["agree", "disagree"]]
    comment: str | None = Field(default=None, max_length=1000)


@app.get("/api/admin/stats")
def admin_stats(days: int = 7, include_internal: bool = False, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    data = admin.stats(days=max(1, min(days, 90)), include_internal=include_internal)
    data["overview"]["open_findings"] = review.open_count(days=30, include_internal=include_internal)
    q = admin.quality()
    ev = q["evaluation"]
    data["overview"]["quality"] = {
        "judge_pass": ev["judge_pass"] if ev else None, "runs": ev["runs"] if ev else None,
        "prompt_version": ev["prompt_version"] if ev else None,
        "agreement": q["agreement"]["rate"] if q["agreement"] else None,
    }
    return data


class TriageRequest(BaseModel):
    finding_id: str = Field(max_length=80)
    kind: Literal["thumbs_down", "help_gap", "error", "tool_error"]
    status: Literal["open", "fixed", "content", "wont_fix", "test"]
    note: str | None = Field(default=None, max_length=1000)


class EvalCaseRequest(BaseModel):
    finding_id: str = Field(max_length=80)
    question: str = Field(min_length=1, max_length=2000)
    expected: str = Field(min_length=5, max_length=2000)
    category: str = Field(default="finding", max_length=60)


@app.get("/api/admin/review")
def admin_review(days: int = 30, include_internal: bool = False, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return review.findings(days=max(1, min(days, 90)), include_internal=include_internal)


@app.post("/api/admin/triage")
def admin_triage(req: TriageRequest, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    review.save_triage(req.finding_id, req.kind, req.status, req.note)
    return {"ok": True}


@app.post("/api/admin/eval-case")
def admin_eval_case(req: EvalCaseRequest, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return review.add_eval_case(req.finding_id, req.question, req.expected, req.category)


@app.get("/api/admin/answers")
def admin_answers(include_internal: bool = False, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return monitoring.recent_answers(30, include_internal)


@app.get("/api/admin/trace/{answer_id}")
def admin_trace(answer_id: str, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    trace = monitoring.load_trace(answer_id)
    if trace is None:
        raise HTTPException(404, "No answer with that id.")
    return trace


@app.get("/api/admin/quality")
def admin_quality(x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    return admin.quality()


@app.post("/api/admin/calibration")
def admin_calibration(req: CalibrationRequest, x_admin_code: str = Header(default="")):
    _check_admin(x_admin_code)
    if set(req.verdicts) - set(CRITERIA):
        raise HTTPException(400, f"Unknown criteria: {sorted(set(req.verdicts) - set(CRITERIA))}")
    monitoring.save_calibration(req.key, req.verdicts, req.comment)
    return {"ok": True}
