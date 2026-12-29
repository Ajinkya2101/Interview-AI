"""SQLite storage for sessions, the full transcript and the evaluation."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id                TEXT PRIMARY KEY,
    candidate_name    TEXT NOT NULL,
    role              TEXT NOT NULL,                    -- key in roles.ROLES
    experience_level  TEXT NOT NULL,
    work_location     TEXT NOT NULL,
    cv_text           TEXT NOT NULL,
    system_prompt     TEXT NOT NULL,
    model_id          TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',   -- active | ended
    created_at        TEXT NOT NULL,
    ended_at          TEXT
);

-- Every turn, in order. role: interviewer | candidate.
-- visible = 0 marks the hidden kickoff turn and model-only retries.
-- raw_content keeps the model's untrimmed output (closing line + SCORING JSON).
CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL REFERENCES sessions(id),
    seq          INTEGER NOT NULL,
    role         TEXT NOT NULL,
    content      TEXT NOT NULL,
    raw_content  TEXT,
    visible      INTEGER NOT NULL DEFAULT 1,
    latency_ms   INTEGER,
    created_at   TEXT NOT NULL,
    UNIQUE (session_id, seq)
);

CREATE TABLE IF NOT EXISTS evaluations (
    session_id    TEXT PRIMARY KEY REFERENCES sessions(id),
    scoring_json  TEXT,
    raw_output    TEXT NOT NULL,
    parse_ok      INTEGER NOT NULL,
    created_at    TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Databases from before there were several roles: every attempt was for the OTM role.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "role" not in columns:
            conn.execute("ALTER TABLE sessions ADD COLUMN role TEXT NOT NULL DEFAULT 'otm_gtm_descartes'")


def create_session(session_id: str, *, name: str, role: str, level: str, location: str, cv: str,
                   system_prompt: str, model_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, candidate_name, role, experience_level, work_location, cv_text,"
            " system_prompt, model_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, name, role, level, location, cv, system_prompt, model_id, now()),
        )


def get_session(session_id: str) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()


def end_session(session_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE sessions SET status = 'ended', ended_at = ? WHERE id = ?", (now(), session_id)
        )


def add_message(session_id: str, role: str, content: str, *, raw: str | None = None,
                visible: bool = True, latency_ms: int | None = None) -> None:
    with connect() as conn:
        seq = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO messages (session_id, seq, role, content, raw_content, visible,"
            " latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, seq, role, content, raw, int(visible), latency_ms, now()),
        )


def delete_last_message(session_id: str, role: str) -> None:
    """Undo a candidate turn whose model call failed, so it can be resent."""
    with connect() as conn:
        conn.execute(
            "DELETE FROM messages WHERE id = (SELECT id FROM messages WHERE session_id = ?"
            " ORDER BY seq DESC LIMIT 1) AND role = ?",
            (session_id, role),
        )


def get_messages(session_id: str, *, visible_only: bool = False) -> list[sqlite3.Row]:
    sql = "SELECT * FROM messages WHERE session_id = ?"
    if visible_only:
        sql += " AND visible = 1"
    with connect() as conn:
        return conn.execute(sql + " ORDER BY seq", (session_id,)).fetchall()


def save_evaluation(session_id: str, scoring: dict | None, raw: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO evaluations (session_id, scoring_json, raw_output, parse_ok,"
            " created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, json.dumps(scoring) if scoring else None, raw, int(scoring is not None), now()),
        )


def get_evaluation(session_id: str) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM evaluations WHERE session_id = ?", (session_id,)
        ).fetchone()


def list_sessions() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            "SELECT s.id, s.candidate_name, s.role, s.experience_level, s.work_location, s.status,"
            " s.model_id, s.created_at, s.ended_at, e.scoring_json, e.parse_ok,"
            " (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.visible = 1) AS message_count"
            " FROM sessions s LEFT JOIN evaluations e ON e.session_id = s.id"
            " ORDER BY s.created_at DESC"
        ).fetchall()


def delete_session(session_id: str) -> bool:
    with connect() as conn:
        conn.execute("DELETE FROM evaluations WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        return conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount > 0


def reset_all() -> int:
    with connect() as conn:
        conn.execute("DELETE FROM evaluations")
        conn.execute("DELETE FROM messages")
        return conn.execute("DELETE FROM sessions").rowcount
