"""Usage limits and audit log for the AI assistant (table ops.assistant_log).

Three limits, checked in one transaction before Claude is called:
* per browser session and feature (default 20 SQL questions and 20 chat questions);
* per visitor per hour, both features together (a new tab gets a new session);
* for the whole site per day, so a public demo can never run up a large bill.

The log lives in PostgreSQL rather than in memory because the API runs two workers.
Visitors are stored as a salted hash of their IP address, never the address itself.
"""
from __future__ import annotations

import hashlib
import re

from ..config import settings
from ..db import pool

FEATURES = ("sql", "chat")
_SESSION_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class LimitReached(RuntimeError):
    pass


def valid_session(session_id: str | None) -> bool:
    return bool(session_id and _SESSION_RE.match(session_id))


def client_hash(forwarded_for: str | None, peer: str | None) -> str:
    """Viewer IP: CloudFront appends it to X-Forwarded-For and nginx then appends the edge
    address, so it is the second-to-last entry (earlier entries can be set by the client)."""
    parts = [p.strip() for p in (forwarded_for or "").split(",") if p.strip()]
    ip = parts[-2] if len(parts) >= 2 else (parts[-1] if parts else (peer or "unknown"))
    return hashlib.sha256(f"{settings.admin_token}|{ip}".encode()).hexdigest()[:16]


def remaining(feature: str, session_id: str) -> int:
    with pool.connection() as conn:
        used = conn.execute(
            "SELECT count(*) AS n FROM ops.assistant_log WHERE session_id = %s AND feature = %s",
            (session_id, feature),
        ).fetchone()["n"]
    return max(0, settings.assistant_session_limit - used)


def reserve(feature: str, session_id: str, client: str, question: str) -> tuple[int, int]:
    """Check every limit and log the question. Returns (log_id, questions left after this one)."""
    with pool.connection() as conn, conn.transaction():
        # One session's requests queue up here, so two tabs racing cannot both slip past.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (session_id,))
        counts = conn.execute(
            """
            SELECT count(*) FILTER (WHERE session_id = %(s)s AND feature = %(f)s)            AS session_used,
                   count(*) FILTER (WHERE client_hash = %(c)s
                                      AND created_at > now() - interval '1 hour')            AS client_hour,
                   count(*) FILTER (WHERE created_at > date_trunc('day', now()))             AS site_today
            FROM ops.assistant_log
            WHERE created_at > now() - interval '7 days'
            """,
            {"s": session_id, "f": feature, "c": client},
        ).fetchone()
        label = "SQL questions" if feature == "sql" else "assistant questions"
        if counts["session_used"] >= settings.assistant_session_limit:
            raise LimitReached(f"This session has used all {settings.assistant_session_limit} {label}.")
        if counts["client_hour"] >= settings.assistant_hourly_limit:
            raise LimitReached("Too many questions from this network in the last hour. Please try later.")
        if counts["site_today"] >= settings.assistant_daily_limit:
            raise LimitReached("The assistant has reached today's limit for this demo site. Please try tomorrow.")
        log_id = conn.execute(
            """
            INSERT INTO ops.assistant_log (feature, session_id, client_hash, question)
            VALUES (%s, %s, %s, %s) RETURNING log_id
            """,
            (feature, session_id, client, question[:4000]),
        ).fetchone()["log_id"]
    return log_id, settings.assistant_session_limit - counts["session_used"] - 1


def finish(log_id: int, *, ok: bool, answer: str | None, queries: list[str],
           usage: dict | None, latency_ms: int) -> None:
    usage = usage or {}
    with pool.connection() as conn:
        conn.execute(
            """
            UPDATE ops.assistant_log
               SET ok = %s, answer = %s, queries = %s, input_tokens = %s,
                   output_tokens = %s, latency_ms = %s
             WHERE log_id = %s
            """,
            (ok, (answer or "")[:8000], queries, usage.get("input_tokens"),
             usage.get("output_tokens"), latency_ms, log_id),
        )
