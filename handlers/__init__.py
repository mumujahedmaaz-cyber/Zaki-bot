"""
handlers package
================
Telegram handlers grouped by role:

- onboarding : /start, consent flow, /menu, /help, /cancel
- student    : focus session, anti-laziness, roadmap, complete task,
               mentor request, leaderboard, my progress
- mentor     : pending requests list, claim/resolve inline buttons
- admin      : /stats, /broadcast, /send_user, /add_student, /remind_late,
               /set_bootcamp, plus button-driven equivalents
"""

from . import onboarding, student, mentor, admin, common  # noqa: F401

__all__ = ["onboarding", "student", "mentor", "admin", "common"]
