"""
bot.py
======
Entry point for the Bunyan Telegram bot.

Wires together:
  - Application builder (long-polling)
  - Database schema initialization
  - All command & message handlers (onboarding / student / mentor / admin)
  - Per-role bot-command menus (set_my_commands per scope)
  - Daily reminder job

Run:
    python bot.py

Logs go to stdout. In production, wrap with a process manager
(systemd / pm2 / docker-compose) for auto-restart.
"""

from __future__ import annotations

import logging
import sys
import re

from telegram import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    Update,
)
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)

from config import CONFIG
import database as db
import messages as msg
import keyboards as kb
from handlers import onboarding, student, mentor, admin, common
from jobs import schedule_jobs
from security import is_known_user

# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
logging.basicConfig(
    level=getattr(logging, CONFIG.log_level, logging.INFO),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bunyan")


# --------------------------------------------------------------------------- #
# Per-role command menus (what users see in the Telegram "/" command list)
# --------------------------------------------------------------------------- #
STUDENT_COMMANDS = [
    BotCommand("start",        "بدء / التسجيل"),
    BotCommand("menu",         "عرض القائمة الرئيسية"),
    BotCommand("help",         "المساعدة"),
    BotCommand("cancel",       "إلغاء العملية الحالية"),
    BotCommand("myprogress",   "تقدّمي"),
    BotCommand("leaderboard",  "لوحة الصدارة"),
]

MENTOR_COMMANDS = STUDENT_COMMANDS + [
    BotCommand("pending",      "الطلبات المعلّقة"),
    BotCommand("students",     "قائمة الطلاب"),
]

ADMIN_COMMANDS = MENTOR_COMMANDS + [
    BotCommand("stats",         "إحصائيات المبادرة"),
    BotCommand("broadcast",     "إذاعة لجميع الطلاب"),
    BotCommand("send_user",     "إرسال رسالة لطالب"),
    BotCommand("add_student",   "إضافة طالب جديد"),
    BotCommand("remind_late",   "تذكير المتأخرين اليوم"),
    BotCommand("set_bootcamp",  "تغيير مسار طالب"),
]


async def _post_init(application: Application) -> None:
    """Runs after Application.initialize() — register per-scope command menus."""
    # Default menu (visible to all private chats).
    await application.bot.set_my_commands(
        STUDENT_COMMANDS, scope=BotCommandScopeAllPrivateChats()
    )
    # Per-admin menu: only admins see admin commands.
    for admin_id in CONFIG.admin_ids:
        try:
            await application.bot.set_my_commands(
                ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id)
            )
        except Exception as exc:
            log.warning("could not set admin menu for %s: %s", admin_id, exc)
    # Per-mentor menu.
    for mentor_id in CONFIG.mentor_ids:
        try:
            await application.bot.set_my_commands(
                MENTOR_COMMANDS, scope=BotCommandScopeChat(chat_id=mentor_id)
            )
        except Exception as exc:
            log.warning("could not set mentor menu for %s: %s", mentor_id, exc)

    log.info("bot menus registered (student=%d, mentor_extra=%d, admin_extra=%d)",
             len(STUDENT_COMMANDS),
             len(MENTOR_COMMANDS) - len(STUDENT_COMMANDS),
             len(ADMIN_COMMANDS) - len(MENTOR_COMMANDS))


# --------------------------------------------------------------------------- #
# Shared /leaderboard command (works for students + staff)
# --------------------------------------------------------------------------- #
async def _leaderboard_cmd(update: Update, context) -> None:
    user = update.effective_user
    if not user or not is_known_user(user.id):
        await update.effective_message.reply_text("🚫 لا تملك صلاحية الوصول.")
        return
    rows = db.leaderboard(top_n=10)
    await update.effective_message.reply_text(
        msg.leaderboard_text(rows), parse_mode="Markdown"
    )


# --------------------------------------------------------------------------- #
# Application factory
# --------------------------------------------------------------------------- #
def build_application() -> Application:
    """Construct the Telegram Application with all handlers wired up."""
    # Ensure DB schema exists before accepting messages.
    db.init_db()

    app = (
        ApplicationBuilder()
        .token(CONFIG.bot_token)
        .post_init(_post_init)
        .build()
    )

    # ------------------------------------------------------------------ #
    # 1. Conversations (registered first — they own their entry points)
    # ------------------------------------------------------------------ #
    app.add_handler(onboarding.consent_conversation)
    app.add_handler(admin.broadcast_conversation)
    app.add_handler(admin.add_student_conversation)

    # ------------------------------------------------------------------ #
    # 2. Plain commands
    # ------------------------------------------------------------------ #
    app.add_handler(CommandHandler("menu",         common.menu_command))
    app.add_handler(CommandHandler("help",         common.help_command))
    app.add_handler(CommandHandler("cancel",       common.cancel))
    app.add_handler(CommandHandler("myprogress",   student.my_progress))
    app.add_handler(CommandHandler("leaderboard",  _leaderboard_cmd))

    # Staff / admin commands
    app.add_handler(CommandHandler("stats",        admin.cmd_stats))
    app.add_handler(CommandHandler("send_user",    admin.send_user_command))
    app.add_handler(CommandHandler("add_student",  admin.add_student_command))
    app.add_handler(CommandHandler("remind_late",  admin.remind_late))
    app.add_handler(CommandHandler("set_bootcamp", admin.set_bootcamp_command))
    app.add_handler(CommandHandler("students",     admin.students_command))
    app.add_handler(CommandHandler("pending",      mentor.pending_requests))

    # ------------------------------------------------------------------ #
    # 3. Inline-button callbacks (claim / resolve mentor requests)
    # ------------------------------------------------------------------ #
    app.add_handler(CallbackQueryHandler(mentor.on_claim_request,   pattern=r"^claim:"))
    app.add_handler(CallbackQueryHandler(mentor.on_resolve_request, pattern=r"^resolve:"))

    # ------------------------------------------------------------------ #
    # 4. Text button routers (role-based, exact-match by label)
    #
    # Order matters: admin → mentor → student. A shared label like
    # BTN_LEADERBOARD is handled by whichever router matches first; we
    # intentionally allow admins to also trigger the admin router for it.
    # ------------------------------------------------------------------ #
    admin_btn_filter = filters.Regex(
        f"^({re.escape(kb.BTN_STATS)}|{re.escape(kb.BTN_BROADCAST)}|{re.escape(kb.BTN_REMIND_LATE)}|"
        f"{re.escape(kb.BTN_ADD_STUDENT)}|{re.escape(kb.BTN_LEADERBOARD)}|{re.escape(kb.BTN_PENDING_REQS)}|"
        f"{re.escape(kb.BTN_MANAGE)})$"
    )
    app.add_handler(MessageHandler(filters.TEXT & admin_btn_filter,
                                   admin.route_admin_button))

    mentor_btn_filter = filters.Regex(
        f"^({re.escape(kb.BTN_PENDING_REQS)}|{re.escape(kb.BTN_MY_REQUESTS)}|{re.escape(kb.BTN_STUDENTS_LIST)})$"
    )
    app.add_handler(MessageHandler(filters.TEXT & mentor_btn_filter,
                                   mentor.route_mentor_button))

    student_btn_filter = filters.Regex(
        f"^({re.escape(kb.BTN_FOCUS)}|{re.escape(kb.BTN_ANTI_LAZINESS)}|{re.escape(kb.BTN_ROADMAP)}|"
        f"{re.escape(kb.BTN_COMPLETE)}|{re.escape(kb.BTN_MENTOR_REQ)}|{re.escape(kb.BTN_LEADERBOARD)}|"
        f"{re.escape(kb.BTN_MY_PROGRESS)})$"
    )
    app.add_handler(MessageHandler(filters.TEXT & student_btn_filter,
                                   student.route_student_button))

    # ------------------------------------------------------------------ #
    # 5. Shared Buttons & Fallbacks (must be LAST)
    # ------------------------------------------------------------------ #
    # توجيه أزرار المساعدة والقائمة الرئيسية المفقودة
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(kb.BTN_HELP)}$"), common.help_command))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{re.escape(kb.BTN_MENU)}$"), common.menu_command))

    app.add_handler(MessageHandler(filters.COMMAND, common.unknown_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,
                                   common.unknown_text))    # ------------------------------------------------------------------ #
    # 6. Scheduled jobs (daily late-student reminder)
    # ------------------------------------------------------------------ #
    schedule_jobs(app)

    return app


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def main() -> None:
    log.info("=== Bunyan bot starting ===")
    log.info("admins=%s mentors=%s db=%s",
             CONFIG.admin_ids, CONFIG.mentor_ids, CONFIG.db_path_absolute)

    app = build_application()
    log.info("starting long-polling loop... press Ctrl-C to stop.")
    app.run_polling(allowed_updates=None)


if __name__ == "__main__":
    main()
