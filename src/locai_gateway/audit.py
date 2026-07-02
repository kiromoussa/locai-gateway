"""Append-only, hash-chained audit log — SQLite, zero external dependencies.

Same design as LocAI's enterprise audit chain: every event's ``event_hash`` =
SHA-256(prev_hash || canonical_payload). Any insertion, deletion, or mutation
breaks the chain and is detectable by ``verify()``.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

GENESIS_HASH = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action_type TEXT NOT NULL,
    session_id TEXT,
    key_id TEXT,
    provider TEXT,
    model TEXT,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    policy_decision TEXT DEFAULT '',
    detail_json TEXT DEFAULT '{}',
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    turn_count INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    boundary_reached INTEGER DEFAULT 0
);
"""


def _canonical(fields: dict[str, Any]) -> str:
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), default=str)


def compute_event_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    return hashlib.sha256((prev_hash + _canonical(fields)).encode("utf-8")).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _core_fields(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "seq": row["seq"],
        "ts": row["ts"],
        "action_type": row["action_type"],
        "session_id": row["session_id"],
        "key_id": row["key_id"],
        "provider": row["provider"],
        "model": row["model"],
        "prompt_tokens": row["prompt_tokens"],
        "completion_tokens": row["completion_tokens"],
        "policy_decision": row["policy_decision"],
        "detail_json": row["detail_json"],
    }


@dataclass
class AuditEvent:
    seq: int
    ts: str
    action_type: str
    session_id: str | None
    key_id: str | None
    provider: str | None
    model: str | None
    prompt_tokens: int
    completion_tokens: int
    policy_decision: str
    detail: dict[str, Any]
    prev_hash: str
    event_hash: str


class AuditChain:
    """One instance per process. SQLite + an in-process lock serialize appends."""

    def __init__(self, db_path: str):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def record(
        self,
        *,
        action_type: str,
        session_id: str | None = None,
        key_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        policy_decision: str = "",
        detail: dict[str, Any] | None = None,
    ) -> AuditEvent:
        detail = detail or {}
        with self._lock:
            cur = self._conn.execute(
                "SELECT seq, event_hash FROM audit_events ORDER BY seq DESC LIMIT 1"
            )
            row = cur.fetchone()
            prev_hash = row["event_hash"] if row else GENESIS_HASH
            seq = (row["seq"] + 1) if row else 1
            ts = datetime.now(timezone.utc).isoformat()

            core = {
                "seq": seq,
                "ts": ts,
                "action_type": action_type,
                "session_id": session_id,
                "key_id": key_id,
                "provider": provider,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "policy_decision": policy_decision,
                "detail_json": _canonical(detail),
            }
            event_hash = compute_event_hash(prev_hash, core)

            self._conn.execute(
                """INSERT INTO audit_events
                   (seq, ts, action_type, session_id, key_id, provider, model,
                    prompt_tokens, completion_tokens, policy_decision, detail_json,
                    prev_hash, event_hash)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    seq, ts, action_type, session_id, key_id, provider, model,
                    prompt_tokens, completion_tokens, policy_decision, core["detail_json"],
                    prev_hash, event_hash,
                ),
            )
            self._conn.commit()
            return AuditEvent(
                seq=seq, ts=ts, action_type=action_type, session_id=session_id,
                key_id=key_id, provider=provider, model=model,
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                policy_decision=policy_decision, detail=detail,
                prev_hash=prev_hash, event_hash=event_hash,
            )

    def verify(self) -> dict[str, Any]:
        cur = self._conn.execute("SELECT * FROM audit_events ORDER BY seq ASC")
        rows = cur.fetchall()
        prev_hash = GENESIS_HASH
        for row in rows:
            expected = compute_event_hash(prev_hash, _core_fields(row))
            if row["prev_hash"] != prev_hash or row["event_hash"] != expected:
                return {
                    "total_events": len(rows),
                    "chain_intact": False,
                    "first_broken_seq": row["seq"],
                    "message": f"Integrity check failed at seq={row['seq']}.",
                }
            prev_hash = row["event_hash"]
        return {
            "total_events": len(rows),
            "chain_intact": True,
            "first_broken_seq": None,
            "message": "SHA-256 hash chain verified — log integrity intact.",
        }

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            "SELECT * FROM audit_events ORDER BY seq DESC LIMIT ?", (limit,)
        )
        out = []
        for row in cur.fetchall():
            d = dict(row)
            d["detail"] = json.loads(d.pop("detail_json") or "{}")
            out.append(d)
        return out

    def session_store(self) -> "SessionStore":
        from locai_gateway.sessions import SessionStore

        return SessionStore(self._conn, self._lock)

    def stats(self) -> dict[str, Any]:
        cur = self._conn.execute(
            """SELECT COUNT(*) AS n, COALESCE(SUM(prompt_tokens),0) AS pt,
                      COALESCE(SUM(completion_tokens),0) AS ct
               FROM audit_events WHERE action_type = 'MODEL_INVOCATION'"""
        )
        row = cur.fetchone()
        sessions = self._conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()
        return {
            "model_invocations": row["n"],
            "prompt_tokens": row["pt"],
            "completion_tokens": row["ct"],
            "total_tokens": row["pt"] + row["ct"],
            "sessions": sessions["n"],
        }
