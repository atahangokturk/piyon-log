"""
Piyon Log - Piyon Planner bağlantısı (iki yönlü).

Piyon Planner'ın REST API'si (piyon-api) üzerinden:
- görevleri okur: Günlük'te geçmiş/gelecek günlerin kartlarında ve yapay
  zekânın "plan neydi, ne oldu" karşılaştırmasında kullanılır;
- görev yazar: sohbetten ve yapay zekâ plan önerilerinden "Planner'a ekle".

API tek bir paylaşılan anahtarla (`x-api-key`) korunur; veri pano kimliği
(`boardId`) ile ayrılır. Kişisel pano kimliği Planner'da `main_<uid>`
biçimindedir. Ayarlar (adres, anahtar, kullanıcı kimliği) şifreli
veritabanında saklanır.

Görev durumu (status) Planner'da pano sütununun ADIDIR; sütunlarla
eşleşmeyen bir durum yazılırsa görev panoda görünmez. Bu yüzden yeni
görevler her zaman panonun ilk sütununa yazılır (bkz. _first_column).
"""

import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime

import requests

import db

DEFAULT_API_URL = "https://api.planner.piyon.co"
DEFAULT_COLUMNS = ["ToDo", "In Progress", "Completed"]
DONE_NAMES = {"completed", "done", "tamamlandi", "tamamlanan", "bitti", "bitenler", "biten"}
CACHE_TTL_S = 60
TIMEOUT_S = 15
SOURCE_TAG = "piyon-log"

_SETTING_PREFIX = "planner."


class PlannerError(Exception):
    """Kullanıcıya olduğu gibi gösterilebilecek, Türkçe hata mesajı taşır."""


# --- ayarlar ---


@dataclass
class PlannerConfig:
    api_url: str = DEFAULT_API_URL
    api_key: str = ""
    user_id: str = ""
    board_id: str = ""  # boşsa kişisel pano: main_<user_id>

    @property
    def configured(self) -> bool:
        return bool(self.api_url and self.api_key and self.user_id)

    @property
    def effective_board_id(self) -> str:
        return self.board_id or f"main_{self.user_id}"


def load_config() -> PlannerConfig:
    raw = db.get_settings(_SETTING_PREFIX)
    return PlannerConfig(
        api_url=raw.get("planner.api_url") or DEFAULT_API_URL,
        api_key=raw.get("planner.api_key", ""),
        user_id=raw.get("planner.user_id", ""),
        board_id=raw.get("planner.board_id", ""),
    )


def is_configured() -> bool:
    return load_config().configured


def public_config() -> dict:
    cfg = load_config()
    return {
        "api_url": cfg.api_url,
        "user_id": cfg.user_id,
        "board_id": cfg.board_id,
        "effective_board_id": cfg.effective_board_id if cfg.user_id else "",
        "has_key": bool(cfg.api_key),
        "configured": cfg.configured,
    }


def save_config(data: dict):
    api_url = str(data.get("api_url") or DEFAULT_API_URL).strip().rstrip("/")
    if not api_url.startswith(("http://", "https://")):
        raise PlannerError("Adres http:// veya https:// ile başlamalı.")
    values = {
        "planner.api_url": api_url,
        "planner.user_id": str(data.get("user_id", "")).strip(),
        "planner.board_id": str(data.get("board_id", "")).strip(),
    }
    api_key = str(data.get("api_key") or "").strip()
    if data.get("clear_key"):
        values["planner.api_key"] = ""
    elif api_key:
        values["planner.api_key"] = api_key
    db.set_settings(values)
    _cache.clear()


# --- HTTP ---


def _request(cfg: PlannerConfig, method: str, path: str, **kwargs):
    if not cfg.configured:
        raise PlannerError("Piyon Planner bağlantısı ayarlanmadı (Ayarlar sayfası).")
    try:
        response = requests.request(
            method,
            cfg.api_url + path,
            headers={"x-api-key": cfg.api_key, "Content-Type": "application/json"},
            timeout=TIMEOUT_S,
            **kwargs,
        )
    except requests.RequestException:
        raise PlannerError(f"Piyon Planner'a ulaşılamadı ({cfg.api_url}).") from None
    if response.status_code == 401:
        raise PlannerError("Piyon Planner API anahtarı geçersiz.")
    if not response.ok:
        raise PlannerError(f"Piyon Planner hata döndürdü ({response.status_code}).")
    try:
        return response.json()
    except ValueError:
        raise PlannerError("Piyon Planner'dan beklenmeyen yanıt geldi.") from None


class _Cache:
    """Panel her birkaç saniyede bir istek attığı için görevler kısa süre önbellekte tutulur."""

    def __init__(self):
        self._lock = threading.Lock()
        self._value = None
        self._at = 0.0

    def get(self, loader):
        with self._lock:
            if self._value is not None and time.time() - self._at < CACHE_TTL_S:
                return self._value
        value = loader()
        with self._lock:
            self._value, self._at = value, time.time()
        return value

    def clear(self):
        with self._lock:
            self._value = None


_cache = _Cache()


# --- görevler ---


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower().replace("ı", "i"))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).strip()


def _local_date(value) -> str | None:
    """Planner'ın DATE alanını (JSON'da UTC zaman damgası) yerel güne çevirir."""
    if not value:
        return None
    text = str(value)
    if len(text) == 10:
        return text
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone().date().isoformat()
    except ValueError:
        return text[:10]


def _columns(cfg: PlannerConfig) -> list[str]:
    data = _request(cfg, "GET", f"/columns/{cfg.user_id}/{cfg.effective_board_id}")
    columns = (data or {}).get("columns")
    if not columns:
        return DEFAULT_COLUMNS
    if isinstance(columns, dict):
        return [name for name, _meta in sorted(columns.items(), key=lambda kv: (kv[1] or {}).get("order", 0))]
    return [c.get("name") if isinstance(c, dict) else str(c) for c in columns]


def _is_done(status: str, columns: list[str]) -> bool:
    norm = _normalize(status)
    if norm in DONE_NAMES:
        return True
    return len(columns) > 1 and status == columns[-1] and any(_normalize(columns[-1]).startswith(n) for n in DONE_NAMES)


def _to_task(raw: dict, columns: list[str]) -> dict:
    status = raw.get("status") or ""
    return {
        "id": raw.get("id"),
        "title": raw.get("title") or "",
        "description": raw.get("description") or "",
        "status": status,
        "done": _is_done(status, columns),
        "priority": raw.get("priority"),
        "due_date": _local_date(raw.get("dueDate")),
        "tags": raw.get("tags") or [],
    }


def _load_tasks() -> dict:
    cfg = load_config()
    columns = _columns(cfg)
    rows = _request(cfg, "GET", "/tasks", params={"boardId": cfg.effective_board_id})
    tasks = [_to_task(r, columns) for r in rows if not r.get("parentTaskId")]
    return {"columns": columns, "tasks": tasks}


def all_tasks() -> list[dict]:
    return _cache.get(_load_tasks)["tasks"]


def tasks_between(start: str, end: str) -> list[dict]:
    """Son tarihi [start, end] aralığında olan görevler."""
    return [t for t in all_tasks() if t["due_date"] and start <= t["due_date"] <= end]


def open_overdue(today: str | None = None) -> list[dict]:
    today = today or date.today().isoformat()
    return [t for t in all_tasks() if t["due_date"] and t["due_date"] < today and not t["done"]]


def open_undated(limit: int = 20) -> list[dict]:
    return [t for t in all_tasks() if not t["due_date"] and not t["done"]][:limit]


def safe_tasks_between(start: str, end: str) -> tuple[list[dict], str | None]:
    """Panel için: Planner kapalı/erişilemezse sayfa bozulmasın, hata metni dönsün."""
    if not is_configured():
        return [], None
    try:
        return tasks_between(start, end), None
    except PlannerError as e:
        return [], str(e)


def safe_overview() -> dict:
    """Günlüğün "Gelecek" sütunu için: gecikmiş ve tarihsiz açık görevler."""
    result = {"connected": is_configured(), "error": None, "overdue": [], "undated": []}
    if not result["connected"]:
        return result
    try:
        result["overdue"] = open_overdue()
        result["undated"] = open_undated()
    except PlannerError as e:
        result["error"] = str(e)
    return result


def create_task(title: str, due_date: str | None = None, description: str = "", priority: int = 5) -> dict:
    """Planner'da panonun ilk sütununa yeni bir görev açar."""
    title = (title or "").strip()
    if not title:
        raise PlannerError("Görev başlığı boş olamaz.")
    if due_date:
        date.fromisoformat(due_date)  # geçersizse ValueError
    cfg = load_config()
    columns = _cache.get(_load_tasks)["columns"]
    payload = {
        "id": str(uuid.uuid4()),
        "boardId": cfg.effective_board_id,
        "title": title[:300],
        "description": description[:4000],
        "status": columns[0] if columns else DEFAULT_COLUMNS[0],
        "priority": int(priority or 5),
        "dueDate": due_date,
        "tags": [SOURCE_TAG],
        "order": time.time(),  # sütunun sonuna
    }
    created = _request(cfg, "POST", "/tasks", json=payload)
    _cache.clear()
    return _to_task(created, columns)


def test_connection() -> str:
    _cache.clear()
    tasks = all_tasks()
    open_count = sum(1 for t in tasks if not t["done"])
    return f"Bağlandı: {len(tasks)} görev ({open_count} açık), pano {load_config().effective_board_id}"


def task_line(task: dict) -> str:
    """Modele verilecek tek satırlık görev özeti."""
    state = "✓" if task["done"] else "☐"
    due = f" (son tarih {task['due_date']})" if task["due_date"] else ""
    return f"{state} {task['title']} [{task['status']}]{due}"
