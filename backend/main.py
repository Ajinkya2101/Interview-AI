"""FastAPI app: JSON API under /api and the static chat UI at /."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db, interview, llm
from .roles import ROLES

app = FastAPI(title="Interview AI")
app.add_middleware(GZipMiddleware, minimum_size=1000)
db.init()


class StartRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str
    level: str
    location: str
    cv: str = Field(min_length=40, max_length=60_000)


class MessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8_000)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except interview.InterviewError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/config")
def get_config():
    return {
        "company": config.COMPANY_NAME,
        "roles": {
            key: {"title": role.title, "levels": role.levels, "locations": role.locations}
            for key, role in ROLES.items()
        },
        "model": config.CHAT_MODEL_ID,
    }


@app.post("/api/sessions")
def start_session(body: StartRequest):
    return _call(interview.start, body.name.strip(), body.role, body.level, body.location, body.cv)


@app.post("/api/sessions/{session_id}/messages")
def send_message(session_id: str, body: MessageRequest):
    return _call(interview.respond, session_id, body.text.strip())


@app.post("/api/sessions/{session_id}/end")
def end_interview(session_id: str):
    return _call(interview.respond, session_id, interview.END_REQUEST, end_requested=True)


@app.get("/api/sessions/{session_id}/evaluation")
def get_evaluation(session_id: str):
    return _call(interview.evaluation, session_id)


@app.get("/api/sessions")
def list_attempts():
    return interview.attempts()


@app.delete("/api/sessions")
def reset_simulation():
    return {"deleted": db.reset_all()}


@app.delete("/api/sessions/{session_id}")
def delete_attempt(session_id: str):
    if not db.delete_session(session_id):
        raise HTTPException(status_code=404, detail="This interview session does not exist.")
    return {"deleted": 1}


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="This interview session does not exist.")
    return {
        "sessionId": session_id,
        "status": session["status"],
        "candidateName": session["candidate_name"],
        "role": interview.role_labels(session)["role"],
        "evaluationReady": db.get_evaluation(session_id) is not None,
    }


@app.get("/api/sessions/{session_id}/transcript")
def get_transcript(session_id: str):
    if db.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="This interview session does not exist.")
    return interview.transcript(session_id)


class RevalidatedStaticFiles(StaticFiles):
    """Makes browsers check for a newer file on every load, so a deploy never mixes old JS with a new page."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", RevalidatedStaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
