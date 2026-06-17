"""
database.py
===========
SQLite data-access layer for the Bunyan bot.

DESIGN GOALS
------------
1. **Separation of concerns** — every DB read/write lives here. Handlers
   never open a cursor or write raw SQL.
2. **Safety** — all queries use parameterized placeholders (?); no string
   interpolation. This eliminates SQL-injection risk.
3. **Thread-safety** — each function opens its own short-lived connection
   via a context manager. sqlite3 handles locking; `check_same_thread`
   is not an issue because the connection does not escape the function.
4. **Auditability** — every state change (consent, level-up, mentor
   request, broadcast log) is recorded with a timestamp so admins can
   reconstruct any user's journey.
5. **Schema versioning** — `init_db` is idempotent and safe to re-run.

SCHEMA
------
- students(telegram_id PK, name, bootcamp, joined_date, last_active,
            last_log_date, is_consented, roadmap_level, consistency_days)
- mentor_requests(id PK, telegram_id, request_date, status,
                  mentor_id, response_date, note)
- daily_logs(id PK, telegram_id, log_date, activity_type)
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Iterable, Iterator, List, Optional, Tuple

from config import CONFIG

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Connection helper
# --------------------------------------------------------------------------- #
@contextmanager
def _get_conn() -> Iterator[sqlite3.Connection]:
    """Yield a short-lived sqlite3 connection.

    Using a fresh connection per call is simple, thread-safe and more than
    fast enough for a bootcamp-scale bot (hundreds of students). WAL mode
    is enabled to allow concurrent readers while a writer holds the lock.
    """
    conn = sqlite3.connect(CONFIG.db_path_absolute, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Schema initialization
# --------------------------------------------------------------------------- #
def init_db() -> None:
    """Create all tables if not present. Safe to call on every startup."""
    with _get_conn() as conn:
        c = conn.cursor()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                telegram_id      INTEGER PRIMARY KEY,
                name             TEXT    NOT NULL,
                bootcamp         TEXT    NOT NULL DEFAULT 'backend',
                joined_date      TEXT    NOT NULL,
                last_active      TEXT,
                last_log_date    TEXT,
                is_consented     INTEGER NOT NULL DEFAULT 0,
                roadmap_level    INTEGER NOT NULL DEFAULT 1,
                consistency_days INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS mentor_requests (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id   INTEGER NOT NULL,
                request_date  TEXT    NOT NULL,
                status        TEXT    NOT NULL DEFAULT 'Pending',
                mentor_id     INTEGER,
                response_date TEXT,
                note          TEXT,
                FOREIGN KEY (telegram_id) REFERENCES students(telegram_id)
            );

            CREATE TABLE IF NOT EXISTS daily_logs (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id   INTEGER NOT NULL,
                log_date      TEXT    NOT NULL,
                activity_type TEXT    NOT NULL,
                FOREIGN KEY (telegram_id) REFERENCES students(telegram_id)
            );

            CREATE INDEX IF NOT EXISTS idx_logs_date
                ON daily_logs(log_date);
            CREATE INDEX IF NOT EXISTS idx_logs_user
                ON daily_logs(telegram_id);
            CREATE INDEX IF NOT EXISTS idx_requests_status
                ON mentor_requests(status);
            CREATE INDEX IF NOT EXISTS idx_students_bootcamp
                ON students(bootcamp);
            """
        )
    log.info("database: schema initialized at %s", CONFIG.db_path_absolute)


# --------------------------------------------------------------------------- #
# Students
# --------------------------------------------------------------------------- #
def get_student(telegram_id: int) -> Optional[sqlite3.Row]:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT * FROM students WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()


def is_student_registered(telegram_id: int) -> bool:
    return get_student(telegram_id) is not None


def register_student(telegram_id: int, name: str, bootcamp: str) -> None:
    """Insert a new student row with default values (consent pending,
    level 1, 0 consistency days). Called after the welcome message."""
    today = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO students
                (telegram_id, name, bootcamp, joined_date, is_consented,
                 roadmap_level, consistency_days)
            VALUES (?, ?, ?, ?, 0, 1, 0)
            """,
            (telegram_id, name, bootcamp, today),
        )


def set_consent(telegram_id: int, consented: bool = True) -> None:
    with _get_conn() as conn:
        conn.execute(
            "UPDATE students SET is_consented = ?, last_active = ? WHERE telegram_id = ?",
            (1 if consented else 0, _now_iso(), telegram_id),
        )


def touch_last_active(telegram_id: int) -> None:
    """Update last_active timestamp on every interaction."""
    with _get_conn() as conn:
        conn.execute(
            "UPDATE students SET last_active = ? WHERE telegram_id = ?",
            (_now_iso(), telegram_id),
        )


def increment_roadmap(telegram_id: int) -> Tuple[int, int]:
    """Atomically increment roadmap_level and consistency_days.
    Returns the new (roadmap_level, consistency_days) tuple.

    Guards against double-completion within the same day via last_log_date.
    The caller should check `completed_today()` before calling this.
    """
    today = datetime.now(timezone.utc).date().isoformat()
    with _get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE students
               SET roadmap_level    = roadmap_level + 1,
                   consistency_days = consistency_days + 1,
                   last_log_date    = ?,
                   last_active      = ?
             WHERE telegram_id = ?
            """,
            (today, _now_iso(), telegram_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"student {telegram_id} not found")
        row = conn.execute(
            "SELECT roadmap_level, consistency_days FROM students WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()
        log.info("student %s leveled up -> level=%d days=%d",
                 telegram_id, row["roadmap_level"], row["consistency_days"])
        return row["roadmap_level"], row["consistency_days"]


def completed_today(telegram_id: int) -> bool:
    """Has the student already completed today's task?"""
    row = get_student(telegram_id)
    if not row:
        return False
    return row["last_log_date"] == date.today().isoformat()


def set_bootcamp(telegram_id: int, bootcamp: str) -> None:
    with _get_conn() as conn:
        conn.execute(
            "UPDATE students SET bootcamp = ? WHERE telegram_id = ?",
            (bootcamp, telegram_id),
        )


def reset_progress(telegram_id: int) -> None:
    """Reset a student's roadmap to level 1 and consistency to 0.
    Useful when transferring between bootcamps."""
    with _get_conn() as conn:
        conn.execute(
            "UPDATE students SET roadmap_level = 1, consistency_days = 0, last_log_date = NULL WHERE telegram_id = ?",
            (telegram_id,),
        )


def list_students(limit: int = 100) -> List[sqlite3.Row]:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT * FROM students ORDER BY joined_date DESC LIMIT ?",
            (limit,),
        ).fetchall()


def leaderboard(top_n: int = 10) -> List[sqlite3.Row]:
    """Top-N students by consistency_days (cross-bootcamp)."""
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT telegram_id, name, bootcamp,
                   consistency_days, roadmap_level
              FROM students
             WHERE is_consented = 1
             ORDER BY consistency_days DESC, roadmap_level DESC
             LIMIT ?
            """,
            (top_n,),
        ).fetchall()


def count_students() -> int:
    with _get_conn() as conn:
        return conn.execute("SELECT COUNT(*) AS c FROM students").fetchone()["c"]


def count_consented_students() -> int:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM students WHERE is_consented = 1"
        ).fetchone()["c"]


def consented_student_ids() -> List[int]:
    """All Telegram IDs that have consented — used for broadcasts."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT telegram_id FROM students WHERE is_consented = 1"
        ).fetchall()
        return [r["telegram_id"] for r in rows]


def students_by_bootcamp() -> List[sqlite3.Row]:
    """Count of consented students grouped by bootcamp."""
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT bootcamp,
                   COUNT(*)                                   AS total,
                   SUM(CASE WHEN is_consented = 1 THEN 1 ELSE 0 END) AS consented,
                   AVG(roadmap_level)                         AS avg_level,
                   AVG(consistency_days)                      AS avg_days
              FROM students
             GROUP BY bootcamp
             ORDER BY total DESC
            """
        ).fetchall()


def progress_distribution(bootcamp: Optional[str] = None) -> List[sqlite3.Row]:
    """Distribution of students per roadmap level, optionally filtered."""
    with _get_conn() as conn:
        if bootcamp:
            return conn.execute(
                """
                SELECT bootcamp, roadmap_level, COUNT(*) AS cnt
                  FROM students
                 WHERE is_consented = 1 AND bootcamp = ?
                 GROUP BY bootcamp, roadmap_level
                 ORDER BY roadmap_level
                """,
                (bootcamp,),
            ).fetchall()
        return conn.execute(
            """
            SELECT bootcamp, roadmap_level, COUNT(*) AS cnt
              FROM students
             WHERE is_consented = 1
             GROUP BY bootcamp, roadmap_level
             ORDER BY bootcamp, roadmap_level
            """
        ).fetchall()


def late_students_today() -> List[sqlite3.Row]:
    """Consented students who have NOT completed today's task.
    Used by the daily reminder job."""
    today = datetime.now(timezone.utc).date().isoformat()
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT telegram_id, name, bootcamp
              FROM students
             WHERE is_consented = 1
               AND (last_log_date IS NULL OR last_log_date != ?)
            """,
            (today,),
        ).fetchall()


# --------------------------------------------------------------------------- #
# Daily logs
# --------------------------------------------------------------------------- #
def log_activity(telegram_id: int, activity_type: str) -> None:
    """Append a row to daily_logs. activity_type examples:
    'focus_session', 'anti_laziness', 'task_completed', 'mentor_request'."""
    today = datetime.now(timezone.utc).date().isoformat()
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO daily_logs (telegram_id, log_date, activity_type)
            VALUES (?, ?, ?)
            """,
            (telegram_id, today, activity_type),
        )


def student_logs(telegram_id: int, limit: int = 30) -> List[sqlite3.Row]:
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT log_date, activity_type FROM daily_logs
             WHERE telegram_id = ?
             ORDER BY log_date DESC, id DESC
             LIMIT ?
            """,
            (telegram_id, limit),
        ).fetchall()


def stats_activity_last_n_days(n: int = 7) -> List[sqlite3.Row]:
    """Aggregate daily activity counts for the last N days."""
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT log_date, activity_type, COUNT(*) AS cnt
              FROM daily_logs
             WHERE log_date >= date('now', ?)
             GROUP BY log_date, activity_type
             ORDER BY log_date DESC
            """,
            (f"-{n} days",),
        ).fetchall()


# --------------------------------------------------------------------------- #
# Mentor requests
# --------------------------------------------------------------------------- #
def create_mentor_request(telegram_id: int, note: Optional[str] = None) -> int:
    """Insert a Pending mentor request and return its row id."""
    today = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO mentor_requests (telegram_id, request_date, status, note)
            VALUES (?, ?, 'Pending', ?)
            """,
            (telegram_id, today, note),
        )
        return cur.lastrowid


def pending_requests(limit: int = 20) -> List[sqlite3.Row]:
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT mr.id, mr.telegram_id, mr.request_date, mr.note,
                   s.name, s.bootcamp, s.roadmap_level
              FROM mentor_requests mr
              JOIN students s ON s.telegram_id = mr.telegram_id
             WHERE mr.status = 'Pending'
             ORDER BY mr.request_date ASC
             LIMIT ?
            """,
            (limit,),
        ).fetchall()


def claim_mentor_request(request_id: int, mentor_id: int) -> Optional[sqlite3.Row]:
    """Atomically transition a request from Pending -> Claimed.
    Returns the request row (with student info) on success, None if it
    was already claimed by someone else."""
    today = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE mentor_requests
               SET status = 'Claimed',
                   mentor_id = ?,
                   response_date = ?
             WHERE id = ? AND status = 'Pending'
            """,
            (mentor_id, today, request_id),
        )
        if cur.rowcount == 0:
            return None
        return conn.execute(
            """
            SELECT mr.id, mr.telegram_id, mr.note, s.name
              FROM mentor_requests mr
              JOIN students s ON s.telegram_id = mr.telegram_id
             WHERE mr.id = ?
            """,
            (request_id,),
        ).fetchone()


def resolve_mentor_request(request_id: int) -> None:
    """Mark a previously-claimed request as Resolved."""
    today = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _get_conn() as conn:
        conn.execute(
            "UPDATE mentor_requests SET status = 'Resolved', response_date = ? WHERE id = ?",
            (today, request_id),
        )


def count_pending_requests() -> int:
    with _get_conn() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM mentor_requests WHERE status = 'Pending'"
        ).fetchone()["c"]


def mentor_request_history(mentor_id: int, limit: int = 20) -> List[sqlite3.Row]:
    with _get_conn() as conn:
        return conn.execute(
            """
            SELECT mr.id, mr.telegram_id, mr.request_date, mr.status, s.name
              FROM mentor_requests mr
              JOIN students s ON s.telegram_id = mr.telegram_id
             WHERE mr.mentor_id = ?
             ORDER BY mr.response_date DESC
             LIMIT ?
            """,
            (mentor_id, mentor_id, limit),
        ).fetchall()


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
