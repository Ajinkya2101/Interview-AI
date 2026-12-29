"""Interview flow: prompt assembly, turns, end detection and SCORING JSON extraction."""
from __future__ import annotations

import json
import re
import uuid

from . import config, db, llm
from .roles import ROLES, Role

END_MARKER = "Interview has ended"
CLOSING_LINE = "Interview has ended, Thank you for your time!"
KICKOFF = "Hello, I'm ready to begin the interview."
END_REQUEST = "I would like to end the interview now."
SCORING_RETRY = (
    "The interview is over. Reply with the SCORING JSON only, exactly in the required format, "
    "with no other text and no code fences."
)


class InterviewError(RuntimeError):
    pass


def role_labels(session) -> dict:
    """Display names for a stored session's role, level and location."""
    role = ROLES.get(session["role"])
    level, location = session["experience_level"], session["work_location"]
    return {
        "role": role.title if role else session["role"],
        "experienceLevel": role.levels.get(level, level) if role else level,
        "workLocation": role.locations.get(location, location) if role else location,
    }


def build_prompt(role: Role, level: str, location: str, cv_text: str) -> str:
    template = (config.PROMPTS_DIR / role.prompt_file).read_text(encoding="utf-8")
    # str.replace, not str.format: the template contains literal JSON braces.
    return (
        template.replace("{experience_level}", role.levels[level])
        .replace("{work_location}", role.locations[location])
        .replace("{cv_text}", cv_text.strip())
    )


def _turns(session_id: str) -> list[llm.Turn]:
    turns = []
    for row in db.get_messages(session_id):
        role = "assistant" if row["role"] == "interviewer" else "user"
        turns.append(llm.Turn(role, row["raw_content"] or row["content"]))
    return turns


def _extract_json(text: str) -> dict | None:
    cleaned = re.sub(r"```(?:json)?", "", text)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def start(name: str, role_key: str, level: str, location: str, cv_text: str) -> dict:
    role = ROLES.get(role_key)
    if role is None:
        raise InterviewError("Unknown job role.")
    if level not in role.levels or location not in role.locations:
        raise InterviewError("Unknown experience level or location for this role.")
    session_id = uuid.uuid4().hex
    prompt = build_prompt(role, level, location, f"Candidate name: {name}\n\n{cv_text}")
    db.create_session(
        session_id, name=name, role=role_key, level=level, location=location, cv=cv_text,
        system_prompt=prompt, model_id=config.CHAT_MODEL_ID,
    )
    db.add_message(session_id, "candidate", KICKOFF, visible=False)
    reply = llm.chat(prompt, _turns(session_id))
    db.add_message(session_id, "interviewer", reply.text, raw=reply.text, latency_ms=reply.latency_ms)
    return {"sessionId": session_id, "role": role.title, "reply": reply.text}


def respond(session_id: str, text: str, *, end_requested: bool = False) -> dict:
    session = db.get_session(session_id)
    if session is None:
        raise InterviewError("This interview session does not exist.")
    if session["status"] == "ended":
        return {"reply": CLOSING_LINE, "ended": True, "evaluationReady": db.get_evaluation(session_id) is not None}

    db.add_message(session_id, "candidate", text)
    try:
        reply = llm.chat(session["system_prompt"], _turns(session_id))
    except llm.LLMError:
        db.delete_last_message(session_id, "candidate")
        raise

    raw = reply.text
    ended = END_MARKER.lower() in raw.lower()
    if end_requested and not ended:
        # The model kept interviewing despite an explicit end request: ask once more, firmly.
        db.add_message(session_id, "interviewer", raw, raw=raw, visible=False, latency_ms=reply.latency_ms)
        db.add_message(session_id, "candidate", f"{END_REQUEST} Please close the interview now.", visible=False)
        reply = llm.chat(session["system_prompt"], _turns(session_id))
        raw = reply.text
        ended = True

    if not ended:
        db.add_message(session_id, "interviewer", raw, raw=raw, latency_ms=reply.latency_ms)
        return {"reply": raw, "ended": False}

    db.add_message(session_id, "interviewer", CLOSING_LINE, raw=raw, latency_ms=reply.latency_ms)
    scoring = _extract_json(raw)
    if scoring is None:
        db.add_message(session_id, "candidate", SCORING_RETRY, visible=False)
        retry = llm.chat(session["system_prompt"], _turns(session_id))
        db.add_message(session_id, "interviewer", retry.text, raw=retry.text, visible=False,
                       latency_ms=retry.latency_ms)
        raw = retry.text
        scoring = _extract_json(raw)
    db.save_evaluation(session_id, scoring, raw)
    db.end_session(session_id)
    return {"reply": CLOSING_LINE, "ended": True, "evaluationReady": scoring is not None}


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


SCORE_KEYS = {
    "technicalKnowledge": "technicalKnowledgeScore",
    "problemSolving": "problemSolvingScore",
    "culturalFit": "culturalFitScore",
    "communication": "communicationScore",
}


def _score(value) -> float | None:
    """A score as a float. The model sometimes sends numbers as strings ("8") or "8/10"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.match(r"\s*(\d+(?:\.\d+)?)", value)
        if match:
            return float(match.group(1))
    return None


def _averages(scoring: dict | None) -> dict:
    """Per-category and overall means across the scored main questions."""
    if not scoring:
        return {}
    questions = [q for q in (scoring.get("questionScores") or []) if isinstance(q, dict)]
    averages = {}
    for name, key in SCORE_KEYS.items():
        vals = [v for q in questions if (v := _score(q.get(key))) is not None]
        averages[name] = _average(vals)
    all_vals = [v for q in questions for k in SCORE_KEYS.values() if (v := _score(q.get(k))) is not None]
    averages["overall"] = _average(all_vals)
    averages["questionsScored"] = len(questions)
    return averages


def attempts() -> list[dict]:
    rows = []
    for r in db.list_sessions():
        scoring = json.loads(r["scoring_json"]) if r["scoring_json"] else None
        avg = _averages(scoring)
        rows.append({
            "sessionId": r["id"],
            "candidateName": r["candidate_name"],
            **role_labels(r),
            "status": r["status"],
            "modelId": r["model_id"],
            "startedAt": r["created_at"],
            "endedAt": r["ended_at"],
            "messageCount": r["message_count"],
            "scored": scoring is not None,
            "overall": avg.get("overall"),
            "averages": avg,
            "cvScore": scoring.get("cvScore") if scoring else None,
            "levelExpectation": scoring.get("levelExpectation") if scoring else None,
        })
    return rows


def evaluation(session_id: str) -> dict:
    session = db.get_session(session_id)
    if session is None:
        raise InterviewError("This interview session does not exist.")
    row = db.get_evaluation(session_id)
    if row is None:
        raise InterviewError("The evaluation is not ready yet.")
    scoring = json.loads(row["scoring_json"]) if row["scoring_json"] else None
    averages = _averages(scoring)

    return {
        "sessionId": session_id,
        "candidateName": session["candidate_name"],
        **role_labels(session),
        "startedAt": session["created_at"],
        "endedAt": session["ended_at"],
        "modelId": session["model_id"],
        "parseOk": bool(row["parse_ok"]),
        "scoring": scoring,
        "averages": averages,
        "rawOutput": None if scoring else row["raw_output"],
    }


def transcript(session_id: str) -> list[dict]:
    return [
        {"role": r["role"], "content": r["content"], "createdAt": r["created_at"]}
        for r in db.get_messages(session_id, visible_only=True)
    ]
