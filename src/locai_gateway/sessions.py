"""Session boundaries — bound multi-turn agent context, flag when it's time to reset."""
from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class SessionState:
    session_id: str
    turn_count: int
    total_tokens: int
    boundary_reached: bool


class SessionStore:
    def __init__(self, conn: sqlite3.Connection, lock: threading.Lock):
        self._conn = conn
        self._lock = lock

    @staticmethod
    def new_id() -> str:
        return f"sess_{uuid.uuid4().hex[:20]}"

    def touch(self, session_id: str, tokens_used: int, max_turns: int, max_tokens: int) -> SessionState:
        """Record one turn against a session; return whether it just crossed a bound."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO sessions (session_id, created_at, turn_count, total_tokens, boundary_reached) "
                    "VALUES (?, ?, 0, 0, 0)",
                    (session_id, datetime.now(timezone.utc).isoformat()),
                )
                turn_count, total_tokens, boundary_reached = 0, 0, 0
            else:
                turn_count, total_tokens, boundary_reached = (
                    row["turn_count"], row["total_tokens"], row["boundary_reached"],
                )

            turn_count += 1
            total_tokens += tokens_used
            newly_reached = bool(boundary_reached)
            if not newly_reached:
                if (max_turns and turn_count >= max_turns) or (max_tokens and total_tokens >= max_tokens):
                    newly_reached = True

            self._conn.execute(
                "UPDATE sessions SET turn_count = ?, total_tokens = ?, boundary_reached = ? "
                "WHERE session_id = ?",
                (turn_count, total_tokens, 1 if newly_reached else 0, session_id),
            )
            self._conn.commit()
            return SessionState(session_id, turn_count, total_tokens, newly_reached)
