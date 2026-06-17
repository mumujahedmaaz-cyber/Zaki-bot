"""
handlers/student.py
===================
Student-facing button handlers.

Each button in the student keyboard maps to one async function here.
All functions are guarded by:
  - known_user_only  : non-whitelisted users are rejected
  - consent_required : non-consented students are redirected to /start

Activity logging: every interaction is recorded in `daily_logs` so
admins can see engagement trends.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from config import CONFIG
import keyboards as kb
import messages as msg
import database as db
import roadmaps
from security import known_user_only, consent_required

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# ⏳ Focus session
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def focus_session(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db.log_activity(user.id, "focus_session")
    await update.effective_message.reply_text(
        msg.FOCUS_SESSION, parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# 🛡️ Anti-laziness supplication
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def anti_laziness(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db.log_activity(user.id, "anti_laziness")
    await update.effective_message.reply_text(
        msg.ANTI_LAZINESS, parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# 📖 Roadmap (current stage)
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def show_roadmap(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    student = db.get_student(user.id)
    if not student:
        await update.effective_message.reply_text(msg.STUDENT_NOT_FOUND)
        return

    bootcamp = student["bootcamp"]
    level = student["roadmap_level"]

    if roadmaps.is_graduated(bootcamp, level):
        await update.effective_message.reply_text(msg.GRADUATED, parse_mode="Markdown")
        return

    stage = roadmaps.get_stage(bootcamp, level)
    if not stage:
        await update.effective_message.reply_text(
            "تعذّر العثور على بيانات المسار. تواصل مع الإدارة."
        )
        return

    await update.effective_message.reply_text(
        msg.roadmap_message(bootcamp, level, stage["title"], stage["description"]),
        parse_mode="Markdown",
    )


# --------------------------------------------------------------------------- #
# ✅ Complete today's task
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def complete_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user

    # 1. جلب بيانات الطالب للتحقق من مساره ومستواه
    student = db.get_student(user.id)
    if not student:
        await update.effective_message.reply_text(msg.STUDENT_NOT_FOUND)
        return

    bootcamp = student["bootcamp"]
    current_level = student["roadmap_level"]

    # 2. التحقق مما إذا كان الطالب قد تخرج بالفعل سابقاً
    if roadmaps.is_graduated(bootcamp, current_level):
        await update.effective_message.reply_text(msg.GRADUATED, parse_mode="Markdown")
        return

    # 3. منع الإنجاز المزدوج في نفس اليوم
    if db.completed_today(user.id):
        await update.effective_message.reply_text(msg.TASK_ALREADY_DONE)
        return

    # 4. زيادة المستوى وتسجيل النشاط
    new_level, new_days = db.increment_roadmap(user.id)
    db.log_activity(user.id, "task_completed")

    # 5. التحقق مما إذا كانت هذه الزيادة تعني تخرج الطالب اليوم
    if roadmaps.is_graduated(bootcamp, new_level):
        await update.effective_message.reply_text(msg.GRADUATED, parse_mode="Markdown")
        return

    # 6. إذا لم يتخرج، أرسل رسالة النجاح الطبيعية
    await update.effective_message.reply_text(
        msg.TASK_COMPLETED + f"\n\n📊 مستواك الجديد: {new_level} | أيام الانتظام: {new_days}",
        parse_mode="Markdown",
    )
# --------------------------------------------------------------------------- #
# 📞 Mentor request
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def mentor_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    student = db.get_student(user.id)
    if not student:
        await update.effective_message.reply_text(msg.STUDENT_NOT_FOUND)
        return

    request_id = db.create_mentor_request(user.id)
    db.log_activity(user.id, "mentor_request")

    # Acknowledge to the student.
    await update.effective_message.reply_text(
        msg.MENTOR_REQUEST_LOGGED, parse_mode="Markdown"
    )

    # Notify all mentors (and admins as fallback) with an inline claim button.
    notify_text = msg.MENTOR_REQUEST_NOTIFY.format(
        name=student["name"],
        telegram_id=user.id,
        bootcamp=student["bootcamp"],
        level=student["roadmap_level"],
    )
    markup = kb.claim_request_keyboard(request_id)

    staff_ids = set(CONFIG.mentor_ids) | set(CONFIG.admin_ids)

    # Also send to the optional audit chat (a channel/group) if configured.
    if CONFIG.audit_chat_id:
        try:
            await context.bot.send_message(
                CONFIG.audit_chat_id, notify_text,
                parse_mode="Markdown", reply_markup=markup,
            )
        except Exception as exc:  # pragma: no cover
            log.warning("audit chat send failed: %s", exc)

    # DM each staff member privately.
    sent = 0
    for sid in staff_ids:
        try:
            await context.bot.send_message(
                sid, notify_text, parse_mode="Markdown", reply_markup=markup
            )
            sent += 1
        except Exception as exc:
            log.info("could not notify staff id=%s: %s", sid, exc)

    log.info("mentor request %s created by %s, notified %d staff",
             request_id, user.id, sent)


# --------------------------------------------------------------------------- #
# 🏆 Leaderboard
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.leaderboard(top_n=10)
    await update.effective_message.reply_text(
        msg.leaderboard_text(rows), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# 📊 My progress
# --------------------------------------------------------------------------- #
@known_user_only
@consent_required
async def my_progress(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    s = db.get_student(user.id)
    if not s:
        await update.effective_message.reply_text(msg.STUDENT_NOT_FOUND)
        return
    await update.effective_message.reply_text(
        msg.my_progress_text(
            name=s["name"],
            bootcamp=s["bootcamp"],
            level=s["roadmap_level"],
            days=s["consistency_days"],
            joined=s["joined_date"],
            last_log=s["last_log_date"],
        ),
        parse_mode="Markdown",
    )


# --------------------------------------------------------------------------- #
# Button-text router (single MessageHandler entry point)
# --------------------------------------------------------------------------- #
async def route_student_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Dispatch text-button presses to the right handler.

    Using a single dispatcher keeps the Application registration simple
    and gives us one place to log button clicks.
    """
    text = (update.effective_message.text or "").strip()

    mapping = {
        kb.BTN_FOCUS:         focus_session,
        kb.BTN_ANTI_LAZINESS: anti_laziness,
        kb.BTN_ROADMAP:       show_roadmap,
        kb.BTN_COMPLETE:      complete_task,
        kb.BTN_MENTOR_REQ:    mentor_request,
        kb.BTN_LEADERBOARD:   leaderboard,
        kb.BTN_MY_PROGRESS:   my_progress,
    }

    handler = mapping.get(text)
    if handler:
        await handler(update, context)
        # common.unknown_text won't run because we returned here.
