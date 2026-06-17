"""
roadmaps.py
===========
Per-bootcamp roadmap definitions.

Each bootcamp (frontend / backend / fullstack / ...) has its own ordered
list of stages. Students compete cross-bootcamp on `consistency_days`, but
their `roadmap_level` is interpreted relative to their own bootcamp's
roadmap.

To add a new bootcamp, just add a new entry to ROADMAPS — no other code
changes required.
"""

from __future__ import annotations

from typing import Dict, List


# Arabic labels are written in clear Fusha with Islamic-friendly tone.
ROADMAPS: Dict[str, List[Dict[str, str]]] = {
    "backend": [
        {
            "level": 1,
            "title": "أساسيات Git",
            "description": (
                "تعلّم أساسيات التحكم بالإصدارات: init, add, commit, push, pull, "
                "والفروع (branches) ودمجها (merge). الهدف أن تصبح قادرًا على "
                "رفع مشروعك إلى GitHub بإتقان."
            ),
        },
        {
            "level": 2,
            "title": "تصميم وإدارة قواعد البيانات MySQL",
            "description": (
                "أساسيات قواعد البيانات العلائقية: الجداول، المفاتيح، العلاقات، "
                "والاستعلامات (SELECT, JOIN, GROUP BY) مع التطبيق على MySQL."
            ),
        },
        {
            "level": 3,
            "title": "لغة PHP وأساسيات البرمجة الكائنية",
            "description": (
                "تعلّم PHP من الصفر، ثم انتقل إلى مبادئ OOP: الكلاسات، الوراثة، "
                "الواجهات، والاستثناءات. بناء تطبيق صغير يربط PHP بقاعدة البيانات."
            ),
        },
        {
            "level": 4,
            "title": "أساسيات إطار العمل Laravel 11",
            "description": (
                "بناء تطبيق متكامل باستخدام Laravel 11: التوجيه (Routing)، "
                "المتحكمات (Controllers)، التهجير (Migrations)، وEloquent ORM. "
                "هذا هو ورد التخرّج بإذن الله."
            ),
        },
    ],
    "frontend": [
        {
            "level": 1,
            "title": "HTML5 و CSS3",
            "description": (
                "هيكلة الصفحات بـHTML وتنسيقها بـCSS: Flexbox, Grid, "
                "والتصميم المتجاوب (Responsive)."
            ),
        },
        {
            "level": 2,
            "title": "JavaScript الأساسية",
            "description": (
                "المتغيرات، الدوال، التعامل مع DOM، الأحداث (Events)، "
                "والتخزين المحلي (localStorage)."
            ),
        },
        {
            "level": 3,
            "title": "إطار العمل React",
            "description": (
                "المكوّنات (Components)، الحالة (State)، الـProps، "
                "وhooks الأساسية: useState و useEffect."
            ),
        },
        {
            "level": 4,
            "title": "Next.js والتطبيقات المتكاملة",
            "description": (
                "بناء تطبيق حقيقي بـNext.js: الموجّه (App Router)، جلب البيانات، "
                "والنشر على Vercel."
            ),
        },
    ],
    "fullstack": [
        {
            "level": 1,
            "title": "أساسيات Git و HTML و CSS",
            "description": "بيئة العمل والتحكم بالإصدارات والهيكلة الأساسية للويب.",
        },
        {
            "level": 2,
            "title": "JavaScript و MySQL",
            "description": "البرمجة بـJavaScript من جهة العميل وقواعد البيانات العلائقية.",
        },
        {
            "level": 3,
            "title": "React و Laravel",
            "description": "بناء واجهة بـReact وخلفية بـLaravel مع ربطهما عبر API.",
        },
        {
            "level": 4,
            "title": "مشروع التخرّج المتكامل",
            "description": "نشر تطبيق متكامل (Frontend + Backend + DB) على خادم سحابي.",
        },
    ],
}


def get_stage(bootcamp: str, level: int) -> Dict[str, str] | None:
    """Return the stage dict for a given bootcamp/level, or None if out of range."""
    stages = ROADMAPS.get(bootcamp, [])
    for stage in stages:
        if stage["level"] == level:
            return stage
    return None


def is_bootcamp_supported(bootcamp: str) -> bool:
    return bootcamp in ROADMAPS


def list_bootcamps() -> List[str]:
    return list(ROADMAPS.keys())


def max_level(bootcamp: str) -> int:
    stages = ROADMAPS.get(bootcamp, [])
    return max((s["level"] for s in stages), default=1)


def is_graduated(bootcamp: str, level: int) -> bool:
    """True if the student has completed all roadmap stages."""
    return level > max_level(bootcamp)
