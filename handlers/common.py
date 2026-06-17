"""
handlers/common.py
==================
Shared handlers: fallback, cancel, unknown text, /menu refresh.

These run after role-specific handlers; they ensure the user always gets
a sensible response and a way back to the main menu.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from config import CONFIG
from keyboards import role_keyboard_for, BTN_CANCEL
import messages as msg
from security import known_user_only, is_consented
import database as db

log = logging.getLogger(__name__)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Clear any conversation state and return to the main menu."""
    if context.user_data:
        context.user_data.clear()

    user = update.effective_user
    if user and db.is_student_registered(user.id):
        # Reset reply keyboard to role-appropriate one.
        await update.effective_message.reply_text(
            msg.OPERATION_CANCELLED,
            reply_markup=role_keyboard_for(user.id, CONFIG),
        )
    else:
        await update.effective_message.reply_text(msg.OPERATION_CANCELLED)
    return -1  # ConversationHandler.END (constant value)


@known_user_only
async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Re-display the role-appropriate main keyboard."""
    user = update.effective_user
    await update.effective_message.reply_text(
        "🏠 القائمة الرئيسية:",
        reply_markup=role_keyboard_for(user.id, CONFIG),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/help — show the help text. Available to all known users."""
    user = update.effective_user
    if not user:
        return
    # Help is available even before consent so users can read about the bot.
    await update.effective_message.reply_text(msg.HELP_TEXT, parse_mode="Markdown")


async def unknown_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Catch-all for text that doesn't match any menu button."""
    user = update.effective_user
    if not user:
        return
    # Don't pester staff with "I don't understand" when they type free text.
    from security import is_known_user
    if not is_known_user(user.id):
        await update.effective_message.reply_text(msg.ACCESS_DENIED)
        return
    await update.effective_message.reply_text(msg.UNKNOWN_ACTION)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/something_we_dont_know -> short reply."""
    user = update.effective_user
    if not user:
        return
    from security import is_known_user
    if not is_known_user(user.id):
        await update.effective_message.reply_text(msg.ACCESS_DENIED)
        return
    await update.effective_message.reply_text(msg.UNKNOWN_ACTION)
