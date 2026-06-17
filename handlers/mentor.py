"""
handlers/mentor.py
==================
Mentor-facing handlers:

- 📩 الطلبات المعلّقة : list all pending mentor requests with inline
                       "claim" buttons.
- 📋 طلباتي المغلقة  : show mentor's recent claimed/resolved requests.
- 👥 قائمة الطلاب    : quick list of consented students (name + id + bootcamp).
- callback_query "claim:<id>"   : mentor claims a pending request.
- callback_query "resolve:<id>" : mentor closes their claimed request.

Mentors are implicitly any user in MENTOR_IDS or ADMIN_IDS.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from config import CONFIG
import keyboards as kb
import messages as msg
import database as db
from security import staff_only

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# 📩 Pending requests list
# --------------------------------------------------------------------------- #
@staff_only
async def pending_requests(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.pending_requests(limit=20)
    if not rows:
        await update.effective_message.reply_text(msg.NO_PENDING_REQUESTS)
        return

    # Send each request as its own message with a "claim" inline button,
    # so the markup is unambiguous.
    for r in rows:
        text = (
            f"📩 **طلب توجيه #{r['id']}**\n\n"
            f"الطالب: {r['name']}\n"
            f"المعرّف: `{r['telegram_id']}`\n"
            f"المسار: {r['bootcamp']} — مستوى {r['roadmap_level']}\n"
            f"التاريخ: {r['request_date']}\n"
        )
        if r["note"]:
            text += f"\nملاحظة: {r['note']}"
        await update.effective_message.reply_text(
            text,
            parse_mode="Markdown",
            reply_markup=kb.claim_request_keyboard(r["id"]),
        )


# --------------------------------------------------------------------------- #
# Inline button: claim request
# --------------------------------------------------------------------------- #
async def on_claim_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Callback fired when a mentor taps '✋ تولّي الطلب'."""
    query = update.callback_query
    await query.answer()

    user = query.from_user
    if not CONFIG.is_staff(user.id):
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(msg.NOT_AUTHORIZED)
        return

    try:
        request_id = int(query.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await query.message.reply_text("بيانات الطلب غير صالحة.")
        return

    claimed = db.claim_mentor_request(request_id, user.id)
    if not claimed:
        await query.message.reply_text(msg.MENTOR_REQUEST_CLAIMED_BY_OTHER)
        return

    # Edit the original message to show it's been claimed, and offer a
    # "resolve" button.
    await query.edit_message_text(
        f"✅ تم تولّي الطلب #{request_id} من قِبل {user.full_name}.\n\n"
        f"الطالب: {claimed['name']}\n"
        f"المعرّف: `{claimed['telegram_id']}`\n\n"
        f"تواصل معه مباشرة، ثم أغلق الطلب عند الانتهاء.",
        parse_mode="Markdown",
        reply_markup=kb.resolve_request_keyboard(request_id),
    )

    # Inform the student that a mentor picked up their request.
    try:
        await context.bot.send_message(
            claimed["telegram_id"],
            f"📞 تولّى أحد المرشدين طلبك. سيتم التواصل معك قريبًا بإذن الله.",
        )
    except Exception as exc:
        log.info("could not notify student %s: %s", claimed["telegram_id"], exc)


# --------------------------------------------------------------------------- #
# Inline button: resolve request
# --------------------------------------------------------------------------- #
async def on_resolve_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Callback fired when a mentor taps '✔️ إغلاق الطلب'."""
    query = update.callback_query
    await query.answer()

    user = query.from_user
    if not CONFIG.is_staff(user.id):
        await query.message.reply_text(msg.NOT_AUTHORIZED)
        return

    try:
        request_id = int(query.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await query.message.reply_text("بيانات الطلب غير صالحة.")
        return

    db.resolve_mentor_request(request_id)
    await query.edit_message_text(
        f"✔️ تم إغلاق الطلب #{request_id}. {msg.MENTOR_REQUEST_CLOSED}"
    )


# --------------------------------------------------------------------------- #
# 📋 Mentor's claimed history
# --------------------------------------------------------------------------- #
@staff_only
async def my_requests(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    rows = db.mentor_request_history(user.id, limit=20)
    if not rows:
        await update.effective_message.reply_text(
            "لم تتولَّ أي طلب بعد. اضغط «📩 الطلبات المعلّقة» لعرض المتاح."
        )
        return

    lines = ["📋 **طلباتك السابقة**", ""]
    for r in rows:
        lines.append(
            f"#{r['id']} — {r['name']} ({r['telegram_id']}) "
            f"[{r['status']}] — {r['request_date']}"
        )
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# 👥 Quick students list (mentor view)
# --------------------------------------------------------------------------- #
@staff_only
async def students_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.list_students(limit=50)
    if not rows:
        await update.effective_message.reply_text("لا يوجد طلاب مسجّلون بعد.")
        return

    lines = ["👥 **قائمة الطلاب** (آخر 50)", ""]
    for r in rows:
        lines.append(
            f"• {r['name']} — `{r['telegram_id']}` "
            f"[{r['bootcamp']} · مستوى {r['roadmap_level']} · {r['consistency_days']} يوم]"
        )
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# Button-text router for mentor keyboard buttons
# --------------------------------------------------------------------------- #
async def route_mentor_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.effective_message.text or "").strip()
    mapping = {
        kb.BTN_PENDING_REQS:  pending_requests,
        kb.BTN_MY_REQUESTS:   my_requests,
        kb.BTN_STUDENTS_LIST: students_list,
        # Shared
        kb.BTN_LEADERBOARD:   _leaderboard_shared,
    }
    handler = mapping.get(text)
    if handler:
        await handler(update, context)


async def _leaderboard_shared(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.leaderboard(top_n=10)
    await update.effective_message.reply_text(
        msg.leaderboard_text(rows), parse_mode="Markdown"
    )
