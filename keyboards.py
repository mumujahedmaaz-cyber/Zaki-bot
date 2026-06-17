"""
keyboards.py
===========
ReplyKeyboardMarkup definitions for each role.

Each role sees a different menu. Buttons are written in Arabic and map
1:1 to handler text-triggers (case-insensitive matching in handlers).
"""

from __future__ import annotations

from telegram import ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup

# Button labels (Arabic) — keep these in sync with the handlers' matching logic.
# --------------------------------------------------------------------------- #
BTN_FOCUS          = "⏳ جلسة اغتنام (تركيز)"
BTN_ANTI_LAZINESS  = "🛡️ استعاذة من الكسل (إحباط)"
BTN_ROADMAP        = "📖 ورد التعلم (مساري)"
BTN_COMPLETE       = "✅ إتمام ورد اليوم"
BTN_MENTOR_REQ     = "📞 طلب توجيه من مرشد"
BTN_LEADERBOARD    = "🏆 لوحة الصدارة"
BTN_MY_PROGRESS    = "📊 تقدّمي"
BTN_HELP           = "ℹ️ مساعدة"

# Mentor-only
BTN_PENDING_REQS   = "📩 الطلبات المعلّقة"
BTN_MY_REQUESTS    = "📋 طلباتي المغلقة"
BTN_STUDENTS_LIST  = "👥 قائمة الطلاب"

# Admin-only
BTN_STATS          = "📊 الإحصائيات"
BTN_BROADCAST      = "📢 إذاعة عامة"
BTN_REMIND_LATE    = "⏰ تذكير المتأخرين"
BTN_ADD_STUDENT    = "➕ إضافة طالب"
BTN_MANAGE         = "👥 إدارة الطلاب"

# Shared
BTN_MENU           = "🏠 القائمة الرئيسية"
BTN_CANCEL         = "❌ إلغاء"


# --------------------------------------------------------------------------- #
# ReplyKeyboardMarkup per role
# --------------------------------------------------------------------------- #
def student_keyboard() -> ReplyKeyboardMarkup:
    """Two-column keyboard for student role."""
    return ReplyKeyboardMarkup(
        [
            [BTN_FOCUS,         BTN_ANTI_LAZINESS],
            [BTN_ROADMAP,       BTN_COMPLETE],
            [BTN_MENTOR_REQ,    BTN_LEADERBOARD],
            [BTN_MY_PROGRESS,   BTN_HELP],
        ],
        resize_keyboard=True,
        is_persistent=False,
    )


def mentor_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for mentors. Mentors are also students-in-progress
    if they happen to be enrolled; here we expose only mentor actions.
    They can always reach student actions via /menu."""
    return ReplyKeyboardMarkup(
        [
            [BTN_PENDING_REQS,  BTN_MY_REQUESTS],
            [BTN_STUDENTS_LIST, BTN_LEADERBOARD],
            [BTN_HELP,          BTN_MENU],
        ],
        resize_keyboard=True,
        is_persistent=False,
    )


def admin_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [BTN_STATS,         BTN_BROADCAST],
            [BTN_LEADERBOARD,   BTN_REMIND_LATE],
            [BTN_PENDING_REQS,  BTN_ADD_STUDENT],
            [BTN_MANAGE,        BTN_HELP],
        ],
        resize_keyboard=True,
        is_persistent=False,
    )


def consent_keyboard() -> ReplyKeyboardMarkup:
    """Single-button keyboard for privacy-consent flow."""
    return ReplyKeyboardMarkup(
        [["✅ موافق ومتفهم"]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[BTN_CANCEL]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# --------------------------------------------------------------------------- #
# Inline keyboards (actionable messages)
# --------------------------------------------------------------------------- #
def claim_request_keyboard(request_id: int) -> InlineKeyboardMarkup:
    """Inline button a mentor taps to claim a mentor request."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✋ تولّي الطلب", callback_data=f"claim:{request_id}")]]
    )


def resolve_request_keyboard(request_id: int) -> InlineKeyboardMarkup:
    """Inline button a mentor taps to mark their claimed request as resolved."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✔️ إغلاق الطلب", callback_data=f"resolve:{request_id}")]]
    )


def role_keyboard_for(telegram_id: int, config) -> ReplyKeyboardMarkup:
    """Convenience: pick the right keyboard based on the user's role."""
    if config.is_admin(telegram_id):
        return admin_keyboard()
    if config.is_mentor(telegram_id):
        return mentor_keyboard()
    return student_keyboard()
