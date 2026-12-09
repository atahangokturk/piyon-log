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

import os
from dataclasses import dataclass, field
from datetime import date

import ai
import ai_client
import chat
import collector
import config
import db
import digest
import journal
import memory
import notes
import planner


class BadRequest(Exception):
    pass


@dataclass
class Request:
    query: dict = field(default_factory=dict)  # her anahtar için ilk değer
    body: dict = field(default_factory=dict)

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


# Kullanıcıya gösterilecek hatalar: {"ok": false, "error": str(e)}
USER_ERRORS = (ai_client.AiError, planner.PlannerError, ValueError)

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


# Masaüstü uygulaması (piyon_log.py) pencereyi gösterme işlevini kaydeder;
# ikinci kez başlatılan kopya bu yolla çalışan pencereyi açar.
_show_window_handler = None


def set_show_window_handler(handler):
    global _show_window_handler
    _show_window_handler = handler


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
    if _show_window_handler is None:
        return {"ok": False}
    _show_window_handler()
    return {"ok": True}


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
    return {"ok": True, "report": ai.summarize(str(req.body.get("kind", "day")), req.need_date("date"))}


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


@post("/api/planner/task")
def create_planner_task(req: Request):
    due = req.need_date("due_date") if req.body.get("due_date") else None
    task = planner.create_task(str(req.need("title")), due, str(req.body.get("description", "")))
    return {"ok": True, "task": task}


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


@post("/api/chat/delete")
def chat_delete(req: Request):
    chat.delete_session(req.need_int("session_id"))
    return {"ok": True}


@post("/api/chat/proposal")
def chat_proposal(req: Request):
    return {"ok": True, **chat.add_proposal_to_planner(req.need_int("message_id"), req.need_int("index"))}
