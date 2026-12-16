"""
Piyon Log - Piyon Planner'daki odak (pomodoro), alışkanlık ve finans verisi.

Görevler planner.py'dedir; burası aynı bağlantıyla (planner._request,
kullanıcıya özel anahtar, seçili pano) Planner'ın /app/focus, /app/habits ve
/app/finance uçlarını kullanır. Bu uçlar tam izin ister: 1.4'te kurulan
"basic" bağlantıda hiçbiri çağrılmaz (bkz. planner.PlannerConfig.full_access).

Günlük bir tarih aralığını çizerken day_extras() her günün odak, alışkanlık
ve para özetini tek seferde verir; sohbet aynı fonksiyonları araç olarak
kullanır. Veri kısa süre önbellekte tutulur (panel sık istek atar).
"""

import threading
import time
from datetime import date, timedelta

import planner
from planner import PlannerError

CACHE_TTL_S = 60
MAX_RANGE_DAYS = 400

_cache: dict[tuple, tuple[float, object]] = {}
_cache_lock = threading.Lock()


def _cached(key: tuple, loader):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL_S:
            return hit[1]
    value = loader()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def clear_cache():
    with _cache_lock:
        _cache.clear()


def _cfg():
    cfg = planner.load_config()
    if not cfg.configured:
        raise PlannerError("Piyon Planner bağlı değil (Ayarlar → Piyon Planner → Planner'a bağlan).")
    if not cfg.full_access:
        raise PlannerError(planner.RECONNECT_TEXT)
    return cfg


def _range(start: str, end: str) -> tuple[str, str]:
    first, last = date.fromisoformat(start), date.fromisoformat(end)  # geçersizse ValueError
    if last < first:
        first, last = last, first
    if (last - first).days > MAX_RANGE_DAYS:
        raise ValueError("Aralık çok uzun.")
    return first.isoformat(), last.isoformat()


def _get(path: str, start: str, end: str):
    cfg = _cfg()
    start, end = _range(start, end)
    params = {"boardId": cfg.effective_board_id, "from": start, "to": end}
    return _cached((path, cfg.effective_board_id, start, end), lambda: planner._request(cfg, "GET", path, params=params))


# --- okuma ---


def focus_between(start: str, end: str, *, fresh: bool = False) -> dict:
    """{"days": {tarih: {sessions, completed_sessions, minutes, task_sessions}}, "active": {...}|None}"""
    if fresh:
        cfg = _cfg()
        s, e = _range(start, end)
        data = planner._request(cfg, "GET", "/app/focus", params={"boardId": cfg.effective_board_id, "from": s, "to": e}) or {}
    else:
        data = _get("/app/focus", start, end) or {}
    days = {
        d["date"]: {
            "sessions": d.get("sessions", 0),
            "completed_sessions": d.get("completedSessions", 0),
            "minutes": d.get("minutes", 0),
            "task_sessions": d.get("taskSessions") or [],
        }
        for d in data.get("days", [])
        if d.get("date")
    }
    return {"days": days, "active": data.get("active")}


def habits_between(start: str, end: str) -> dict:
    """{"habits": [...], "logs": {tarih: {alışkanlık_id: {value, completed, note}}}}"""
    data = _get("/app/habits", start, end) or {}
    logs: dict[str, dict] = {}
    for log in data.get("logs", []):
        logs.setdefault(log["date"], {})[log["habitId"]] = log
    return {"habits": data.get("habits", []), "logs": logs}


def finance_between(start: str, end: str) -> dict:
    """{"currency", "categories", "transactions": [...], "totals": {income, expense}}"""
    return _get("/app/finance", start, end) or {"currency": "TRY", "categories": [], "transactions": [], "totals": {}}


def _habit_due(habit: dict, day: str) -> bool:
    """Alışkanlık o gün yapılacaklardan mı? (haftalık günler; Planner'da 0 = pazar)"""
    week_days = habit.get("weekDays") or []
    if (habit.get("cadence") or "daily") != "daily" or not week_days:
        return True
    return date.fromisoformat(day).isoweekday() % 7 in week_days


def day_extras(start: str, end: str) -> dict:
    """Günlük için her günün odak, alışkanlık ve para özeti.

    {"days": {tarih: {"focus": {...}|None, "habits": [...], "money": {...}|None}},
     "active_focus": {...}|None, "error": str|None}
    Tam izin yoksa ya da Planner'a ulaşılamazsa sayfa bozulmasın diye boş döner.
    """
    result = {"days": {}, "active_focus": None, "error": None}
    cfg = planner.load_config()
    if not cfg.full_access:
        return result
    today = date.today().isoformat()
    try:
        focus = focus_between(start, end)
        habits = habits_between(start, end)
        money = finance_between(start, end)
    except PlannerError as e:
        result["error"] = str(e)
        return result

    result["active_focus"] = focus["active"]
    by_day_money: dict[str, list] = {}
    for tx in money.get("transactions", []):
        by_day_money.setdefault(tx.get("date"), []).append(tx)

    current, last = date.fromisoformat(start), date.fromisoformat(end)
    while current <= last:
        d = current.isoformat()
        current += timedelta(days=1)
        day_logs = habits["logs"].get(d, {})
        day_habits = []
        if d <= today:  # geleceğe işaret konmaz
            for h in habits["habits"]:
                log = day_logs.get(h["id"])
                if not log and not _habit_due(h, d):
                    continue
                day_habits.append(
                    {
                        "id": h["id"],
                        "name": h.get("name") or "",
                        "color": h.get("color") or "",
                        "target": h.get("targetValue") or 1,
                        "unit": h.get("unitLabel") or "",
                        "value": (log or {}).get("value", 0),
                        "done": bool((log or {}).get("completed")),
                    }
                )
        txs = by_day_money.get(d, [])
        result["days"][d] = {
            "focus": focus["days"].get(d),
            "habits": day_habits,
            "money": {
                "currency": money.get("currency", "TRY"),
                "income": sum(t["amount"] for t in txs if t["type"] == "income"),
                "expense": sum(t["amount"] for t in txs if t["type"] == "expense"),
                "items": txs,
            }
            if txs
            else None,
        }
    return result


# --- yazma ---


_FOCUS_MODES = ("pomo", "shortBreak", "longBreak")


def _focus_request(method: str, path: str, body: dict) -> dict:
    cfg = _cfg()
    try:
        result = planner._request(cfg, method, path, json=body) or {}
    except PlannerError as e:
        if "404" in str(e) or "bulunamadı" in str(e).lower():
            raise PlannerError(
                "Piyon Planner sunucusu henüz uzaktan pomodoro başlatmayı desteklemiyor; "
                "piyon-api güncellendiğinde hemen çalışacaktır."
            ) from None
        raise
    clear_cache()
    return result


def start_focus(
    task_id: str | None = None,
    task_title: str = "",
    mode: str = "pomo",
    duration: int = 25,
) -> dict:
    """Piyon Planner üzerinde canlı bir Pomodoro / mola sayacı başlatır.
    Planner web ve mobil uygulamalarla anında senkron olur, bitişte bildirim gider."""
    cfg = _cfg()
    if mode not in _FOCUS_MODES:
        mode = "pomo"
    try:
        dur = max(1, min(180, int(duration)))
    except (TypeError, ValueError):
        dur = 25
    payload = {
        "boardId": cfg.effective_board_id,
        "taskId": (str(task_id).strip() or None) if task_id else None,
        "taskTitle": str(task_title or "").strip()[:200],
        "mode": mode,
        "duration": dur,
    }
    return _focus_request("POST", "/app/focus/start", payload)


def pause_focus(paused: bool | None = None) -> dict:
    """Çalışan Pomodoro'yu duraklatır ya da devam ettirir."""
    payload = {} if paused is None else {"paused": bool(paused)}
    return _focus_request("POST", "/app/focus/pause", payload)


def stop_focus(complete: bool = False, day: str | None = None) -> dict:
    """Çalışan Pomodoro'yu sonlandırır; complete=True ise seansı Planner odak kaydına işler."""
    cfg = _cfg()
    day_str = date.fromisoformat(day).isoformat() if day else date.today().isoformat()
    payload = {
        "boardId": cfg.effective_board_id,
        "complete": bool(complete),
        "date": day_str,
    }
    return _focus_request("POST", "/app/focus/stop", payload)


def log_habit(habit_id: str, day: str, done: bool) -> dict:
    """Bir alışkanlığı o gün için işaretler ya da işareti kaldırır."""
    cfg = _cfg()
    day = date.fromisoformat(day).isoformat()
    if day > date.today().isoformat():
        raise PlannerError("Gelecekteki bir güne alışkanlık işaretlenemez.")
    result = planner._request(
        cfg, "POST", f"/app/habits/{habit_id}/log", json={"boardId": cfg.effective_board_id, "date": day, "done": bool(done)}
    )
    clear_cache()
    return result


def add_transaction(kind: str, amount: float, day: str, category: str = "", description: str = "") -> dict:
    """Planner finansına gelir ("income") ya da gider ("expense") ekler."""
    cfg = _cfg()
    if kind not in ("income", "expense"):
        raise PlannerError("İşlem gelir ya da gider olmalı.")
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        raise PlannerError("Tutar bir sayı olmalı.") from None
    if amount <= 0:
        raise PlannerError("Tutar sıfırdan büyük olmalı.")
    day = date.fromisoformat(day).isoformat()
    category_id, category_label = _category(category, kind)
    result = planner._request(
        cfg,
        "POST",
        "/app/finance/transactions",
        json={
            "boardId": cfg.effective_board_id,
            "type": kind,
            "amount": amount,
            "date": day,
            "categoryId": category_id,
            "categoryLabel": category_label,
            "description": (description or "").strip()[:300],
        },
    )
    clear_cache()
    return result


def delete_transaction(tx_id: str):
    cfg = _cfg()
    planner._request(cfg, "DELETE", f"/app/finance/transactions/{tx_id}", params={"boardId": cfg.effective_board_id})
    clear_cache()


def _category(text: str, kind: str) -> tuple[str, str]:
    """Kategori adını Planner'da kullanılan bir kategoriye eşler; yoksa adıyla yeni bir kimlik verir."""
    text = (text or "").strip()
    if not text:
        return "other", "Diğer"
    wanted = planner._normalize(text)
    try:
        year = date.today().year
        known = finance_between(f"{year - 1}-01-01", f"{year}-12-31").get("categories", [])
    except (PlannerError, ValueError):
        known = []
    for c in known:
        if wanted in (planner._normalize(c.get("label") or ""), planner._normalize(c.get("id") or "")):
            return c["id"], c.get("label") or c["id"]
    slug = "".join(ch if ch.isalnum() else "-" for ch in wanted).strip("-")[:40] or "other"
    return slug, text[:60]


# --- yapay zekâ için metin ---


def focus_text(start: str, end: str) -> str:
    data = focus_between(start, end)
    if not data["days"]:
        return f"{start} – {end}: Planner'da odak (pomodoro) kaydı yok."
    lines = [f"Planner odak kayıtları ({start} – {end}):"]
    for d in sorted(data["days"]):
        f = data["days"][d]
        tasks = sorted({s.get("taskName") for s in f["task_sessions"] if s.get("taskName")})
        lines.append(f"- {d}: {f['completed_sessions']} pomodoro, {f['minutes']} dk" + (f" — {', '.join(tasks)}" if tasks else ""))
    if data["active"]:
        lines.append(f"Şu an çalışan pomodoro: {data['active'].get('taskTitle') or 'serbest'}")
    return "\n".join(lines)


def habits_text(start: str, end: str) -> str:
    data = habits_between(start, end)
    if not data["habits"]:
        return "Planner'da alışkanlık yok."
    lines = [f"Planner alışkanlıkları ({start} – {end}):"]
    for h in data["habits"]:
        done_days = sorted(d for d, logs in data["logs"].items() if (logs.get(h["id"]) or {}).get("completed"))
        target = f"{h.get('targetValue', 1):g} {h.get('unitLabel') or ''}".strip()
        lines.append(f"- {h.get('name')} (id: {h['id']}, hedef {target}/gün): {len(done_days)} gün yapıldı" + (f" ({', '.join(done_days[-10:])})" if done_days else ""))
    return "\n".join(lines)


def finance_text(start: str, end: str) -> str:
    data = finance_between(start, end)
    currency = data.get("currency", "TRY")
    txs = data.get("transactions", [])
    if not txs:
        return f"{start} – {end}: Planner finansında işlem yok."
    totals = data.get("totals") or {}
    lines = [
        f"Planner finansı ({start} – {end}, {currency}): gelir {totals.get('income', 0):,.2f}, gider {totals.get('expense', 0):,.2f}",
    ]
    for t in txs[-60:]:
        sign = "+" if t["type"] == "income" else "-"
        desc = f" — {t['description']}" if t.get("description") else ""
        lines.append(f"- {t['date']}: {sign}{t['amount']:,.2f} {t.get('categoryLabel') or ''}{desc} (id: {t['id']})")
    return "\n".join(lines)
