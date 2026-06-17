"""
handlers/admin.py
=================
Admin-only commands and button handlers.

Commands (Telegram command menu)
--------------------------------
/stats                          — quick statistics
/send_user <id> <msg>           — DM a single student
/broadcast <msg>                — mass-DM all consented students
/add_student <id> <name> <bc>   — whitelist a new student
/remind_late                    — push reminder to late students today
/set_bootcamp <id> <bc>         — change a student's bootcamp
/students                       — list all students
/leaderboard                    — top-10 by consistency

Button equivalents
------------------
The admin keyboard mirrors the most-used commands; long-form text
broadcasts and /send_user still flow through ConversationHandler.
"""

from __future__ import annotations

import logging
from typing import Optional

from telegram import Update
from telegram.ext import (
    CommandHandler,
    ConversationHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import CONFIG
import keyboards as kb
import messages as msg
import database as db
import roadmaps
from security import admin_only, staff_only

log = logging.getLogger(__name__)


# Conversation states
STATE_BROADCAST_TEXT = 1
STATE_SENDUSER_TEXT  = 2
STATE_ADD_STUDENT    = 3


# --------------------------------------------------------------------------- #
# 📊 /stats
# --------------------------------------------------------------------------- #
@admin_only
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    total = db.count_students()
    consented = db.count_consented_students()
    pending = db.count_pending_requests()
    bootcamps = db.students_by_bootcamp()
    progress = db.progress_distribution()
    await update.effective_message.reply_text(
        msg.stats_text(total, consented, pending, bootcamps, progress),
        parse_mode="Markdown",
    )


# --------------------------------------------------------------------------- #
# 📢 /broadcast (and button entry)
# --------------------------------------------------------------------------- #
@admin_only
async def broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Entry point for the broadcast conversation. Triggered by the
    '📢 إذاعة عامة' button OR by the /broadcast command without args."""
    # If /broadcast was called with text already, send immediately.
    if context.args:
        await _do_broadcast(update, context, " ".join(context.args))
        return ConversationHandler.END

    await update.effective_message.reply_text(
        msg.BROADCAST_PROMPT,
        reply_markup=kb.cancel_keyboard(),
        parse_mode="Markdown",
    )
    return STATE_BROADCAST_TEXT


async def broadcast_receive_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    text = (update.effective_message.text or "").strip()
    if not text:
        await update.effective_message.reply_text("النص فارغ. أعد المحاولة أو /cancel.")
        return STATE_BROADCAST_TEXT
    await _do_broadcast(update, context, text)
    return ConversationHandler.END


async def _do_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    """Send `text` to every consented student."""
    ids = db.consented_student_ids()
    await update.effective_message.reply_text(
        msg.BROADCAST_STARTED, reply_markup=kb.admin_keyboard()
    )

    sent = failed = 0
    for sid in ids:
        try:
            await context.bot.send_message(sid, text)
            sent += 1
        except Exception as exc:
            failed += 1
            log.info("broadcast: failed for id=%s: %s", sid, exc)

    await update.effective_message.reply_text(
        msg.BROADCAST_DONE.format(sent=sent, failed=failed)
    )


# --------------------------------------------------------------------------- #
# ✉️ /send_user <id> <message>  (or button-driven)
# --------------------------------------------------------------------------- #
@admin_only
async def send_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/send_user <telegram_id> <message>"""
    if not context.args or len(context.args) < 2:
        await update.effective_message.reply_text(
            "الاستخدام: `/send_user <telegram_id> <الرسالة>`",
            parse_mode="Markdown",
        )
        return
    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("معرّف تيليجرام غير صالح.")
        return
    text = " ".join(context.args[1:])
    await _send_to_user(update, context, target_id, text)


async def _send_to_user(
    update: Update, context: ContextTypes.DEFAULT_TYPE, target_id: int, text: str
) -> None:
    target = db.get_student(target_id)
    if not target:
        await update.effective_message.reply_text(
            f"لا يوجد طالب بالمعرّف {target_id}."
        )
        return
    try:
        await context.bot.send_message(
            target_id,
            f"📨 رسالة من إدارة مبادرة بُنيان:\n\n{text}",
        )
        await update.effective_message.reply_text(
            f"✅ تم إرسال الرسالة إلى {target['name']}."
        )
    except Exception as exc:
        await update.effective_message.reply_text(
            f"❌ فشل الإرسال إلى {target_id}: {exc}"
        )


# --------------------------------------------------------------------------- #
# ➕ /add_student <id> <name> <bootcamp>
# --------------------------------------------------------------------------- #
@admin_only
async def add_student_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/add_student <telegram_id> <name> <bootcamp>"""
    if not context.args or len(context.args) < 3:
        await update.effective_message.reply_text(
            "الاستخدام: `/add_student <telegram_id> <الاسم> <المسار>`\n"
            f"المسارات المتاحة: {', '.join(roadmaps.list_bootcamps())}",
            parse_mode="Markdown",
        )
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("معرّف تيليجرام غير صالح.")
        return

    bootcamp = context.args[-1].lower()
    if not roadmaps.is_bootcamp_supported(bootcamp):
        await update.effective_message.reply_text(
            f"المسار غير معروف. المتاح: {', '.join(roadmaps.list_bootcamps())}"
        )
        return

    name = " ".join(context.args[1:-1])
    if db.is_student_registered(target_id):
        await update.effective_message.reply_text(msg.STUDENT_EXISTS)
        return

    db.register_student(target_id, name, bootcamp)
    log.info("admin %s added student %s (%s, %s)",
             update.effective_user.id, target_id, name, bootcamp)
    await update.effective_message.reply_text(msg.STUDENT_ADDED)


# --------------------------------------------------------------------------- #
# ➕ Add student via conversation (button entry)
# --------------------------------------------------------------------------- #
@admin_only
async def add_student_conv_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.effective_message.reply_text(
        msg.ADD_STUDENT_PROMPT,
        reply_markup=kb.cancel_keyboard(),
        parse_mode="Markdown",
    )
    return STATE_ADD_STUDENT


async def add_student_conv_receive(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    text = (update.effective_message.text or "").strip()
    parts = text.split()
    if len(parts) < 3:
        await update.effective_message.reply_text(msg.STUDENT_ADDED_FORMAT_ERROR)
        return STATE_ADD_STUDENT

    try:
        target_id = int(parts[0])
    except ValueError:
        await update.effective_message.reply_text(msg.STUDENT_ADDED_FORMAT_ERROR)
        return STATE_ADD_STUDENT

    bootcamp = parts[-1].lower()
    if not roadmaps.is_bootcamp_supported(bootcamp):
        await update.effective_message.reply_text(
            f"المسار غير معروف. المتاح: {', '.join(roadmaps.list_bootcamps())}"
        )
        return STATE_ADD_STUDENT

    name = " ".join(parts[1:-1])
    if db.is_student_registered(target_id):
        await update.effective_message.reply_text(
            msg.STUDENT_EXISTS, reply_markup=kb.admin_keyboard()
        )
        return ConversationHandler.END

    db.register_student(target_id, name, bootcamp)
    await update.effective_message.reply_text(
        msg.STUDENT_ADDED, reply_markup=kb.admin_keyboard()
    )
    return ConversationHandler.END


# --------------------------------------------------------------------------- #
# ⏰ /remind_late (button + command)
# --------------------------------------------------------------------------- #
@admin_only
async def remind_late(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.late_students_today()
    if not rows:
        await update.effective_message.reply_text(msg.REMINDER_NONE)
        return

    sent = 0
    for r in rows:
        try:
            await context.bot.send_message(r["telegram_id"], msg.REMINDER_LATE)
            sent += 1
        except Exception as exc:
            log.info("remind_late: failed for id=%s: %s", r["telegram_id"], exc)

    await update.effective_message.reply_text(
        msg.REMINDER_SENT.format(n=sent),
        reply_markup=kb.admin_keyboard(),
    )


# --------------------------------------------------------------------------- #
# /set_bootcamp <id> <bc>  — change a student's bootcamp (resets progress)
# --------------------------------------------------------------------------- #
@admin_only
async def set_bootcamp_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "الاستخدام: `/set_bootcamp <telegram_id> <المسار>`",
            parse_mode="Markdown",
        )
        return
    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("معرّف غير صالح.")
        return
    bootcamp = context.args[1].lower()
    if not roadmaps.is_bootcamp_supported(bootcamp):
        await update.effective_message.reply_text(
            f"المسار غير معروف. المتاح: {', '.join(roadmaps.list_bootcamps())}"
        )
        return
    if not db.get_student(target_id):
        await update.effective_message.reply_text("الطالب غير موجود.")
        return

    db.set_bootcamp(target_id, bootcamp)
    db.reset_progress(target_id)
    await update.effective_message.reply_text(
        f"✅ تم تغيير مسار الطالب {target_id} إلى {bootcamp} "
        f"وإعادة ضبط تقدّمه."
    )


# --------------------------------------------------------------------------- #
# /students (admin overview)
# --------------------------------------------------------------------------- #
@admin_only
async def students_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.list_students(limit=100)
    if not rows:
        await update.effective_message.reply_text("لا يوجد طلاب مسجّلون.")
        return
    lines = [f"👥 **الطلاب المسجّلون** ({len(rows)})", ""]
    for r in rows:
        consented = "✅" if r["is_consented"] else "⏳"
        lines.append(
            f"{consented} {r['name']} — `{r['telegram_id']}` "
            f"[{r['bootcamp']} · مستوى {r['roadmap_level']} · {r['consistency_days']} يوم]"
        )
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# /leaderboard
# --------------------------------------------------------------------------- #
@admin_only
async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.leaderboard(top_n=10)
    await update.effective_message.reply_text(
        msg.leaderboard_text(rows), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# Button-text router for admin keyboard
# --------------------------------------------------------------------------- #
@admin_only
async def route_admin_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.effective_message.text or "").strip()
    if text == kb.BTN_STATS:
        await cmd_stats(update, context)
    elif text == kb.BTN_BROADCAST:
        await broadcast_start(update, context)
    elif text == kb.BTN_REMIND_LATE:
        await remind_late(update, context)
    elif text == kb.BTN_ADD_STUDENT:
        await add_student_conv_start(update, context)
    elif text == kb.BTN_LEADERBOARD:
        await leaderboard_command(update, context)
    elif text == kb.BTN_PENDING_REQS:
        # Reuse mentor's pending-requests view.
        from .mentor import pending_requests
        await pending_requests(update, context)
    elif text == kb.BTN_MANAGE:
        await students_command(update, context)


# --------------------------------------------------------------------------- #
# Cancel fallback (must be defined BEFORE the ConversationHandlers below
# so they can reference it at module-import time).
# --------------------------------------------------------------------------- #
async def _cancel_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Fallback cancel that restores the admin keyboard."""
    await update.effective_message.reply_text(
        msg.OPERATION_CANCELLED,
        reply_markup=kb.admin_keyboard(),
    )
    return ConversationHandler.END


# --------------------------------------------------------------------------- #
# Conversation handlers
# --------------------------------------------------------------------------- #
broadcast_conversation = ConversationHandler(
    entry_points=[
        CommandHandler("broadcast", broadcast_start),
        MessageHandler(filters.TEXT & filters.Regex(f"^{kb.BTN_BROADCAST}$"), broadcast_start),
    ],
    states={
        STATE_BROADCAST_TEXT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_receive_text),
        ],
    },
    fallbacks=[CommandHandler("cancel", _cancel_admin)],
    name="broadcast_conversation",
    allow_reentry=True,
)


add_student_conversation = ConversationHandler(
    entry_points=[
        CommandHandler("add_student", add_student_command),  # one-shot form
        MessageHandler(filters.TEXT & filters.Regex(f"^{kb.BTN_ADD_STUDENT}$"),
                       add_student_conv_start),
    ],
    states={
        STATE_ADD_STUDENT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, add_student_conv_receive),
        ],
    },
    fallbacks=[CommandHandler("cancel", _cancel_admin)],
    name="add_student_conversation",
    allow_reentry=True,
)
