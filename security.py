"""
security.py
===========
Authorization helpers and role-based decorators for handlers.

Three roles exist:
- **student**  : default; any whitelisted Telegram ID that is registered
                 in the `students` table AND has consented.
- **mentor**   : Telegram ID listed in `MENTOR_IDS` env var. Can view
                 and claim mentor requests.
- **admin**    : Telegram ID listed in `ADMIN_IDS` env var. Has all
                 mentor powers plus management commands.

Access model
------------
1. The bot is **NOT public**. Unknown Telegram IDs receive a short
   "access denied" message and are ignored.
2. Whitelisting happens via the `students` table (admin adds students
   with /add_student). Mentors/admins are whitelisted via env vars.
3. Even whitelisted students must complete the privacy consent flow
   before they can interact with the bot.

These decorators keep handler code clean — handler bodies never need to
repeat the auth check.
"""

from __future__ import annotations

import logging
from functools import wraps
from typing import Awaitable, Callable

from telegram import Update
from telegram.ext import ContextTypes

from config import CONFIG
import database as db
import messages as msg

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Core predicates
# --------------------------------------------------------------------------- #
def is_known_user(telegram_id: int) -> bool:
    """True if the user is staff (env-listed) OR a registered student."""
    if CONFIG.is_staff(telegram_id):
        return True
    return db.is_student_registered(telegram_id)


def is_consented(telegram_id: int) -> bool:
    """True if the user has accepted the privacy policy."""
    if CONFIG.is_staff(telegram_id):
        # Staff bypass consent (they are operators, not learners).
        return True
    student = db.get_student(telegram_id)
    return bool(student and student["is_consented"])


# --------------------------------------------------------------------------- #
# Decorators
# --------------------------------------------------------------------------- #
def known_user_only(
    func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable]
):
    """Reject any user not in the whitelist (staff env list + students table)."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user:
            return
        if not is_known_user(user.id):
            log.info("access denied: unknown user id=%s username=%s",
                     user.id, user.username)
            if update.effective_message:
                await update.effective_message.reply_text(msg.ACCESS_DENIED)
            return
        # Update last_active for known users (best-effort).
        try:
            if db.is_student_registered(user.id):
                db.touch_last_active(user.id)
        except Exception as exc:  # pragma: no cover
            log.warning("touch_last_active failed: %s", exc)
        return await func(update, context)

    return wrapper


def consent_required(
    func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable]
):
    """Reject any non-staff user that has not yet consented to the policy."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user:
            return
        if not is_consented(user.id):
            log.info("consent required: user id=%s", user.id)
            if update.effective_message:
                await update.effective_message.reply_text(msg.WELCOME)
            return
        return await func(update, context)

    return wrapper


def staff_only(
    func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable]
):
    """Restrict a handler to mentors + admins."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user or not CONFIG.is_staff(user.id):
            log.info("staff_only denied: id=%s", getattr(user, "id", None))
            if update.effective_message:
                await update.effective_message.reply_text(msg.NOT_AUTHORIZED)
            return
        return await func(update, context)

    return wrapper


def admin_only(
    func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable]
):
    """Restrict a handler to admins only."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not user or not CONFIG.is_admin(user.id):
            log.info("admin_only denied: id=%s", getattr(user, "id", None))
            if update.effective_message:
                await update.effective_message.reply_text(msg.NOT_AUTHORIZED)
            return
        return await func(update, context)

    return wrapper
