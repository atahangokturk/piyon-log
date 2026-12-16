"""
Piyon Log - yapay zekâya verilecek bağlamın hazırlanması.

Kayıtları (oturumlar), notları, kayıtlı özetleri ve Piyon Planner
görevlerini modelin okuyabileceği kısa, düz metne çevirir. Modele NE
gittiği tek bu dosyada görülsün diye tüm "bağlam" kodu buradadır.

Gizlilik: `include_text` False ise klavye metinleri ve kullanıcının notları
bağlama girmez (bkz. ai_client.AiConfig.include_text). Günlük yazısının
bağlamı ise yalnızca kullanıcının seçtiği kaynaklardaki metni içerir
(bkz. message_sources.py); include_text'e bakmaz.
"""

import calendar
from datetime import date, datetime, timedelta

import db
import message_sources
import planner
from digest import compute_focus, format_saat, format_sure

GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

# Modele gönderilen zaman çizelgesinin üst sınırı (satır). Çok uzun bir
# günde en uzun bloklar tutulur, sonra yeniden saat sırasına dizilir.
MAX_TIMELINE_LINES = 180
MIN_BLOCK_S = 60
MERGE_GAP_S = 120
MAX_TEXT_CHARS = 300
MAX_NOTE_CHARS = 2000
# Günlük yazısı: kullanıcının o gün kendi yazdıkları (seçili kaynaklardan).
MAX_WRITING_CHARS = 12000
MAX_WRITING_BLOCK_CHARS = 2000
MAX_DIARY_SUMMARY_CHARS = 2500

# Yerel (CPU) modellerde bağlamın çok büyüyüp dakikalarca kilitlenmemesi
# için daha kompakt üst sınırlar (compact=True iken kullanılır).
LOCAL_MAX_TIMELINE_LINES = 50
LOCAL_MAX_TEXT_CHARS = 150
LOCAL_MAX_NOTE_CHARS = 1000
LOCAL_MAX_WRITING_CHARS = 4500
LOCAL_MAX_WRITING_BLOCK_CHARS = 800
LOCAL_MAX_DIARY_SUMMARY_CHARS = 1200


def weekday_name(date_str: str) -> str:
    return GUN_ADLARI[date.fromisoformat(date_str).weekday()]


# --- oturumlar ---


def merge_blocks(sessions: list) -> list:
    """Aynı uygulama + aynı başlıkta, araları kısa ardışık oturumları birleştirir."""
    blocks = []
    for s in sessions:
        last = blocks[-1] if blocks else None
        if (
            last
            and last["app"] == s.get("app")
            and last["title"] == (s.get("title") or "")
            and (datetime.fromisoformat(s["start_ts"]) - datetime.fromisoformat(last["end_ts"])).total_seconds()
            <= MERGE_GAP_S
        ):
            last["end_ts"] = s["end_ts"]
            last["duration_s"] += s["duration_s"]
            last["project"] = last["project"] or s.get("project")
            last["url"] = last["url"] or s.get("url")
            if s.get("text"):
                last["texts"].append(s["text"].strip())
            continue
        blocks.append(
            {
                "app": s.get("app"),
                "title": s.get("title") or "",
                "project": s.get("project"),
                "url": s.get("url"),
                "start_ts": s["start_ts"],
                "end_ts": s["end_ts"],
                "duration_s": s["duration_s"],
                "texts": [s["text"].strip()] if s.get("text") else [],
            }
        )
    return blocks


def _totals_line(totals: dict, limit: int = 8) -> str:
    items = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return ", ".join(f"{name} {format_sure(sec)}" for name, sec in items) or "—"


def _domain_totals(sessions: list) -> dict:
    totals: dict[str, int] = {}
    for s in sessions:
        d = message_sources.domain(s.get("url"))
        if d:
            totals[d] = totals.get(d, 0) + s["duration_s"]
    return totals


def _block_line(b: dict, include_text: bool, max_text_chars: int = MAX_TEXT_CHARS) -> str:
    project = f" [{b['project']}]" if b["project"] else ""
    url = f" <{b['url']}>" if b["url"] else ""
    line = (
        f"- {format_saat(b['start_ts'])}–{format_saat(b['end_ts'])} ({format_sure(b['duration_s'])}) "
        f"{b['app'] or 'bilinmeyen'}{project}: {b['title']}{url}"
    )
    if include_text and b["texts"]:
        text = " / ".join(t for t in b["texts"] if t).replace("\n", " ")
        if text:
            line += f'\n  yazılan: "{text[:max_text_chars]}"'
    return line


def _day_header(date_str: str, sessions: list) -> str:
    focus = compute_focus(sessions)
    total = sum(s["duration_s"] for s in sessions)
    return (
        f"{date_str} ({weekday_name(date_str)}): toplam {format_sure(total)}, "
        f"{len(sessions)} oturum, odak skoru %{focus['focus_ratio']}, "
        f"derin çalışma {format_sure(focus['deep_work_seconds'])} ({focus['deep_work_count']} blok)"
    )


# --- notlar, özetler, planner ---


def _note_lines(date_str: str, include_text: bool, max_note_chars: int = MAX_NOTE_CHARS) -> list[str]:
    if not include_text:
        return []
    note = db.get_note(date_str)
    if not note or not note["content"].strip():
        return []
    return ["", "Kullanıcının o gün için kendi notu:", note["content"].strip()[:max_note_chars]]


def _first_section(markdown: str, max_chars: int = 600) -> str:
    """Kayıtlı bir özetin ilk bölümü (genelde '## Özet' altı)."""
    body = []
    for line in markdown.strip().splitlines():
        if line.startswith("#"):
            if body:
                break
            continue
        if line.strip():
            body.append(line.strip())
    return " ".join(body)[:max_chars]


def planner_lines(start: str, end: str, title: str) -> list[str]:
    """Piyon Planner'da bu aralığa tarihlenmiş görevler (bağlı değilse boş)."""
    tasks, error = planner.safe_tasks_between(start, end)
    if error:
        return ["", f"{title}: (Piyon Planner'a ulaşılamadı)"]
    if not tasks:
        return []
    return ["", f"{title}:", *(f"- {planner.task_line(t)}" for t in tasks)]


def recent_summaries(end_date: str, days: int) -> list[str]:
    """Son N günün kayıtlı özetlerinin ilk bölümleri (sohbet ve plan için)."""
    end = date.fromisoformat(end_date)
    start = (end - timedelta(days=days - 1)).isoformat()
    reports = db.get_ai_reports_between(start, end.isoformat(), "day")
    return [f"- {d} ({weekday_name(d)}): {_first_section(r['content'])}" for d, r in sorted(reports.items())]


# --- gün / hafta / ay bağlamı ---


def build_day_context(date_str: str, include_text: bool, *, compact: bool = False) -> str:
    sessions = db.get_sessions_for_day(date_str)
    if not sessions:
        return ""

    max_lines = LOCAL_MAX_TIMELINE_LINES if compact else MAX_TIMELINE_LINES
    max_text = LOCAL_MAX_TEXT_CHARS if compact else MAX_TEXT_CHARS
    max_note = LOCAL_MAX_NOTE_CHARS if compact else MAX_NOTE_CHARS

    blocks = [b for b in merge_blocks(sessions) if b["duration_s"] >= MIN_BLOCK_S]
    if len(blocks) > max_lines:
        longest = sorted(blocks, key=lambda b: b["duration_s"], reverse=True)[:max_lines]
        blocks = sorted(longest, key=lambda b: b["start_ts"])

    lines = [
        f"Gün: {_day_header(date_str, sessions)}",
        f"Projeler: {_totals_line(db.get_project_totals(date_str))}",
        f"Uygulamalar: {_totals_line(db.get_app_totals(date_str))}",
        f"Siteler: {_totals_line(_domain_totals(sessions))}",
        "",
        f"Zaman çizelgesi (birleştirilmiş, {MIN_BLOCK_S // 60} dakikadan kısa bloklar hariç):",
        *(_block_line(b, include_text, max_text) for b in blocks),
    ]
    lines += planner_lines(date_str, date_str, "Piyon Planner'da bu güne planlanmış görevler")
    lines += _note_lines(date_str, include_text, max_note)
    return "\n".join(lines)


def build_week_context(end_date_str: str, include_text: bool, *, compact: bool = False) -> str:
    end = date.fromisoformat(end_date_str)
    days = [(end - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    per_day = 5 if compact else 8
    max_text = LOCAL_MAX_TEXT_CHARS if compact else MAX_TEXT_CHARS

    week_projects: dict[str, int] = {}
    week_sessions: list = []
    day_sections = []
    for d in days:
        sessions = db.get_sessions_for_day(d)
        if not sessions:
            day_sections.append(f"{d} ({weekday_name(d)}): kayıt yok")
            continue
        week_sessions.extend(sessions)
        day_projects = db.get_project_totals(d)
        for name, sec in day_projects.items():
            week_projects[name] = week_projects.get(name, 0) + sec

        top_blocks = sorted(merge_blocks(sessions), key=lambda b: b["duration_s"], reverse=True)[:per_day]
        day_sections.append(
            "\n".join(
                [
                    _day_header(d, sessions),
                    f"  projeler: {_totals_line(day_projects, 5)}",
                    "  en uzun işler:",
                    *("  " + _block_line(b, include_text, max_text) for b in sorted(top_blocks, key=lambda b: b["start_ts"])),
                ]
            )
        )

    if not week_sessions:
        return ""

    lines = [
        f"Hafta: {days[0]} – {days[-1]}",
        f"Toplam: {format_sure(sum(s['duration_s'] for s in week_sessions))}",
        f"Projeler (hafta): {_totals_line(week_projects)}",
        f"Siteler (hafta): {_totals_line(_domain_totals(week_sessions))}",
        "",
        "Günler:",
        *day_sections,
    ]
    lines += planner_lines(days[0], days[-1], "Piyon Planner'da bu haftaya planlanmış görevler")
    return "\n".join(lines)


def build_month_context(month_end_date: str, include_text: bool, *, compact: bool = False) -> str:
    """Ayın günleri: kayıtlı gün özeti varsa o, yoksa en uzun işler."""
    end = date.fromisoformat(month_end_date)
    first = end.replace(day=1)
    last = end.replace(day=calendar.monthrange(end.year, end.month)[1])
    start_s, end_s = first.isoformat(), min(last, date.today()).isoformat()

    overviews = db.get_day_overviews(start_s, end_s)
    if not overviews:
        return ""
    reports = db.get_ai_reports_between(start_s, end_s, "day")
    summary_chars = 220 if compact else 400
    per_day_blocks = 3 if compact else 4

    month_projects: dict[str, int] = {}
    day_lines = []
    for d in sorted(overviews):
        ov = overviews[d]
        for name, sec in db.get_project_totals(d).items():
            month_projects[name] = month_projects.get(name, 0) + sec
        head = f"{d} ({weekday_name(d)}): {format_sure(ov['total_seconds'])}"
        if d in reports:
            day_lines.append(f"- {head} — {_first_section(reports[d]['content'], summary_chars)}")
        else:
            blocks = sorted(merge_blocks(db.get_sessions_for_day(d)), key=lambda b: b["duration_s"], reverse=True)[:per_day_blocks]
            works = "; ".join(f"{b['title'][:60]} ({format_sure(b['duration_s'])})" for b in blocks)
            day_lines.append(f"- {head} — en uzun işler: {works}")

    total = sum(ov["total_seconds"] for ov in overviews.values())
    lines = [
        f"Ay: {first.isoformat()[:7]} ({len(overviews)} kayıtlı gün, toplam {format_sure(total)})",
        f"Projeler (ay): {_totals_line(month_projects, 10)}",
        "",
        "Günler:",
        *day_lines,
    ]
    lines += planner_lines(start_s, end_s, "Piyon Planner'da bu aya planlanmış görevler")
    return "\n".join(lines)


def build_plan_context(start_date: str, days: int, include_text: bool) -> str:
    """Geleceği planlamak için: son günlerin özeti + açık/gecikmiş/yaklaşan görevler."""
    start = date.fromisoformat(start_date)
    yesterday = (start - timedelta(days=1)).isoformat()
    horizon = (start + timedelta(days=days - 1)).isoformat()

    lines = [f"Planlanacak aralık: {start_date} ({weekday_name(start_date)}) – {horizon} ({weekday_name(horizon)})"]
    summaries = recent_summaries(yesterday, 14)
    if summaries:
        lines += ["", "Son günlerin özetleri:", *summaries]
    else:
        recent = db.get_day_overviews((start - timedelta(days=7)).isoformat(), yesterday)
        if recent:
            lines += ["", "Son 7 günde kayıtlı süreler:", *(f"- {d}: {format_sure(v['total_seconds'])}" for d, v in sorted(recent.items()))]

    if planner.is_configured():
        try:
            overdue = planner.open_overdue(start_date)
            upcoming = planner.tasks_between(start_date, horizon)
            undated = planner.open_undated(15)
            if overdue:
                lines += ["", "Gecikmiş (tarihi geçmiş, bitmemiş) görevler:", *(f"- {planner.task_line(t)}" for t in overdue)]
            if upcoming:
                lines += ["", "Bu aralığa zaten planlanmış görevler:", *(f"- {planner.task_line(t)}" for t in upcoming)]
            if undated:
                lines += ["", "Tarihsiz açık görevler:", *(f"- {planner.task_line(t)}" for t in undated)]
        except planner.PlannerError:
            lines += ["", "(Piyon Planner'a ulaşılamadı)"]

    if include_text:
        notes = db.get_notes_between((start - timedelta(days=7)).isoformat(), horizon)
        if notes:
            lines += ["", "Kullanıcının son ve gelecek günlere yazdığı notlar:"]
            lines += [f"- {d}: {n['content'].strip()[:500]}" for d, n in sorted(notes.items()) if n["content"].strip()]
    return "\n".join(lines)


# --- günlük yazısı ---


def own_writing_lines(
    sessions: list,
    sources: set,
    max_chars: int = MAX_WRITING_CHARS,
    max_block_chars: int = MAX_WRITING_BLOCK_CHARS,
) -> list[str]:
    """Kullanıcının seçili kaynaklarda (uygulama / site) o gün yazdıkları,
    saat sırasıyla. Her blok: "[14:03 · WhatsApp]" başlığı + metin."""
    written = [s for s in sessions if (s.get("text") or "").strip() and message_sources.matches(s, sources)]
    lines, used = [], 0
    for b in merge_blocks(written):
        text = "\n".join(t for t in b["texts"] if t).strip()[:max_block_chars]
        if not text:
            continue
        if used + len(text) > max_chars:
            lines.append("(günün geri kalanı kısaltıldı)")
            break
        used += len(text)
        where = message_sources.label(message_sources.source_id(b["app"], b["url"]))
        title = b["title"].strip()
        if title and title.lower() not in where.lower():
            where += f" · {title[:80]}"
        lines += [f"[{format_saat(b['start_ts'])} · {where}]", text]
    return lines


def build_diary_context(date_str: str, sources: set, *, compact: bool = False) -> str:
    """Günlük yazısı için: günün özeti (yoksa en uzun işleri), Planner
    görevleri ve kullanıcının seçili kaynaklarda kendi yazdıkları."""
    sessions = db.get_sessions_for_day(date_str)
    note = db.get_note(date_str) if message_sources.JOURNAL_NOTE in sources else None
    note_text = (note or {}).get("content", "").strip()
    if not sessions and not note_text:
        return ""

    summary_chars = LOCAL_MAX_DIARY_SUMMARY_CHARS if compact else MAX_DIARY_SUMMARY_CHARS
    note_chars = LOCAL_MAX_NOTE_CHARS if compact else MAX_NOTE_CHARS
    writing_chars = LOCAL_MAX_WRITING_CHARS if compact else MAX_WRITING_CHARS
    writing_block_chars = LOCAL_MAX_WRITING_BLOCK_CHARS if compact else MAX_WRITING_BLOCK_CHARS
    top_count = 10 if compact else 15

    lines = [f"Gün: {date_str} ({weekday_name(date_str)})"]
    summary = db.get_ai_report(date_str, "day")
    if summary:
        lines += ["", "Günün kayıtlı özeti (kullanıcının bilgisayar kaydından):", summary["content"].strip()[:summary_chars]]
    elif sessions:
        top = sorted(merge_blocks(sessions), key=lambda b: b["duration_s"], reverse=True)[:top_count]
        lines += [
            "",
            f"Kayıt: {_day_header(date_str, sessions)}",
            f"Projeler: {_totals_line(db.get_project_totals(date_str))}",
            "En uzun işler:",
            *(_block_line(b, False) for b in sorted(top, key=lambda b: b["start_ts"])),
        ]
    lines += planner_lines(date_str, date_str, "Piyon Planner'da bu güne planlanmış görevler")

    if note_text:
        lines += ["", "Kullanıcının o gün kendi yazdığı günlük notu:", note_text[:note_chars]]
    writing = own_writing_lines(sessions, sources, max_chars=writing_chars, max_block_chars=writing_block_chars)
    if writing:
        lines += [
            "",
            "Kullanıcının o gün kendi yazdıkları (yalnızca onun mesajları; karşı tarafın yazdıkları kayıtta yok):",
            *writing,
        ]
    elif not note_text:
        lines += ["", "(Bu gün için kullanıcının kendi yazdığı bir metin yok; yalnızca kayda dayan.)"]
    return "\n".join(lines)
