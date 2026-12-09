"""
Piyon Log - günlük: geçmiş, bugün ve gelecek tek görünümde.

Bir tarih aralığının her günü için tek bir kayıt hazırlar: kayıt özeti
(süre, odak, en çok proje), yapay zekâ özeti, günlük yazısı (kullanıcının
ağzından, bkz. ai.write_diary), kullanıcının notu ve Piyon
Planner'da o güne tarihlenmiş görevler. Aralık geleceğe uzanabilir:
gelecek günlerde kayıt olmaz ama görev ve plan notu olur. Panelin
"Günlük" sayfası (sütunlar / hafta / ay görünümleri) bu veriyle çizilir.

Veritabanına dokunan her şey db.py'de, Planner'a dokunan her şey
planner.py'dedir; burası sadece birleştirir.
"""

import calendar
from datetime import date, datetime, timedelta

import db
import planner

MAX_RANGE_DAYS = 62


def range_view(start: str, end: str) -> dict:
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first:
        first, last = last, first
    if (last - first).days > MAX_RANGE_DAYS:
        raise ValueError("Aralık çok uzun.")
    start, end = first.isoformat(), last.isoformat()
    today = date.today().isoformat()

    overviews = db.get_day_overviews(start, end)
    reports = db.get_ai_reports_between(start, end, "day")
    diaries = db.get_ai_reports_between(start, end, "diary")
    notes = db.get_notes_between(start, end)
    tasks, planner_error = planner.safe_tasks_between(start, end)

    tasks_by_day: dict[str, list] = {}
    for t in tasks:
        tasks_by_day.setdefault(t["due_date"], []).append(t)

    days = []
    current = first
    while current <= last:
        d = current.isoformat()
        overview = overviews.get(d) or {}
        note = notes.get(d)
        days.append(
            {
                "date": d,
                "is_future": d > today,
                "is_today": d == today,
                "total_seconds": overview.get("total_seconds", 0),
                "session_count": overview.get("session_count", 0),
                "focus_seconds": overview.get("focus_seconds", 0),
                "top_project": overview.get("top_project"),
                "ai": reports.get(d),
                "diary": diaries.get(d),
                "note": note["content"] if note and note["content"].strip() else None,
                "tasks": tasks_by_day.get(d, []),
            }
        )
        current += timedelta(days=1)

    return {
        "start": start,
        "end": end,
        "today": today,
        "days": days,
        "summaries": _range_summaries(first, last),
        "planner": {"connected": planner.is_configured(), "error": planner_error},
    }


def _range_summaries(first: date, last: date) -> dict:
    """Aralığa değen haftaların (pazar gününe kayıtlı) ve ayların özetleri."""
    week_end = last + timedelta(days=6 - last.weekday())
    month_end = last.replace(day=calendar.monthrange(last.year, last.month)[1])
    return {
        "week": db.get_ai_reports_between(first.isoformat(), week_end.isoformat(), "week"),
        "month": db.get_ai_reports_between(first.isoformat(), month_end.isoformat(), "month"),
    }


def save_note(date_str: str, content: str):
    date.fromisoformat(date_str)  # geçersiz tarihte ValueError
    db.save_note(date_str, content, datetime.now().isoformat(timespec="seconds"))
