"""
config.py
=========
Centralized configuration loader for the Bunyan bot.

All sensitive values are read from environment variables (loaded via
python-dotenv from a local `.env` file that is git-ignored). The bot will
refuse to start if mandatory variables are missing, which prevents accidental
deployment with placeholder values.

Security notes
--------------
- BOT_TOKEN, ADMIN_IDS, MENTOR_IDS are NEVER hard-coded.
- The .env file must never be committed (see .gitignore).
- Only ADMIN_IDS / MENTOR_IDS members can access privileged endpoints;
  the whitelist (which Telegram IDs may use the bot at all) lives in the
  `students` table and is managed at runtime via /add_student.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

# Load .env (no-op if file is missing — env vars may already be set in prod)
load_dotenv()


def _parse_id_list(raw: str) -> List[int]:
    """Parse a comma-separated list of Telegram IDs into a list of ints.

    Empty / malformed entries are silently skipped so a misconfigured env
    file cannot crash startup. We log a warning for each invalid token.
    """
    ids: List[int] = []
    for token in (raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            ids.append(int(token))
        except ValueError:
            logging.warning("config: ignoring non-integer Telegram ID %r", token)
    return ids


def _require(name: str) -> str:
    """Read a mandatory env var or raise a clear configuration error."""
    value = os.getenv(name)
    if not value or value.startswith("replace_me"):
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            f"Copy .env.example to .env and fill in real values."
        )
    return value


@dataclass(frozen=True)
class Config:
    """Immutable runtime configuration shared across the application."""

    bot_token: str
    admin_ids: List[int] = field(default_factory=list)
    mentor_ids: List[int] = field(default_factory=list)
    db_path: str = "data/bunyan.db"
    log_level: str = "INFO"
    reminder_time: str = "21:00"
    reminder_timezone: str = "Asia/Damascus"
    audit_chat_id: Optional[int] = None
    default_bootcamp: str = "backend"

    # ---- Role predicates -------------------------------------------------
    def is_admin(self, telegram_id: int) -> bool:
        return telegram_id in self.admin_ids

    def is_mentor(self, telegram_id: int) -> bool:
        return telegram_id in self.mentor_ids

    def is_staff(self, telegram_id: int) -> bool:
        """Admins are implicitly mentors too (they see requests as well)."""
        return self.is_admin(telegram_id) or self.is_mentor(telegram_id)

    # ---- DB helper -------------------------------------------------------
    @property
    def db_path_absolute(self) -> str:
        """Return the DB path resolved against the project root, ensuring
        the parent directory exists."""
        path = Path(self.db_path)
        if not path.is_absolute():
            path = Path(__file__).resolve().parent / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return str(path)


def load_config() -> Config:
    """Build and validate the runtime Config from environment variables."""
    audit_raw = os.getenv("AUDIT_CHAT_ID", "").strip()
    audit_chat_id = int(audit_raw) if audit_raw.lstrip("-").isdigit() else None

    cfg = Config(
        bot_token=_require("BOT_TOKEN"),
        admin_ids=_parse_id_list(os.getenv("ADMIN_IDS", "")),
        mentor_ids=_parse_id_list(os.getenv("MENTOR_IDS", "")),
        db_path=os.getenv("DB_PATH", "data/bunyan.db"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        reminder_time=os.getenv("REMINDER_TIME", "21:00"),
        reminder_timezone=os.getenv("REMINDER_TIMEZONE", "Asia/Damascus"),
        audit_chat_id=audit_chat_id,
        default_bootcamp=os.getenv("DEFAULT_BOOTCAMP", "backend"),
    )

    if not cfg.admin_ids:
        logging.warning(
            "config: ADMIN_IDS is empty — no one will be able to use "
            "admin commands. Add at least one Telegram ID to ADMIN_IDS."
        )

    return cfg


# Module-level singleton used by handlers via `from config import CONFIG`.
CONFIG: Config = load_config()
