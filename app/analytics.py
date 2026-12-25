import math
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "usage.db"
DEFAULT_RETENTION_DAYS = 90
MAX_QUESTION_LENGTH = 2000
MAX_ERROR_LENGTH = 1000


def _database_path() -> str:
    path = os.getenv("QA_ANALYTICS_DB", "").strip()
    return path or str(DEFAULT_DB_PATH)


def _retention_days() -> int:
    try:
        value = int(
            os.getenv(
                "QA_ANALYTICS_RETENTION_DAYS",
                str(DEFAULT_RETENTION_DAYS),
            )
        )
    except ValueError:
        return DEFAULT_RETENTION_DAYS

    return max(0, value)


def _connect() -> sqlite3.Connection:
    path = _database_path()

    if path != ":memory:":
        Path(path).expanduser().resolve().parent.mkdir(
            parents=True,
            exist_ok=True,
        )

    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=10000")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS usage_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            session_id TEXT,
            question TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('success', 'error')),
            duration_ms INTEGER NOT NULL,
            answer_length INTEGER,
            image_count INTEGER,
            model TEXT,
            prompt_tokens INTEGER,
            completion_tokens INTEGER,
            error TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_usage_events_created_at "
        "ON usage_events(created_at)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_usage_events_status "
        "ON usage_events(status)"
    )
    connection.commit()

    return connection


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_time(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _optional_int(value: Any) -> Optional[int]:
    if value is None:
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _cutoff(days: int) -> datetime:
    return _now() - timedelta(days=days)


def _cleanup_expired(connection: sqlite3.Connection) -> None:
    retention_days = _retention_days()

    if retention_days > 0:
        connection.execute(
            "DELETE FROM usage_events WHERE created_at < ?",
            (_iso_time(_cutoff(retention_days)),),
        )


def record_usage(
    *,
    session_id: Optional[str],
    question: str,
    status: str,
    duration_ms: int,
    answer_length: Optional[int] = None,
    image_count: Optional[int] = None,
    model: Optional[str] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    error: Optional[str] = None,
) -> bool:
    """Record one /ask invocation. Analytics failures never break QA."""

    try:
        with _connect() as connection:
            _cleanup_expired(connection)

            connection.execute(
                """
                INSERT INTO usage_events (
                    created_at, session_id, question, status, duration_ms,
                    answer_length, image_count, model, prompt_tokens,
                    completion_tokens, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _iso_time(_now()),
                    (session_id or "").strip()[:128] or None,
                    str(question)[:MAX_QUESTION_LENGTH],
                    status,
                    max(0, int(duration_ms)),
                    _optional_int(answer_length),
                    _optional_int(image_count),
                    (model or "").strip()[:128] or None,
                    _optional_int(prompt_tokens),
                    _optional_int(completion_tokens),
                    (str(error)[:MAX_ERROR_LENGTH] if error else None),
                ),
            )

        return True
    except Exception as exc:
        print(f"使用记录写入失败：{exc}")
        return False


def _percentile_duration(
    connection: sqlite3.Connection,
    cutoff_time: str,
) -> Optional[int]:
    count = connection.execute(
        "SELECT COUNT(*) FROM usage_events WHERE created_at >= ?",
        (cutoff_time,),
    ).fetchone()[0]

    if count == 0:
        return None

    offset = max(0, math.ceil(count * 0.95) - 1)
    row = connection.execute(
        """
        SELECT duration_ms
        FROM usage_events
        WHERE created_at >= ?
        ORDER BY duration_ms
        LIMIT 1 OFFSET ?
        """,
        (cutoff_time, offset),
    ).fetchone()

    return int(row[0]) if row else None


def get_stats(days: int = 7) -> dict[str, Any]:
    days = min(max(1, int(days)), 365)
    cutoff_time = _iso_time(_cutoff(days))

    with _connect() as connection:
        _cleanup_expired(connection)
        totals = connection.execute(
            """
            SELECT
                COUNT(*) AS total_count,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END)
                    AS success_count,
                COUNT(DISTINCT session_id) AS active_sessions,
                AVG(duration_ms) AS avg_duration_ms
            FROM usage_events
            WHERE created_at >= ?
            """,
            (cutoff_time,),
        ).fetchone()

        daily = connection.execute(
            """
            SELECT
                substr(created_at, 1, 10) AS day,
                COUNT(*) AS total_count,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END)
                    AS success_count,
                AVG(duration_ms) AS avg_duration_ms
            FROM usage_events
            WHERE created_at >= ?
            GROUP BY substr(created_at, 1, 10)
            ORDER BY day ASC
            """,
            (cutoff_time,),
        ).fetchall()

        top_questions = connection.execute(
            """
            SELECT question, COUNT(*) AS count
            FROM usage_events
            WHERE created_at >= ?
            GROUP BY question
            ORDER BY count DESC, MAX(created_at) DESC
            LIMIT 10
            """,
            (cutoff_time,),
        ).fetchall()

        recent_errors = connection.execute(
            """
            SELECT id, created_at, session_id, question, duration_ms, error
            FROM usage_events
            WHERE created_at >= ? AND status = 'error'
            ORDER BY id DESC
            LIMIT 10
            """,
            (cutoff_time,),
        ).fetchall()

        p95_duration_ms = _percentile_duration(connection, cutoff_time)

    total_count = int(totals["total_count"] or 0)
    success_count = int(totals["success_count"] or 0)

    return {
        "days": days,
        "total_count": total_count,
        "success_count": success_count,
        "error_count": total_count - success_count,
        "success_rate": (
            round(success_count / total_count * 100, 2)
            if total_count
            else 0
        ),
        "active_sessions": int(totals["active_sessions"] or 0),
        "avg_duration_ms": (
            round(float(totals["avg_duration_ms"]))
            if totals["avg_duration_ms"] is not None
            else None
        ),
        "p95_duration_ms": p95_duration_ms,
        "daily": [dict(row) for row in daily],
        "top_questions": [dict(row) for row in top_questions],
        "recent_errors": [dict(row) for row in recent_errors],
    }


def get_events(limit: int = 100, offset: int = 0) -> dict[str, Any]:
    limit = min(max(1, int(limit)), 500)
    offset = max(0, int(offset))

    with _connect() as connection:
        _cleanup_expired(connection)
        total = connection.execute(
            "SELECT COUNT(*) FROM usage_events"
        ).fetchone()[0]
        events = connection.execute(
            """
            SELECT
                id, created_at, session_id, question, status, duration_ms,
                answer_length, image_count, model, prompt_tokens,
                completion_tokens, error
            FROM usage_events
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "items": [dict(row) for row in events],
    }
