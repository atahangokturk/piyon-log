"""
Piyon Log - günlük: geçmiş, bugün ve gelecek tek görünümde.

Bir tarih aralığının her günü için tek bir kayıt hazırlar: kayıt özeti
(süre, odak, en çok proje), yapay zekâ özeti, günlük yazısı (kullanıcının
ağzından, bkz. ai.write_diary), kullanıcının notu ve Piyon
Planner'da o güne tarihlenmiş görevler; Planner'a tam izinle bağlıysa
o günün odak (pomodoro), alışkanlık ve para özeti. Aralık geleceğe uzanabilir:
gelecek günlerde kayıt olmaz ama görev ve plan notu olur. Panelin
"Günlük" sayfası (sütunlar / hafta / ay görünümleri) bu veriyle çizilir.

Veritabanına dokunan her şey db.py'de, Planner'a dokunan her şey
planner.py / planner_life.py'dedir; burası sadece birleştirir.
"""

import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import db
import planner
import planner_bridge
import planner_life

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
    # Planner'a iki istek: aynı anda gitsin
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks_job = pool.submit(planner.safe_tasks_between, start, end)
        extras_job = pool.submit(planner_life.day_extras, start, end)
        tasks, planner_error = tasks_job.result()
        extras = extras_job.result()

    tasks_by_day: dict[str, list] = {}
    raw_tasks_by_day: dict[str, list] = {}
    for t in tasks:
        tasks_by_day.setdefault(t["due_date"], []).append(planner.brief(t))
        raw_tasks_by_day.setdefault(t["due_date"], []).append(t)

    # Kaydı ve görevi olan günler için görev başına gerçekleşen çalışma süresini eşle
    project_names = None
    for d, day_tasks in tasks_by_day.items():
        if d > today or not day_tasks:
            continue
        ov = overviews.get(d) or {}
        if not ov.get("session_count"):
            continue
        if project_names is None:
            project_names = sorted(
                {planner._normalize(r["project"]) for r in db.get_project_keywords() if r.get("project")}
            )
        session_index = planner_bridge._prepare_session_index(db.get_sessions_for_day(d))
        raw_list = raw_tasks_by_day.get(d) or []
        for brief_item, raw_item in zip(day_tasks, raw_list):
            brief_item["worked_seconds"] = planner_bridge.match_task_seconds(raw_item, session_index, project_names)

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
                **(extras["days"].get(d) or {"focus": None, "habits": [], "money": None}),
            }
        )
        current += timedelta(days=1)

    return {
        "start": start,
        "end": end,
        "today": today,
        "days": days,
        "summaries": _range_summaries(first, last),
        "planner": _planner_state(planner_error, extras),
    }


def _planner_state(error: str | None, extras: dict) -> dict:
    cfg = planner.load_config()
    state = {
        "connected": cfg.configured,
        "error": error,
        "full_access": cfg.full_access,
        "needs_reconnect": cfg.configured and not cfg.full_access,
        "extras_error": extras.get("error"),
        "active_focus": extras.get("active_focus"),
        "columns": [],
    }
    if cfg.configured and not error:
        try:
            state["columns"] = planner.columns()
        except planner.PlannerError:
            pass
    return state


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
