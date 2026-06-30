"""
Persistence: SQLite, built-in, single file.

Two tables, on purpose:

  submissions  — the CURRENT state of each piece of content (mutable: its
                 status flips to 'under_review' when an appeal lands).
  audit_log    — an APPEND-ONLY history of every decision and appeal event.
                 Append-only is the right shape for an audit trail: you never
                 edit the past, you record what happened and when.

Each call opens its own short-lived connection. The Flask dev server is
threaded, and SQLite connections aren't safe to share across threads, so
connection-per-operation is the simplest correct choice here.
"""

import json
import sqlite3
from datetime import datetime, timezone

import config


def _connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _now_iso():
    # UTC, ISO-8601 with trailing Z — unambiguous in logs.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z")


def init_db():
    """Create tables if they don't exist. Safe to call on every startup."""
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                content_id        TEXT PRIMARY KEY,
                creator_id        TEXT NOT NULL,
                text              TEXT NOT NULL,
                attribution       TEXT NOT NULL,
                confidence        REAL NOT NULL,
                p_ai              REAL NOT NULL,
                llm_score         REAL NOT NULL,
                stylometric_score REAL NOT NULL,
                status            TEXT NOT NULL,
                created_at        TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                content_id        TEXT NOT NULL,
                creator_id        TEXT,
                event_type        TEXT NOT NULL,   -- 'classified' | 'appeal'
                timestamp         TEXT NOT NULL,
                attribution       TEXT,
                confidence        REAL,
                p_ai              REAL,
                llm_score         REAL,
                stylometric_score REAL,
                status            TEXT,
                appeal_reasoning  TEXT,
                signals_json      TEXT             -- full signal evidence blob
            )
        """)


def record_submission(content_id, creator_id, text, result):
    """Insert the submission row and append a 'classified' audit event.
    These happen together so the audit log can never disagree with the
    stored decision."""
    ts = _now_iso()
    with _connect() as conn:
        conn.execute("""
            INSERT INTO submissions
                (content_id, creator_id, text, attribution, confidence,
                 p_ai, llm_score, stylometric_score, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (content_id, creator_id, text, result["attribution"],
              result["confidence"], result["p_ai"], result["llm_score"],
              result["stylometric_score"], "classified", ts))

        conn.execute("""
            INSERT INTO audit_log
                (content_id, creator_id, event_type, timestamp, attribution,
                 confidence, p_ai, llm_score, stylometric_score, status,
                 appeal_reasoning, signals_json)
            VALUES (?, ?, 'classified', ?, ?, ?, ?, ?, ?, 'classified', NULL, ?)
        """, (content_id, creator_id, ts, result["attribution"],
              result["confidence"], result["p_ai"], result["llm_score"],
              result["stylometric_score"], json.dumps(result.get("signals", {}))))
    return ts


def get_submission(content_id):
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE content_id = ?",
            (content_id,)).fetchone()
    return dict(row) if row else None


def file_appeal(content_id, creator_reasoning):
    """Flip status to 'under_review' and append an 'appeal' audit event that
    carries the ORIGINAL decision alongside the creator's reasoning — so the
    reviewer sees the contested verdict and the rebuttal in one record.

    Returns the original decision dict, or None if content_id is unknown."""
    submission = get_submission(content_id)
    if submission is None:
        return None

    ts = _now_iso()
    with _connect() as conn:
        conn.execute(
            "UPDATE submissions SET status = 'under_review' WHERE content_id = ?",
            (content_id,))
        conn.execute("""
            INSERT INTO audit_log
                (content_id, creator_id, event_type, timestamp, attribution,
                 confidence, p_ai, llm_score, stylometric_score, status,
                 appeal_reasoning, signals_json)
            VALUES (?, ?, 'appeal', ?, ?, ?, ?, ?, ?, 'under_review', ?, NULL)
        """, (content_id, submission["creator_id"], ts,
              submission["attribution"], submission["confidence"],
              submission["p_ai"], submission["llm_score"],
              submission["stylometric_score"], creator_reasoning))
    return submission


def get_recent_log(limit=50):
    """Most-recent-first audit entries for the GET /log endpoint."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
    entries = []
    for row in rows:
        entry = dict(row)
        if entry.get("signals_json"):
            try:
                entry["signals"] = json.loads(entry["signals_json"])
            except (ValueError, TypeError):
                entry["signals"] = None
        entry.pop("signals_json", None)
        entries.append(entry)
    return entries


def get_appeal_queue():
    """What a human reviewer sees: everything currently under review."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM submissions WHERE status = 'under_review' "
            "ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]
