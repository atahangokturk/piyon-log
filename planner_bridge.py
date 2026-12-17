"""
Piyon Log × Piyon Planner köprüsü.

Log'un yerel gerçeklik kayıtlarını (oturumlar, süreler, odak skoru, notlar)
Planner'ın plan verisiyle (görevler, alışkanlıklar, pomodoro) birleştirir:

1. `today_compass`: Bugün sayfasındaki canlı Planner pusulası (bugünkü +
   gecikmiş görevler, her görev için Piyon Log'dan otomatik eşleşen çalışma
   süresi, bugünkü alışkanlıklar ve canlı Pomodoro durumu).
2. `close_day_review` + `apply_proposal`: "Günü Kapat" — günün gerçek
   kayıtlarıyla açık/gecikmiş görev ve alışkanlıkları karşılaştırıp tek
   tıkla uygulanabilir Planner güncelleme önerileri üretir.
3. `plan_analytics`: Analitik sayfasındaki "Plan ↔ Gerçekleşen" raporu
   (14 günlük görev tamamlama / odak ilişkisi, kör noktalar ve 30 günlük
   alışkanlık–odak korelasyonu; tamamen yerel matematik, AI maliyeti yok).

Kural: Planner'da hiçbir değişiklik kullanıcının onayı ("Uygula") olmadan
yapılmaz; ham kayıtlar ve klavye metinleri Planner'a gönderilmez.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import re

import ai_client
import ai_context
import db
import digest
import memory
import planner
import planner_life
from ai_client import AiError
from planner import PlannerError

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = {
    "ile", "icin", "gibi", "daha", "sonra", "once", "olan", "olarak", "kadar",
    "yeni", "yap", "bitir", "ekle", "duzenle", "guncelle", "kontrol", "gorev",
    "gorevi", "site", "sitesi", "sitesini", "bugun", "yarin", "hafta", "hakkinda",
    "uzerinde", "ilgili", "veya", "ama", "fakat", "bir", "iki", "tum", "hepsi",
    "the", "and", "for", "with", "from", "this", "that", "task", "update", "fix",
}


# --- görev <-> oturum süre eşleştirme ---


def _tokens(text: str) -> set[str]:
    norm = planner._normalize(text)
    return {t for t in _TOKEN_RE.findall(norm) if t not in _STOPWORDS}


def _prepare_session_index(sessions: list[dict]) -> list[tuple[int, str, str]]:
    """Her oturum için (duration_s, normalized_project, normalized_blob)."""
    indexed = []
    for s in sessions:
        dur = int(s.get("duration_s") or 0)
        if dur <= 0:
            continue
        proj = planner._normalize(s.get("project") or "")
        blob = planner._normalize(f"{s.get('project') or ''} {s.get('title') or ''} {s.get('url') or ''}")
        indexed.append((dur, proj, blob))
    return indexed


def match_task_seconds(task: dict, session_index: list[tuple[int, str, str]], project_names: list[str]) -> int:
    """Bir Planner görevinin başlığına (ve varsa etiketlerine) karşılık gelen
    Piyon Log oturumlarının toplam süresini (saniye) tahmin eder."""
    title_norm = planner._normalize(task.get("title") or "")
    if not title_norm:
        return 0

    matched_projects = {
        p for p in project_names if len(p) >= 3 and p in title_norm
    }
    raw_text = f"{task.get('title') or ''} {' '.join(str(t) for t in (task.get('tags') or []))}"
    toks = _tokens(raw_text)
    strong_toks = {t for t in toks if len(t) >= 5}

    total = 0
    for dur, proj, blob in session_index:
        if proj and proj in matched_projects:
            total += dur
            continue
        if not toks:
            continue
        hits = sum(1 for t in toks if t in blob)
        if hits >= 2 or (hits == 1 and any(t in blob for t in strong_toks)):
            total += dur
    return total


# --- 1) Bugün sayfası: canlı Planner pusulası ---


def today_compass(date_str: str | None = None) -> dict:
    """Bugün sayfasındaki Planner pusulası: bugünkü + gecikmiş görevler (her
    biri eşleşen çalışma süresiyle), alışkanlıklar ve canlı Pomodoro durumu."""
    today = date.today().isoformat()
    day = date.fromisoformat(date_str).isoformat() if date_str else today
    cfg = planner.load_config()

    base = {
        "date": day,
        "today": today,
        "connected": cfg.configured,
        "full_access": cfg.full_access,
        "needs_reconnect": cfg.configured and not cfg.full_access,
        "error": None,
        "tasks": [],
        "overdue_count": 0,
        "habits": [],
        "focus": None,
        "active_focus": None,
    }
    if not cfg.configured:
        return base

    def load_tasks():
        due_day = planner.tasks_between(day, day)
        overdue = planner.open_overdue(today) if day == today else []
        return due_day, overdue

    def load_life():
        if not cfg.full_access:
            return None, None
        extras = planner_life.day_extras(day, day)
        active = extras.get("active_focus")
        if day == today and not extras.get("error"):
            try:
                fresh = planner_life.focus_between(day, day, fresh=True)
                active = fresh.get("active")
                if day in fresh.get("days", {}):
                    extras.setdefault("days", {}).setdefault(day, {})["focus"] = fresh["days"][day]
            except PlannerError:
                pass
        return extras, active

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            t_fut = pool.submit(load_tasks)
            l_fut = pool.submit(load_life)
            due_day, overdue = t_fut.result()
            extras, active_focus = l_fut.result()
    except PlannerError as e:
        base["error"] = str(e)
        return base

    # Görevleri birleştir (tekrarsız) ve yerel oturumlarla süre eşle.
    # Önce bugünün açık görevleri, sonra en yakın tarihli gecikmiş görevler (en fazla 20),
    # en sonda bugünün tamamlananları gelir ki eski gecikmişler bugünü gömmesin.
    sessions = db.get_sessions_for_day(day)
    session_index = _prepare_session_index(sessions)
    project_names = sorted({planner._normalize(r["project"]) for r in db.get_project_keywords() if r.get("project")})

    recent_overdue = sorted(overdue, key=lambda x: x.get("due_date") or "", reverse=True)[:20]
    seen_ids: set[str] = set()
    merged: list[dict] = []
    for is_over, group in ((False, due_day), (True, recent_overdue)):
        for t in group:
            tid = t.get("id")
            if tid and tid in seen_ids:
                continue
            if tid:
                seen_ids.add(tid)
            item = planner.brief(t)
            item["overdue"] = bool(is_over and not item["done"])
            item["worked_seconds"] = match_task_seconds(t, session_index, project_names)
            merged.append(item)

    # Sıralama: bugünkü açık -> en yakın gecikmiş açık -> tamamlananlar
    merged.sort(key=lambda x: (1 if x["done"] else 0, 1 if x["overdue"] else 0))

    day_extra = ((extras or {}).get("days") or {}).get(day) or {}
    base["tasks"] = merged
    base["overdue_count"] = len(overdue)
    base["habits"] = day_extra.get("habits") or []
    base["focus"] = day_extra.get("focus")
    base["active_focus"] = active_focus
    if extras and extras.get("error"):
        base["extras_error"] = extras["error"]
    return base


# --- 2) "Günü Kapat": akıllı Plan <-> Gerçekleşen senkronu ---


_CLOSE_DAY_SYSTEM = (
    "Sen Piyon Log'un gün sonu asistanısın. Kullanıcının o gün bilgisayarda GERÇEKTE "
    "yaptıklarını (oturumlar, pencere başlıkları, siteler, notlar) alıp Piyon Planner'daki "
    "açık/gecikmiş görevler ve alışkanlıklarla karşılaştırıyorsun.\n"
    "Görevin: günü temiz kapatmak için uygulanabilir, net öneriler üretmek.\n"
    "Kurallar:\n"
    "- Yalnızca verilen veriye dayan; uydurma. Gerçekten bittiğine dair güçlü kanıt yoksa "
    "görevi 'task_complete' önerme, bunun yerine dokunulmadıysa yarına ertele ('task_reschedule').\n"
    "- Bugüne tarihli ya da gecikmiş açık bir göreve bugün hiç dokunulmadıysa ve hâlâ geçerliyse "
    "'task_reschedule' ile yarına (veya makul bir tarihe) ertelemeyi öner.\n"
    "- Planner'da olmayan ama bugün ciddi süre harcanıp yarım kaldığı belli olan bir iş varsa "
    "en fazla 2 tane somut 'task_create' (yarın için devam görevi) önerebilirsin.\n"
    "- Verilen alışkanlıklardan (yapılmadı görünen) kayıtlarda/notlarda yapıldığı açıkça "
    "geçen varsa 'habit_log' öner.\n"
    "- Yalnızca listede verilen gerçek task_id ve habit_id kimliklerini kullan; uydurma kimlik yazma.\n"
    "- Türkçe, kısa, samimi ve yargısız yaz. En fazla 10 öneri.\n"
    "Yalnızca şu JSON'u döndür:\n"
    '{"summary": "2-3 cümle: bugün planla gerçekleşen nasıl örtüştü", '
    '"proposals": ['
    '{"kind": "task_complete", "task_id": "...", "reason": "kısa gerekçe"}, '
    '{"kind": "task_reschedule", "task_id": "...", "due_date": "YYYY-AA-GG", "reason": "kısa gerekçe"}, '
    '{"kind": "task_create", "title": "kısa başlık", "due_date": "YYYY-AA-GG", "reason": "kısa gerekçe"}, '
    '{"kind": "habit_log", "habit_id": "...", "done": true, "reason": "kısa gerekçe"}'
    "]}"
)


def close_day_review(date_str: str) -> dict:
    """Günün gerçek kaydıyla Planner planını karşılaştırır; uygulanabilir öneriler döner."""
    day = date.fromisoformat(date_str).isoformat()
    tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    cfg = ai_client.require_config()
    pcfg = planner.load_config()
    if not pcfg.configured:
        raise PlannerError("Günü kapatmak için önce Piyon Planner'ı bağla (Ayarlar → Piyon Planner).")

    day_ctx = ai_context.build_day_context(day, cfg.include_text, compact=cfg.is_local)
    due_today = planner.tasks_between(day, day)
    # Çok fazla eski gecikmiş görev varsa istemi şişirmemek için en güncel 20 gecikmişi al
    overdue = sorted(planner.open_overdue(day), key=lambda x: x.get("due_date") or "", reverse=True)[:20]
    tasks_by_id: dict[str, dict] = {}
    for t in due_today + overdue:
        if t.get("id"):
            tasks_by_id[t["id"]] = t

    sessions = db.get_sessions_for_day(day)
    session_index = _prepare_session_index(sessions)
    project_names = sorted({planner._normalize(r["project"]) for r in db.get_project_keywords() if r.get("project")})

    habits_by_id: dict[str, dict] = {}
    focus_line = ""
    if pcfg.full_access:
        extras = planner_life.day_extras(day, day)
        day_extra = (extras.get("days") or {}).get(day) or {}
        for h in day_extra.get("habits") or []:
            habits_by_id[h["id"]] = h
        f = day_extra.get("focus")
        if f and f.get("minutes"):
            focus_line = f"Bugün Planner Pomodoro: {f.get('completed_sessions', 0)} seans, {f.get('minutes', 0)} dk."

    if not day_ctx and not tasks_by_id and not habits_by_id:
        raise AiError("Bu gün için karşılaştırılacak kayıt ya da Planner görevi yok.")

    lines = [
        f"Tarih: {day} ({ai_context.weekday_name(day)}) | Yarın: {tomorrow}",
        "",
        "--- GERÇEKLEŞEN (Piyon Log) ---",
        day_ctx or "(Bugün için bilgisayar kaydı yok.)",
    ]
    if focus_line:
        lines += ["", focus_line]

    lines += ["", "--- PLANNER GÖREVLERİ (bugün + gecikmiş açık) ---"]
    if tasks_by_id:
        for tid, t in tasks_by_id.items():
            worked = match_task_seconds(t, session_index, project_names)
            worked_txt = f", tahmini çalışılan: {digest.format_sure(worked)}" if worked >= 60 else ", eşleşen çalışma yok"
            state = "TAMAMLANDI" if t["done"] else "AÇIK"
            due_txt = t.get("due_date") or "tarihsiz"
            lines.append(f"- [id: {tid}] [{state}] {t['title']} (tarih: {due_txt}{worked_txt})")
    else:
        lines.append("(Bugüne tarihli ya da gecikmiş görev yok.)")

    if habits_by_id:
        lines += ["", "--- PLANNER ALIŞKANLIKLARI ---"]
        for hid, h in habits_by_id.items():
            state = "YAPILDI" if h.get("done") else "YAPILMADI"
            lines.append(f"- [id: {hid}] [{state}] {h.get('name')}")

    mem_limit = memory.LOCAL_MAX_PROMPT_CHARS if cfg.is_local else memory.MAX_PROMPT_CHARS
    system = f"{memory.prompt_block(max_chars=mem_limit)}\n{_CLOSE_DAY_SYSTEM}".strip()
    data = ai_client.complete_json(system, "\n".join(lines), cfg=cfg)

    proposals: list[dict] = []
    seen_keys: set[tuple] = set()
    for raw in (data.get("proposals") or [])[:12]:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip()
        reason = str(raw.get("reason") or "").strip()[:280]

        if kind == "task_complete" and pcfg.full_access:
            tid = str(raw.get("task_id") or "").strip()
            task = tasks_by_id.get(tid)
            if not task or task["done"] or ("complete", tid) in seen_keys:
                continue
            seen_keys.add(("complete", tid))
            proposals.append(
                {
                    "kind": "task_update",
                    "task_id": tid,
                    "summary": f"“{task['title']}”: tamamlandı olarak işaretle",
                    "fields": {"done": True},
                    "reason": reason,
                    "applied": False,
                }
            )
        elif kind == "task_reschedule" and pcfg.full_access:
            tid = str(raw.get("task_id") or "").strip()
            task = tasks_by_id.get(tid)
            if not task or task["done"] or ("resched", tid) in seen_keys:
                continue
            try:
                new_due = date.fromisoformat(str(raw.get("due_date") or tomorrow)[:10]).isoformat()
            except ValueError:
                new_due = tomorrow
            if new_due <= day:
                new_due = tomorrow
            seen_keys.add(("resched", tid))
            proposals.append(
                {
                    "kind": "task_update",
                    "task_id": tid,
                    "summary": f"“{task['title']}”: {new_due} tarihine ertele",
                    "fields": {"due_date": new_due},
                    "reason": reason,
                    "applied": False,
                }
            )
        elif kind == "task_create":
            title = str(raw.get("title") or "").strip()[:200]
            if not title or ("create", title.casefold()) in seen_keys:
                continue
            try:
                due = date.fromisoformat(str(raw.get("due_date") or tomorrow)[:10]).isoformat()
            except ValueError:
                due = tomorrow
            seen_keys.add(("create", title.casefold()))
            proposals.append(
                {
                    "kind": "task_create",
                    "title": title,
                    "due_date": due,
                    "description": "",
                    "reason": reason,
                    "applied": False,
                }
            )
        elif kind == "habit_log" and pcfg.full_access:
            hid = str(raw.get("habit_id") or "").strip()
            habit = habits_by_id.get(hid)
            done = raw.get("done", True) is not False
            if not habit or bool(habit.get("done")) == done or ("habit", hid) in seen_keys:
                continue
            seen_keys.add(("habit", hid))
            proposals.append(
                {
                    "kind": "habit_log",
                    "habit_id": hid,
                    "date": day,
                    "done": done,
                    "summary": f"“{habit.get('name')}”: yapıldı olarak işaretle",
                    "reason": reason,
                    "applied": False,
                }
            )

    return {
        "date": day,
        "summary": str(data.get("summary") or "").strip(),
        "proposals": proposals,
        "full_access": pcfg.full_access,
        "model": cfg.model,
    }


def apply_proposal(item: dict) -> dict:
    """Günü Kapat modalından kullanıcının onayladığı tek bir öneriyi Planner'a uygular."""
    if not isinstance(item, dict):
        raise ValueError("Geçersiz öneri.")
    kind = item.get("kind")
    out = dict(item)
    if kind == "task_create":
        title = str(item.get("title") or "").strip()
        if not title:
            raise ValueError("Görev başlığı boş.")
        created = planner.create_task(title, item.get("due_date"), item.get("description") or item.get("reason", ""))
        out["planner_id"] = created["id"]
    elif kind == "task_update":
        tid = str(item.get("task_id") or "").strip()
        fields = dict(item.get("fields") or {})
        if not tid or not fields:
            raise ValueError("Eksik görev güncelleme bilgisi.")
        planner.update_task(tid, fields)
    elif kind == "habit_log":
        planner_life.log_habit(str(item["habit_id"]), str(item["date"]), bool(item.get("done", True)))
    else:
        raise ValueError("Bilinmeyen öneri türü.")
    out["applied"] = True
    return out


# --- 3) Analitik: Plan <-> Gerçekleşen + Alışkanlık-Odak Korelasyonu ---


def plan_analytics(days: int = 14) -> dict:
    """Son N günün Plan <-> Gerçekleşen analizi ve son 30 günün alışkanlık–odak korelasyonu."""
    days = max(7, min(30, int(days)))
    cfg = planner.load_config()
    if not cfg.configured:
        return {"connected": False, "full_access": False}

    today_d = date.today()
    today_s = today_d.isoformat()
    start_d = today_d - timedelta(days=days - 1)
    start_s = start_d.isoformat()
    habit_start_s = (today_d - timedelta(days=29)).isoformat()

    def load_planner():
        all_t = planner.all_tasks()
        focus_data = None
        habits_data = None
        extras_error = None
        if cfg.full_access:
            try:
                focus_data = planner_life.focus_between(start_s, today_s)
                habits_data = planner_life.habits_between(habit_start_s, today_s)
            except PlannerError as e:
                extras_error = str(e)
        return all_t, focus_data, habits_data, extras_error

    try:
        all_tasks, focus_data, habits_data, extras_error = load_planner()
    except PlannerError as e:
        return {"connected": True, "full_access": cfg.full_access, "error": str(e)}

    overviews_30 = db.get_day_overviews(habit_start_s, today_s)
    focus_days = (focus_data or {}).get("days") or {}

    # 14 günlük oturumları tek seferde topla (kör nokta tespiti için)
    recent_sessions: list[dict] = []
    cur = start_d
    while cur <= today_d:
        recent_sessions.extend(db.get_sessions_for_day(cur.isoformat()))
        cur += timedelta(days=1)
    session_index = _prepare_session_index(recent_sessions)
    project_names = sorted({planner._normalize(r["project"]) for r in db.get_project_keywords() if r.get("project")})

    # Gün gün plan vs gerçekleşen
    tasks_by_day: dict[str, list[dict]] = {}
    overdue_open: list[dict] = []
    for t in all_tasks:
        due = t.get("due_date")
        if due and start_s <= due <= today_s:
            tasks_by_day.setdefault(due, []).append(t)
        if due and due < today_s and not t["done"] and not t.get("archived"):
            overdue_open.append(t)

    daily = []
    planned_total = 0
    completed_total = 0
    pomo_minutes_total = 0
    pomo_sessions_total = 0
    focus_ratios: list[int] = []
    deep_work_list: list[int] = []

    cur = start_d
    while cur <= today_d:
        d = cur.isoformat()
        cur += timedelta(days=1)
        day_tasks = tasks_by_day.get(d, [])
        done_n = sum(1 for t in day_tasks if t["done"])
        planned_total += len(day_tasks)
        completed_total += done_n

        ov = overviews_30.get(d) or {}
        total_s = int(ov.get("total_seconds") or 0)
        focus_s = int(ov.get("focus_seconds") or 0)
        deep_s = int(ov.get("deep_work_seconds") or 0)
        focus_ratio = round(focus_s / total_s * 100) if total_s > 0 else 0
        if total_s >= 1800:  # en az 30 dk kayıtlı günleri ortalamaya kat
            focus_ratios.append(focus_ratio)
            deep_work_list.append(deep_s)

        fday = focus_days.get(d) or {}
        pomo_m = int(fday.get("minutes") or 0)
        pomo_c = int(fday.get("completed_sessions") or 0)
        pomo_minutes_total += pomo_m
        pomo_sessions_total += pomo_c

        daily.append(
            {
                "date": d,
                "planned": len(day_tasks),
                "done": done_n,
                "focus_ratio": focus_ratio,
                "deep_work_s": deep_s,
                "total_s": total_s,
                "pomodoro_minutes": pomo_m,
            }
        )

    # Kör noktalar: (a) çok çalışılmış ama hâlâ açık görevler, (b) uzun süredir dokunulmayan gecikmiş görevler
    candidate_open = [
        t for t in all_tasks
        if not t["done"] and not t.get("archived") and t.get("due_date") and t["due_date"] <= today_s
    ]
    worked_but_open = []
    stale_overdue = []
    for t in candidate_open:
        worked = match_task_seconds(t, session_index, project_names)
        days_late = max(0, (today_d - date.fromisoformat(t["due_date"])).days)
        if worked >= 1800:  # >= 30 dk çalışılmış ama açık
            worked_but_open.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "due_date": t["due_date"],
                    "days_late": days_late,
                    "worked_seconds": worked,
                }
            )
        elif days_late >= 3 and worked < 300:
            stale_overdue.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "due_date": t["due_date"],
                    "days_late": days_late,
                }
            )

    worked_but_open.sort(key=lambda x: x["worked_seconds"], reverse=True)
    stale_overdue.sort(key=lambda x: x["days_late"], reverse=True)

    # Alışkanlık <-> Odak korelasyonu (son 30 gün, en az 30 dk bilgisayar kaydı olan günler)
    habit_impact = []
    if habits_data and habits_data.get("habits"):
        logs_by_day = habits_data.get("logs") or {}
        # Yalnızca bitmiş günler (d < today_s): bugün henüz tamamlanmamış alışkanlık "yapılmadı" sayılmasın
        active_days = [d for d, ov in overviews_30.items() if d < today_s and int(ov.get("total_seconds") or 0) >= 1800]
        for h in habits_data["habits"]:
            done_dw, miss_dw = [], []
            done_fr, miss_fr = [], []
            for d in active_days:
                if not planner_life._habit_due(h, d):
                    continue
                ov = overviews_30[d]
                tot = int(ov.get("total_seconds") or 0)
                dw = int(ov.get("deep_work_seconds") or 0)
                fr = round(int(ov.get("focus_seconds") or 0) / tot * 100) if tot else 0
                is_done = bool((logs_by_day.get(d, {}).get(h["id"]) or {}).get("completed"))
                if is_done:
                    done_dw.append(dw)
                    done_fr.append(fr)
                else:
                    miss_dw.append(dw)
                    miss_fr.append(fr)
            if len(done_dw) >= 2 and len(miss_dw) >= 2:
                avg_done_dw = round(sum(done_dw) / len(done_dw))
                avg_miss_dw = round(sum(miss_dw) / len(miss_dw))
                avg_done_fr = round(sum(done_fr) / len(done_fr))
                avg_miss_fr = round(sum(miss_fr) / len(miss_fr))
                delta_pct = round((avg_done_dw - avg_miss_dw) / avg_miss_dw * 100) if avg_miss_dw >= 300 else None
                habit_impact.append(
                    {
                        "id": h["id"],
                        "name": h.get("name") or "",
                        "color": h.get("color") or "",
                        "done_days": len(done_dw),
                        "missed_days": len(miss_dw),
                        "done_deep_work_s": avg_done_dw,
                        "missed_deep_work_s": avg_miss_dw,
                        "done_focus": avg_done_fr,
                        "missed_focus": avg_miss_fr,
                        "deep_work_delta_pct": delta_pct,
                        "focus_delta": avg_done_fr - avg_miss_fr,
                    }
                )
        habit_impact.sort(
            key=lambda x: (x["deep_work_delta_pct"] if x["deep_work_delta_pct"] is not None else -999, x["focus_delta"]),
            reverse=True,
        )

    return {
        "connected": True,
        "full_access": cfg.full_access,
        "days": days,
        "extras_error": extras_error,
        "summary": {
            "planned_total": planned_total,
            "completed_total": completed_total,
            "completion_rate": round(completed_total / planned_total * 100) if planned_total else None,
            "overdue_count": len(overdue_open),
            "pomodoro_minutes": pomo_minutes_total,
            "pomodoro_sessions": pomo_sessions_total,
            "avg_focus_ratio": round(sum(focus_ratios) / len(focus_ratios)) if focus_ratios else None,
            "avg_deep_work_s": round(sum(deep_work_list) / len(deep_work_list)) if deep_work_list else None,
        },
        "daily": daily,
        "blind_spots": {
            "worked_but_open": worked_but_open[:6],
            "stale_overdue": stale_overdue[:6],
        },
        "habit_impact": habit_impact[:8],
    }
