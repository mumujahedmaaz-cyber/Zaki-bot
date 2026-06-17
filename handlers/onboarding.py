"""
handlers/onboarding.py
======================
/start command + privacy-consent flow.

Flow
----
1. /start
   - If user is staff (admin/mentor env-listed) → show staff menu.
   - If user is already a consented student → show student menu.
   - If user is a registered-but-unconsented student → request consent.
   - If user is unknown (not in whitelist) → access denied.
2. After consent (button "✅ موافق ومتفهم"), the student is marked
   consented and the student keyboard is shown.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import CommandHandler, MessageHandler, ContextTypes, ConversationHandler, filters

from config import CONFIG
from keyboards import (
    consent_keyboard,
    role_keyboard_for,
)
import messages as msg
import database as db
from security import is_known_user

log = logging.getLogger(__name__)

# Conversation states
STATE_AWAIT_CONSENT = 1


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """/start — entry point. Routes the user based on their status."""
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    # 1) Unknown user -> access denied (bot is private).
    if not is_known_user(user.id):
        log.info("start: access denied for id=%s", user.id)
        await update.effective_message.reply_text(msg.ACCESS_DENIED)
        return ConversationHandler.END

    # 2) Staff (mentor/admin) -> show staff keyboard directly.
    if CONFIG.is_staff(user.id):
        await update.effective_message.reply_text(
            f"السلام عليكم ورحمة الله 🌿\nأهلاً بك في لوحة المرشد/الإدارة. "
            f"اختر من القائمة:",
            reply_markup=role_keyboard_for(user.id, CONFIG),
        )
        return ConversationHandler.END

    # 3) Registered student.
    student = db.get_student(user.id)
    if student:
        if student["is_consented"]:
            await update.effective_message.reply_text(
                msg.ALREADY_REGISTERED,
                reply_markup=role_keyboard_for(user.id, CONFIG),
            )
            return ConversationHandler.END
        # Registered but not consented -> ask for consent again.
        await update.effective_message.reply_text(
            msg.WELCOME, reply_markup=consent_keyboard(), parse_mode="Markdown"
        )
        return STATE_AWAIT_CONSENT

    # 4) Should not happen because is_known_user returned True above,
    #    but be defensive — never expose functionality to non-students.
    await update.effective_message.reply_text(msg.ACCESS_DENIED)
    return ConversationHandler.END


async def receive_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Handle the '✅ موافق ومتفهم' button click."""
    user = update.effective_user
    if not user:
        return ConversationHandler.END

    text = (update.effective_message.text or "").strip()
    if "موافق" not in text:
        # User typed something else -> ask again.
        await update.effective_message.reply_text(
            "يرجى الضغط على زر «✅ موافق ومتفهم» للمتابعة.",
            reply_markup=consent_keyboard(),
        )
        return STATE_AWAIT_CONSENT

    db.set_consent(user.id, True)
    log.info("student %s consented", user.id)

    await update.effective_message.reply_text(
        msg.CONSENT_RECEIVED,
        reply_markup=role_keyboard_for(user.id, CONFIG),
        parse_mode="Markdown",
    )
    return ConversationHandler.END


async def cancel_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Let user cancel the consent flow (they won't be able to use the bot)."""
    await update.effective_message.reply_text(
        "تم الإلغاء. لن تتمكن من استخدام البوت قبل الموافقة على سياسة الخصوصية."
    )
    return ConversationHandler.END


# --------------------------------------------------------------------------- #
# Conversation handler wiring
# --------------------------------------------------------------------------- #
consent_conversation = ConversationHandler(
    entry_points=[CommandHandler("start", start)],
    states={
        STATE_AWAIT_CONSENT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_consent),
        ],
    },
    fallbacks=[CommandHandler("cancel", cancel_consent)],
    allow_reentry=True,
    name="consent_conversation",
)
