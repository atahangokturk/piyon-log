"""
Piyon Log - panelin HTTP API uç noktaları.

Her uç nokta, bir `Request` alıp JSON'a çevrilecek bir sözlük (veya `Raw`
yanıt) döndüren küçük bir fonksiyondur ve `@get` / `@post` ile adresine
bağlanır. HTTP ayrıntıları (güvenlik, statik dosyalar, yanıt yazma)
ui_server.py'dedir; iş mantığı ilgili modüldedir (db, ai, chat, ...).

Hata sözleşmesi:
- Geçersiz istek -> BadRequest -> HTTP 400.
- Kullanıcıya gösterilecek alan hatası (yapay zekâ / Planner / doğrulama)
  -> HTTP 200 + {"ok": false, "error": "..."}; panel mesajı olduğu gibi gösterir.
"""

import html
import os
import threading
import webbrowser
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

import ai
import ai_client
import backup
import chat
import collector
import config
import db
import digest
import gdrive
import journal
import memory
import message_sources
import notes
import planner
import planner_bridge
import planner_life


class BadRequest(Exception):
    pass


@dataclass
class Request:
    query: dict = field(default_factory=dict)  # her anahtar için ilk değer
    body: dict = field(default_factory=dict)
    host: str = ""  # ui_server'ın doğruladığı Host başlığı (ör. 127.0.0.1:8420)

    def q(self, name: str, default=None):
        return self.query.get(name, default)

    def need(self, name: str):
        """Gövdeden zorunlu alan; yoksa 400."""
        if name not in self.body:
            raise BadRequest(name)
        return self.body[name]

    def need_int(self, name: str) -> int:
        try:
            return int(self.need(name))
        except (TypeError, ValueError):
            raise BadRequest(name) from None

    def need_date(self, name: str, source: str = "body") -> str:
        value = self.body.get(name) if source == "body" else self.query.get(name)
        try:
            return date.fromisoformat(str(value)).isoformat()
        except (TypeError, ValueError):
            raise BadRequest(name) from None


@dataclass
class Raw:
    """JSON olmayan yanıt (ör. markdown dosyası indirme)."""

    body: bytes
    content_type: str
    headers: dict = field(default_factory=dict)


@dataclass
class Stream:
    """Sunucudan tarayıcıya canlı olay akışı (SSE; bkz. ui_server.py)."""

    events: Iterator[dict]


# Kullanıcıya gösterilecek hatalar: {"ok": false, "error": str(e)}
USER_ERRORS = (ai_client.AiError, planner.PlannerError, backup.BackupError, gdrive.DriveError, ValueError)

GET_ROUTES: dict = {}
POST_ROUTES: dict = {}


def get(path):
    def register(fn):
        GET_ROUTES[path] = fn
        return fn

    return register


def post(path):
    def register(fn):
        POST_ROUTES[path] = fn
        return fn

    return register


def _today() -> str:
    return date.today().isoformat()


# Masaüstü uygulaması (piyon_log.py) pencereyi gösterme, uygulamadan
# düzgünce çıkma ve yeniden başlama işlevlerini kaydeder: ikinci kez
# başlatılan kopya pencereyi böyle açar; yeni sürüm kurulmadan önce çalışan
# kopya böyle kapatılır (açık oturum veritabanına yazılarak); geri yüklenen
# yedek yeniden başlayınca uygulanır.
_desktop = {"show": None, "quit": None, "restart": None, "notify": None}


def set_desktop_handlers(show=None, quit=None, restart=None, notify=None):
    _desktop["show"] = show
    _desktop["quit"] = quit
    _desktop["restart"] = restart
    _desktop["notify"] = notify


# --- günün kayıtları ---


@get("/api/today")
def today(req: Request):
    date_str = req.q("date", _today())
    sessions = db.get_sessions_for_day(date_str)
    return {
        "date": date_str,
        "sessions": sessions,
        "project_totals": db.get_project_totals(date_str),
        "app_totals": db.get_app_totals(date_str),
        "toplam_sure": sum(s["duration_s"] for s in sessions),
        **digest.compute_focus(sessions),
    }


@get("/api/current")
def current(_req: Request):
    state = collector.get_current_state()
    return {"active": state is not None, "current": state}


@get("/api/search")
def search(req: Request):
    query = (req.q("q") or "").strip()
    project = (req.q("project") or "").strip()
    app = (req.q("app") or "").strip()
    if not query and not project and not app:
        return {"query": "", "sessions": []}
    sessions = db.search_sessions(query=query or None, project=project or None, app=app or None)
    return {"query": query, "project": project, "app": app, "sessions": sessions}


@post("/api/session/update")
def update_session(req: Request):
    project = (req.body.get("project") or "").strip() or None
    db.update_session_project(req.need_int("id"), project)
    return {"ok": True}


@get("/api/report.md")
def report_md(req: Request):
    date_str = req.q("date", _today())
    return Raw(
        digest.generate_report(date_str).encode("utf-8"),
        "text/markdown; charset=utf-8",
        {"Content-Disposition": f'attachment; filename="piyon-log-{date_str}.md"'},
    )


# --- projeler / uygulamalar / analitik ---


@get("/api/projects")
def projects(_req: Request):
    return {"projects": sorted({row["project"] for row in db.get_project_keywords()})}


@get("/api/projects/summary")
def project_summary(_req: Request):
    return {"projects": db.get_project_summary()}


@get("/api/apps/summary")
def app_summary(_req: Request):
    return {"apps": db.get_app_summary()}


@get("/api/daily-totals")
def daily_totals(req: Request):
    return {"days": db.get_daily_totals(int(req.q("days", "30")))}


@get("/api/daily-metrics")
def daily_metrics(req: Request):
    return {"days": db.get_daily_metrics(int(req.q("days", "14")))}


@get("/api/project-keywords")
def project_keywords(_req: Request):
    return {"keywords": db.get_project_keywords()}


@post("/api/project-keywords/add")
def add_project_keyword(req: Request):
    keyword = str(req.need("keyword")).strip()
    project = str(req.need("project")).strip()
    if not keyword or not project:
        raise BadRequest("keyword/project")
    db.add_project_keyword(keyword, project)
    return {"ok": True, "updated": db.apply_keyword_retroactively(keyword, project)}


@post("/api/project-keywords/delete")
def delete_project_keyword(req: Request):
    db.delete_project_keyword(req.need_int("id"))
    return {"ok": True}


# --- uygulama ---


@get("/api/info")
def info(_req: Request):
    return {"version": config.APP_VERSION, "data_dir": str(config.DB_PATH.parent), "encrypted": True}


@post("/api/open-data-folder")
def open_data_folder(_req: Request):
    os.startfile(str(config.DB_PATH.parent))
    return {"ok": True}


@post("/api/window/show")
def show_window(_req: Request):
    if _desktop["show"] is None:
        return {"ok": False}
    _desktop["show"]()
    return {"ok": True}


@post("/api/app/quit")
def quit_app(_req: Request):
    """Uygulamadan tepsideki "Çıkış" gibi çıkar (kurulum öncesi için).
    Yanıt gönderilsin diye çıkış kısa bir gecikmeyle başlar."""
    if _desktop["quit"] is None:
        return {"ok": False}
    threading.Timer(0.3, _desktop["quit"]).start()
    return {"ok": True}


@post("/api/app/restart")
def restart_app(_req: Request):
    """Uygulamayı kapatıp yeniden açar (hazırlanan geri yükleme böyle uygulanır)."""
    if _desktop["restart"] is None:
        raise ValueError("Yeniden başlatma yalnızca masaüstü uygulamasında çalışır; Piyon Log'u kapatıp yeniden aç.")
    threading.Timer(0.3, _desktop["restart"]).start()
    return {"ok": True}


@post("/api/notify")
def send_notify(req: Request):
    """Masaüstü tepsi bildirimi gösterir (ör. Pomodoro süresi dolduğunda)."""
    title = str(req.body.get("title") or "Piyon Log").strip()[:80]
    message = str(req.body.get("message") or "").strip()[:240]
    if not message:
        raise BadRequest("message")
    sent = False
    if _desktop["notify"] is not None:
        try:
            _desktop["notify"](title, message)
            sent = True
        except Exception:
            sent = False
    return {"ok": True, "sent": sent}


# --- yapay zekâ: ayarlar ve özetler ---


@get("/api/ai/config")
def ai_config(_req: Request):
    return ai_client.public_config()


@post("/api/ai/config")
def save_ai_config(req: Request):
    ai_client.save_config(req.body)
    return {"ok": True, **ai_client.public_config()}


@post("/api/ai/options")
def save_ai_options(req: Request):
    ai_client.save_options(req.body)
    return {"ok": True, **ai_client.public_config()}


@get("/api/ai/sources")
def ai_message_sources(_req: Request):
    """Günlük yazısına katılabilecek yazı kaynakları (son 30 gün) ve seçim."""
    selected = list(ai_client.load_config().message_sources)
    return {"sources": message_sources.list_sources(selected), "lookback_days": message_sources.LOOKBACK_DAYS}


@post("/api/ai/test")
def test_ai(_req: Request):
    return {"ok": True, "message": ai_client.test_connection()}


@get("/api/ai/report")
def ai_report(req: Request):
    kind = req.q("kind", "day")
    date_str = req.need_date("date", source="query")
    if kind == "month":
        date_str = ai.month_key_date(date_str)
    return {"report": ai.get_saved(kind, date_str)}


@post("/api/ai/report")
def generate_ai_report(req: Request):
    """Özet (day / week / month) ya da günlük yazısı (diary) üretir."""
    return {"ok": True, "report": ai.generate(str(req.body.get("kind", "day")), req.need_date("date"))}


@post("/api/ai/report/stream")
def stream_ai_report(req: Request):
    """Özet ya da günlük yazısını canlı akışla (SSE) üretir."""
    return Stream(ai.generate_stream(str(req.body.get("kind", "day")), req.need_date("date")))


@post("/api/ai/report/edit")
def edit_ai_report(req: Request):
    report = ai.edit_saved(str(req.body.get("kind", "day")), req.need_date("date"), str(req.need("content")))
    return {"ok": True, "report": report}


@get("/api/ai/plan")
def ai_plan(req: Request):
    return {"plan": ai.get_plan(req.need_date("start", source="query"))}


@post("/api/ai/plan")
def make_ai_plan(req: Request):
    return {"ok": True, "plan": ai.make_plan(req.need_date("start"))}


@post("/api/ai/plan/add")
def add_plan_task(req: Request):
    return {"ok": True, "plan": ai.add_plan_task_to_planner(req.need_date("start"), req.need_int("index"))}


# --- günlük ---


@get("/api/journal/range")
def journal_range(req: Request):
    return journal.range_view(req.need_date("start", source="query"), req.need_date("end", source="query"))


@post("/api/journal/note")
def save_journal_note(req: Request):
    journal.save_note(req.need_date("date"), str(req.body.get("content", "")))
    return {"ok": True}


# --- Piyon Planner ---


@get("/api/planner/config")
def planner_config(_req: Request):
    return planner.public_config()


@post("/api/planner/config")
def save_planner_config(req: Request):
    planner.save_config(req.body)
    return {"ok": True, **planner.public_config()}


@get("/api/planner/overview")
def planner_overview(_req: Request):
    return planner.safe_overview()


@post("/api/planner/test")
def test_planner(_req: Request):
    return {"ok": True, "message": planner.test_connection()}


@post("/api/planner/connect")
def connect_planner(req: Request):
    """"Planner'a bağlan": onay sayfasını varsayılan tarayıcıda açar."""
    url = planner.start_connect(f"http://{req.host}/api/planner/callback")
    webbrowser.open(url)
    return {"ok": True, "url": url}


@get("/api/planner/callback")
def planner_callback(req: Request):
    """Planner'da "İzin ver"den sonra tarayıcı buraya döner (bkz. planner.py)."""
    try:
        account = planner.finish_connect(req.q("state", ""), req.q("code", ""), req.q("error", ""))
    except planner.PlannerError as e:
        page = _callback_page("Bağlantı kurulamadı", str(e), ok=False)
    else:
        page = _callback_page(
            "Piyon Planner bağlandı",
            f"Piyon Log artık {account} hesabındaki görevlerin, alışkanlıkların, odak kayıtların ve finansınla çalışabilir. "
            "Bu sekmeyi kapatıp Piyon Log'a dönebilirsin.",
            ok=True,
        )
        if _desktop["show"] is not None:
            _desktop["show"]()
    return Raw(page.encode("utf-8"), "text/html; charset=utf-8", {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _callback_page(title: str, text: str, ok: bool) -> str:
    color = "#34d399" if ok else "#f87171"
    mark = "✓" if ok else "!"
    # Adres çubuğundaki tek kullanımlık kod geçmişte kalmasın.
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><title>Piyon Log</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0a0b0d; color: #e8eaed;
         font-family: -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 420px; padding: 32px; text-align: center; }}
  .mark {{ width: 56px; height: 56px; margin: 0 auto 16px; border-radius: 50%; display: grid; place-items: center;
          font-size: 26px; font-weight: 700; color: {color}; background: color-mix(in srgb, {color} 15%, transparent); }}
  h1 {{ margin: 0 0 8px; font-size: 20px; }}
  p {{ margin: 0; color: #9aa1a9; line-height: 1.6; font-size: 14px; }}
</style></head>
<body><main><div class="mark">{mark}</div><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></main>
<script>history.replaceState(null, "", location.pathname);</script>
</body></html>"""


@post("/api/planner/disconnect")
def disconnect_planner(_req: Request):
    planner.disconnect()
    return {"ok": True, **planner.public_config()}


@get("/api/planner/boards")
def planner_boards(_req: Request):
    return {"boards": planner.boards()}


@post("/api/planner/task")
def create_planner_task(req: Request):
    due = req.need_date("due_date") if req.body.get("due_date") else None
    task = planner.create_task(str(req.need("title")), due, str(req.body.get("description", "")))
    return {"ok": True, "task": task}


@get("/api/planner/task")
def get_planner_task(req: Request):
    """Görev düzenleyici için: açıklamanın tam HTML'i ve panonun sütunları."""
    task = planner.get_task(str(req.q("id") or ""))
    return {"task": task, "columns": planner.columns(), "full_access": planner.load_config().full_access}


@post("/api/planner/task/update")
def update_planner_task(req: Request):
    fields = req.need("fields")
    if not isinstance(fields, dict):
        raise BadRequest("fields")
    return {"ok": True, "task": planner.update_task(str(req.need("id")), fields)}


@post("/api/planner/task/delete")
def delete_planner_task(req: Request):
    planner.delete_task(str(req.need("id")))
    return {"ok": True}


@post("/api/planner/habit")
def log_planner_habit(req: Request):
    result = planner_life.log_habit(str(req.need("habit_id")), req.need_date("date"), bool(req.need("done")))
    return {"ok": True, "log": result}


@post("/api/planner/money")
def add_planner_money(req: Request):
    tx = planner_life.add_transaction(
        str(req.need("type")),
        req.need("amount"),
        req.need_date("date"),
        str(req.body.get("category", "")),
        str(req.body.get("description", "")),
    )
    return {"ok": True, "transaction": tx}


@post("/api/planner/money/delete")
def delete_planner_money(req: Request):
    planner_life.delete_transaction(str(req.need("id")))
    return {"ok": True}


@get("/api/planner/today")
def planner_today(req: Request):
    """Bugün sayfasındaki canlı Planner pusulası (görev + süre + alışkanlık + aktif pomodoro)."""
    return planner_bridge.today_compass(req.q("date") or None)


@post("/api/planner/focus/start")
def start_planner_focus(req: Request):
    res = planner_life.start_focus(
        req.body.get("task_id"),
        str(req.body.get("task_title") or ""),
        str(req.body.get("mode") or "pomo"),
        req.body.get("duration") or 25,
    )
    return {"ok": True, **res}


@post("/api/planner/focus/pause")
def pause_planner_focus(req: Request):
    paused = req.body.get("paused") if "paused" in req.body else None
    res = planner_life.pause_focus(paused)
    return {"ok": True, **res}


@post("/api/planner/focus/stop")
def stop_planner_focus(req: Request):
    day = req.need_date("date") if req.body.get("date") else None
    res = planner_life.stop_focus(bool(req.body.get("complete")), day)
    return {"ok": True, **res}


@post("/api/planner/close-day")
def close_day_review(req: Request):
    """Günü Kapat: günün kayıtları ile Planner görev/alışkanlıklarını karşılaştırıp öneri çıkarır."""
    return {"ok": True, **planner_bridge.close_day_review(req.need_date("date"))}


@post("/api/planner/close-day/apply")
def apply_close_day(req: Request):
    return {"ok": True, "proposal": planner_bridge.apply_proposal(req.need("proposal"))}


@get("/api/analytics/planner")
def analytics_planner(req: Request):
    try:
        days = int(req.q("days", 14))
    except (TypeError, ValueError):
        days = 14
    return planner_bridge.plan_analytics(days)


# --- notlar ---


@get("/api/notes")
def list_notes(req: Request):
    return {"notes": notes.list_all(req.q("q"))}


@get("/api/notes/item")
def get_note(req: Request):
    kind = req.q("kind", "free")
    try:
        note = notes.get(kind, str(req.q("id")))
    except (TypeError, ValueError):
        raise BadRequest("id") from None
    return {"note": note}


@post("/api/notes/create")
def create_note(req: Request):
    return {"ok": True, "note": notes.create(str(req.body.get("title", "")), str(req.body.get("content", "")))}


@post("/api/notes/update")
def update_note(req: Request):
    notes.update(req.need_int("id"), req.body)
    return {"ok": True}


@post("/api/notes/delete")
def delete_note(req: Request):
    notes.delete(req.need_int("id"))
    return {"ok": True}


# --- hafıza ---


@get("/api/memory")
def list_memory(_req: Request):
    return memory.list_facts()


@post("/api/memory/add")
def add_memory(req: Request):
    memory.add_fact(str(req.need("category")), str(req.need("content")))
    return {"ok": True, **memory.list_facts()}


@post("/api/memory/update")
def update_memory(req: Request):
    memory.update_fact(req.need_int("id"), str(req.need("category")), str(req.need("content")))
    return {"ok": True, **memory.list_facts()}


@post("/api/memory/delete")
def delete_memory(req: Request):
    memory.delete_fact(req.need_int("id"))
    return {"ok": True, **memory.list_facts()}


@post("/api/memory/tidy")
def tidy_memory(_req: Request):
    """Yapay zekânın öğrendiği maddeleri tekrarsız bir listeye toparlar (kullanıcının yazdıkları kalır)."""
    result = memory.tidy()
    return {"ok": True, "tidy": result, **memory.list_facts()}


# --- sohbet ---


@get("/api/chat/sessions")
def chat_sessions(_req: Request):
    return {"sessions": chat.list_sessions()}


@get("/api/chat/messages")
def chat_messages(req: Request):
    try:
        session_id = int(req.q("session"))
    except (TypeError, ValueError):
        raise BadRequest("session") from None
    return {"messages": chat.get_messages(session_id)}


@post("/api/chat/send")
def chat_send(req: Request):
    session_id = req.body.get("session_id")
    return {"ok": True, **chat.send(int(session_id) if session_id else None, str(req.need("text")))}


@post("/api/chat/stream")
def chat_send_stream(req: Request):
    session_id = req.body.get("session_id")
    return Stream(chat.send_stream(int(session_id) if session_id else None, str(req.need("text"))))


@post("/api/chat/delete")
def chat_delete(req: Request):
    chat.delete_session(req.need_int("session_id"))
    return {"ok": True}


@post("/api/chat/proposal")
def chat_proposal(req: Request):
    """Sohbetteki bir öneriyi uygular: görev ekle / düzenle / sil, alışkanlık, para kaydı."""
    return {"ok": True, **chat.apply_proposal(req.need_int("message_id"), req.need_int("index"))}


# --- yedekleme ve Google Drive ---


@get("/api/backup")
def backup_status(_req: Request):
    return backup.status()


@post("/api/backup/password")
def backup_password(req: Request):
    backup.set_password(str(req.need("password")))
    return {"ok": True, **backup.status()}


@post("/api/backup/options")
def backup_options(req: Request):
    backup.set_auto(bool(req.body.get("auto")))
    return {"ok": True, **backup.status()}


@post("/api/backup/run")
def backup_run(_req: Request):
    return {"ok": True, **backup.create_backup()}


@get("/api/backup/drive")
def backup_drive_files(_req: Request):
    return {"files": backup.list_drive()}


@post("/api/backup/restore")
def backup_restore(req: Request):
    """Seçilen yedeği (yerel ya da Drive) bir sonraki açılışta yerine konacak şekilde hazırlar."""
    body = req.body
    backup.stage_restore(str(body.get("password") or ""), str(body.get("name") or ""), str(body.get("drive_id") or ""))
    return {"ok": True, **backup.status()}


@post("/api/backup/restore/cancel")
def backup_restore_cancel(_req: Request):
    backup.cancel_restore()
    return {"ok": True, **backup.status()}


@post("/api/google/client")
def google_client(req: Request):
    gdrive.save_client(str(req.body.get("client_id", "")), str(req.body.get("client_secret", "")))
    return {"ok": True, **backup.status()}


@post("/api/google/connect")
def google_connect(_req: Request):
    """"Google Drive'a bağlan": izin sayfasını varsayılan tarayıcıda açar."""
    gdrive.start_connect()
    return {"ok": True, **backup.status()}


@post("/api/google/disconnect")
def google_disconnect(_req: Request):
    gdrive.disconnect()
    return {"ok": True, **backup.status()}
