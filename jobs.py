"""
jobs.py
=======
Scheduled background jobs (run by python-telegram-bot's JobQueue, which
is backed by APScheduler under the hood).

Currently scheduled:
- daily_late_reminder : every day at REMINDER_TIME (default 21:00 local),
                        DMs every consented student who has not yet
                        completed today's task with a gentle reminder.

Admins can also trigger the same logic on demand via /remind_late.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from config import CONFIG
import messages as msg
import database as db

log = logging.getLogger(__name__)


async def daily_late_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    """JobQueue callback — runs every day at REMINDER_TIME."""
    late = db.late_students_today()
    if not late:
        log.info("daily_late_reminder: no late students today.")
        return

    log.info("daily_late_reminder: %d late students", len(late))
    sent = 0
    for r in late:
        try:
            await context.bot.send_message(r["telegram_id"], msg.REMINDER_LATE)
            sent += 1
        except Exception as exc:
            log.info("daily_late_reminder: failed id=%s: %s", r["telegram_id"], exc)
    log.info("daily_late_reminder: sent=%d/%d", sent, len(late))


def schedule_jobs(application) -> None:
    """Register the daily reminder job with the Application's JobQueue."""
    jq = application.job_queue
    if jq is None:
        log.warning("JobQueue is not available — install 'python-telegram-bot[ext]'.")
        return

    try:
        from datetime import time
        hh, mm = CONFIG.reminder_time.split(":")
        t = time(hour=int(hh), minute=int(mm))
    except Exception as exc:
        log.error("invalid REMINDER_TIME %r: %s — falling back to 21:00",
                  CONFIG.reminder_time, exc)
        from datetime import time
        t = time(hour=21, minute=0)

    jq.run_daily(
        daily_late_reminder,
        time=t,
        name="daily_late_reminder",
    )
    log.info("scheduled daily_late_reminder at %s %s",
             CONFIG.reminder_time, CONFIG.reminder_timezone)
