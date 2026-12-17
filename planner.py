"""
Piyon Log - Piyon Planner bağlantısı (iki yönlü).

Piyon Planner'ın REST API'si (piyon-api) üzerinden:
- görevleri okur: Günlük'te geçmiş/gelecek günlerin kartlarında ve yapay
  zekânın "plan neydi, ne oldu" karşılaştırmasında kullanılır;
- görev yazar: Günlük'ten ekleme, düzenleme (başlık, açıklama, tarih,
  öncelik, sütun), tamamlama ve silme; sohbetten ve plan önerilerinden
  "Planner'a ekle". Açıklamalar Planner'da HTML'dir (TinyMCE).
Alışkanlık, odak ve finans verisi planner_life.py'dedir.

Bağlantı kullanıcıya özeldir ve tek tıkla kurulur (OAuth'un yerel uygulama
deseni, PKCE ile):
  1. Ayarlar'da "Planner'a bağlan" -> start_connect(): tarayıcıda Planner'ın
     /connect sayfası açılır (doğrulayıcının yalnızca özeti gider).
  2. Kullanıcı Planner'da "İzin ver"e basar; tarayıcı tek kullanımlık kodu
     bu bilgisayardaki panele getirir (/api/planner/callback).
  3. finish_connect(): kod, burada saklanan doğrulayıcıyla kalıcı anahtara
     çevrilir (bkz. piyon-api src/app-tokens.js).
Anahtar yalnızca bu kullanıcının panolarına erişir; şifreli veritabanında
saklanır, panele geri gönderilmez. Planner adresi değişirse anahtar silinir
(anahtar yalnızca onu veren sunucuya gönderilir).

İzin kapsamı: "full" (görevlerde her şey + alışkanlık, odak, finans) ya da
1.4'te kurulan bağlantıların "basic"i (görev okuma + ekleme). Eski
bağlantıyla tam izin isteyen bir işlem yapılırsa Planner 403 döner; panel
kullanıcıya yeniden bağlanmasını söyler (public_config needs_reconnect).
"""

import base64
import hashlib
import html
import re
import secrets
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urlencode

import requests

import db

DEFAULT_API_URL = "https://api.planner.piyon.co"
DEFAULT_WEB_URL = "https://planner.piyon.co"
APP_ID = "piyon-log"  # Planner'daki bağlı uygulama adı
DEFAULT_COLUMNS = ["ToDo", "In Progress", "Completed"]
DONE_NAMES = {"completed", "done", "tamamlandi", "tamamlanan", "bitti", "bitenler", "biten"}
CACHE_TTL_S = 60
TIMEOUT_S = 15
CONNECT_TTL_S = 10 * 60  # "İzin ver"in beklendiği süre
SOURCE_TAG = "piyon-log"
FULL_SCOPE = "full"
RECONNECT_TEXT = (
    "Bu işlem için Piyon Planner'a yeni izinlerle bağlanman gerekiyor: "
    "Ayarlar → Piyon Planner → Bağlantıyı kes, sonra yeniden Planner'a bağlan."
)

_SETTING_PREFIX = "planner."


class PlannerError(Exception):
    """Kullanıcıya olduğu gibi gösterilebilecek, Türkçe hata mesajı taşır."""


# --- ayarlar ---


@dataclass
class PlannerConfig:
    api_url: str = DEFAULT_API_URL
    web_url: str = DEFAULT_WEB_URL
    token: str = ""
    user_id: str = ""
    email: str = ""
    board_id: str = ""  # boşsa kişisel pano: main_<user_id>
    scope: str = ""  # "full" ya da eski bağlantının "basic"i (boşsa bilinmiyor: eski)

    @property
    def configured(self) -> bool:
        return bool(self.api_url and self.token and self.user_id)

    @property
    def effective_board_id(self) -> str:
        return self.board_id or f"main_{self.user_id}"

    @property
    def full_access(self) -> bool:
        return self.configured and self.scope == FULL_SCOPE


def load_config() -> PlannerConfig:
    raw = db.get_settings(_SETTING_PREFIX)
    return PlannerConfig(
        api_url=raw.get("planner.api_url") or DEFAULT_API_URL,
        web_url=raw.get("planner.web_url") or DEFAULT_WEB_URL,
        token=raw.get("planner.token", ""),
        user_id=raw.get("planner.user_id", ""),
        email=raw.get("planner.email", ""),
        board_id=raw.get("planner.board_id", ""),
        scope=raw.get("planner.scope", ""),
    )


def is_configured() -> bool:
    return load_config().configured


def public_config() -> dict:
    """Panele giden ayarlar: anahtarın kendisi hiçbir zaman gönderilmez."""
    cfg = load_config()
    return {
        "api_url": cfg.api_url,
        "web_url": cfg.web_url,
        "configured": cfg.configured,
        "email": cfg.email if cfg.configured else "",
        "board_id": cfg.effective_board_id if cfg.configured else "",
        "full_access": cfg.full_access,
        "needs_reconnect": cfg.configured and not cfg.full_access,
        "connect_error": _connect_error["text"],  # son "Planner'a bağlan" denemesi neden olmadı
    }


_NOT_CONNECTED = {"planner.token": "", "planner.user_id": "", "planner.email": "", "planner.board_id": "", "planner.scope": ""}


def _clean_url(value, default: str) -> str:
    url = str(value or default).strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise PlannerError("Adres http:// veya https:// ile başlamalı.")
    return url


def save_config(data: dict):
    """Pano seçimi ya da (Gelişmiş) Planner adresleri. Adres değişirse bağlantı kesilir."""
    cfg = load_config()
    values = {}
    if "board_id" in data:
        if not cfg.configured:
            raise PlannerError("Önce Planner'a bağlan.")
        values["planner.board_id"] = str(data.get("board_id") or "").strip()
    if "api_url" in data or "web_url" in data:
        api_url = _clean_url(data.get("api_url", cfg.api_url), DEFAULT_API_URL)
        web_url = _clean_url(data.get("web_url", cfg.web_url), DEFAULT_WEB_URL)
        values.update({"planner.api_url": api_url, "planner.web_url": web_url})
        if api_url != cfg.api_url:
            values.update(_NOT_CONNECTED)  # anahtar başka bir sunucuya gitmesin
    if values:
        db.set_settings(values)
    _cache.clear()


# --- HTTP ---


def _error_text(response) -> str:
    try:
        message = (response.json() or {}).get("error")
    except ValueError:
        message = None
    return f"Piyon Planner: {message}" if message else f"Piyon Planner hata döndürdü ({response.status_code})."


def _request(cfg: PlannerConfig, method: str, path: str, *, auth: bool = True, **kwargs):
    if auth and not cfg.configured:
        raise PlannerError("Piyon Planner bağlı değil (Ayarlar → Piyon Planner → Planner'a bağlan).")
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = f"Bearer {cfg.token}"
    try:
        response = requests.request(method, cfg.api_url + path, headers=headers, timeout=TIMEOUT_S, **kwargs)
    except requests.RequestException:
        raise PlannerError(f"Piyon Planner'a ulaşılamadı ({cfg.api_url}).") from None
    if response.status_code == 401 and auth:
        raise PlannerError("Piyon Planner bağlantısı geçersiz ya da Planner'dan kesilmiş. Ayarlar'dan yeniden bağlan.")
    if response.status_code == 403 and auth and _wants_reconnect(response):
        db.set_settings({"planner.scope": "basic"})
        raise PlannerError(RECONNECT_TEXT)
    if not response.ok:
        raise PlannerError(_error_text(response))
    try:
        return response.json()
    except ValueError:
        raise PlannerError("Piyon Planner'dan beklenmeyen yanıt geldi.") from None


def _wants_reconnect(response) -> bool:
    try:
        return bool((response.json() or {}).get("reconnect"))
    except ValueError:
        return False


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


# --- bağlanma ---

_pending: dict[str, tuple[str, float]] = {}  # state -> (doğrulayıcı, son geçerlilik)
_pending_lock = threading.Lock()
_connect_error = {"text": ""}  # Ayarlar bekliyorken neden bağlanılamadığını görsün


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def start_connect(callback_url: str) -> str:
    """Tarayıcıda açılacak Planner onay adresi. Doğrulayıcı burada kalır."""
    cfg = load_config()
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    now = time.time()
    with _pending_lock:
        for key in [k for k, (_, until) in _pending.items() if until < now]:
            del _pending[key]
        _pending[state] = (verifier, now + CONNECT_TTL_S)
    _connect_error["text"] = ""
    query = urlencode(
        {
            "app": APP_ID,
            "name": f"Piyon Log · {socket.gethostname()}",  # Planner'daki listede hangi bilgisayar olduğu görünsün
            "callback": callback_url,
            "challenge": _challenge(verifier),
            "state": state,
        }
    )
    return f"{cfg.web_url}/connect?{query}"


def finish_connect(state: str, code: str, error: str = "") -> str:
    """Planner'dan dönen kodu anahtara çevirip kaydeder; bağlanan hesabı döner."""
    with _pending_lock:
        entry = _pending.pop(state or "", None)
    if entry is None or entry[1] < time.time():
        raise PlannerError("Bu bağlantı isteği geçersiz ya da süresi dolmuş. Piyon Log'da yeniden \"Planner'a bağlan\"a bas.")
    try:
        token, user_id, email, scope = _exchange(entry[0], code, error)
    except PlannerError as e:
        _connect_error["text"] = str(e)
        raise
    cfg = load_config()
    # planner.api_key: 1.4 öncesinin paylaşılan anahtarı; artık kullanılmıyor, saklanmasın
    values = {"planner.token": token, "planner.user_id": user_id, "planner.email": email, "planner.scope": scope, "planner.api_key": ""}
    if user_id != cfg.user_id:
        values["planner.board_id"] = ""  # başka hesap: kişisel panodan başla
    db.set_settings(values)
    _cache.clear()
    return email or user_id


def _exchange(verifier: str, code: str, error: str) -> tuple[str, str, str, str]:
    if error:
        raise PlannerError("Bağlantı Planner'da onaylanmadı.")
    if not code:
        raise PlannerError("Planner'dan bağlantı kodu gelmedi.")
    data = _request(load_config(), "POST", "/connect/exchange", auth=False, json={"code": code, "verifier": verifier})
    token, user_id = (data or {}).get("token"), (data or {}).get("userId")
    if not token or not user_id:
        raise PlannerError("Piyon Planner'dan beklenmeyen yanıt geldi.")
    return token, user_id, (data or {}).get("email") or "", (data or {}).get("scope") or "basic"


def disconnect():
    """Bağlantıyı keser: anahtar Planner'da iptal edilir ve buradan silinir."""
    cfg = load_config()
    if cfg.configured:
        try:
            _request(cfg, "POST", "/app/disconnect")
        except PlannerError:
            pass  # Planner'a ulaşılamasa da buradaki anahtar silinir
    db.set_settings(_NOT_CONNECTED)
    _cache.clear()


def boards() -> list[dict]:
    """Kullanıcının erişebildiği panolar (Ayarlar'daki pano seçimi için)."""
    cfg = load_config()
    data = _request(cfg, "GET", "/app/me")
    scope = (data or {}).get("scope") or "basic"
    if scope != cfg.scope:
        db.set_settings({"planner.scope": scope})
    return [
        {"id": b.get("id"), "name": b.get("name") or b.get("id"), "type": b.get("type"), "role": b.get("role")}
        for b in (data or {}).get("boards", [])
    ]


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


def _is_done(status: str, columns: list[str]) -> bool:
    norm = _normalize(status)
    if norm in DONE_NAMES:
        return True
    return len(columns) > 1 and status == columns[-1] and any(_normalize(columns[-1]).startswith(n) for n in DONE_NAMES)


# --- açıklama: Planner'da HTML (TinyMCE) ---

_BLOCK_END = re.compile(r"</(p|div|li|h[1-6]|blockquote|tr|pre)\s*>|<br\s*/?>", re.I)
_LIST_ITEM = re.compile(r"<li[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")


def html_to_text(value: str) -> str:
    """Açıklamanın düz metni (yapay zekâ ve önizleme için): satırlar korunur."""
    text = _BLOCK_END.sub("\n", value or "")
    text = _LIST_ITEM.sub("- ", text)
    text = html.unescape(_TAG.sub("", text)).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def text_to_html(value: str) -> str:
    """Düz metni Planner'ın beklediği HTML paragraflarına çevirir; zaten HTML ise dokunmaz."""
    text = (value or "").strip()
    if not text or re.match(r"^\s*<(p|div|ul|ol|h[1-6]|table|blockquote)[\s>]", text, re.I):
        return text
    return "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines() if line.strip())


def _to_task(raw: dict, columns: list[str]) -> dict:
    status = raw.get("status") or ""
    description = raw.get("description") or ""
    status_norm = _normalize(status)
    archived = bool(
        raw.get("archived")
        or raw.get("archivedAt")
        or raw.get("isArchived")
        or status_norm in ("archived", "arsiv", "arsivlendi", "arsivlenen")
    )
    deleted = bool(raw.get("deleted"))
    completed_flag = raw.get("completed") in (1, True, "1", "true")
    done = _is_done(status, columns) or completed_flag
    return {
        "archived": archived,
        "deleted": deleted,
        "id": raw.get("id"),
        "title": raw.get("title") or "",
        "description": description,
        "description_text": html_to_text(description),
        "status": status,
        "done": done,
        "priority": raw.get("priority"),
        "due_date": _local_date(raw.get("dueDate")),
        "tags": raw.get("tags") or [],
    }


def brief(task: dict, chars: int = 280) -> dict:
    """Panele giden kısa hâli: açıklamanın HTML'i yerine düz metin önizlemesi.
    Tam açıklama, görev açılınca get_task ile alınır."""
    text = task.get("description_text") or ""
    out = {k: v for k, v in task.items() if k not in ("description", "description_text")}
    out["preview"] = text[:chars] + ("…" if len(text) > chars else "")
    out["has_description"] = bool(text)
    return out


def _load_tasks() -> dict:
    """Panonun sıralı sütunları ve görevleri. Silinenler alınmaz; arşivdekilerden
    yalnızca tamamlananlar geçmiş günlerde görünsün diye tutulur, arşivlenmiş
    açık görevler asla gecikmiş listesine girmez."""
    cfg = load_config()
    data = _request(cfg, "GET", "/app/tasks", params={"boardId": cfg.effective_board_id, "includeArchived": "true"}) or {}
    columns = data.get("columns") or DEFAULT_COLUMNS
    tasks = [_to_task(r, columns) for r in data.get("tasks", []) if not r.get("parentTaskId")]
    return {"columns": columns, "tasks": [t for t in tasks if not t["deleted"] and (t["done"] or not t["archived"])]}


def all_tasks() -> list[dict]:
    return _cache.get(_load_tasks)["tasks"]


def columns() -> list[str]:
    """Panonun sütunları, sırasıyla (görev düzenleyicideki "sütun" seçimi için)."""
    return _cache.get(_load_tasks)["columns"]


def get_task(task_id: str, fresh: bool = False) -> dict:
    """Görev; fresh=True ise önbellek atlanır (üstüne yazmadan önce son hâli okunur)."""
    if fresh:
        _cache.clear()
    for t in all_tasks():
        if t["id"] == task_id:
            return t
    raise PlannerError("Görev bulunamadı (Planner'da silinmiş ya da taşınmış olabilir).")


def search_tasks(text: str, limit: int = 30) -> list[dict]:
    """Başlıkta ya da açıklamada geçen görevler (büyük/küçük harf ve Türkçe harf duyarsız)."""
    needle = _normalize(text)
    if not needle:
        return []
    hits = [t for t in all_tasks() if needle in _normalize(t["title"]) or needle in _normalize(t["description_text"])]
    return hits[:limit]


def tasks_between(start: str, end: str) -> list[dict]:
    """Son tarihi [start, end] aralığında olan görevler."""
    return [t for t in all_tasks() if t["due_date"] and start <= t["due_date"] <= end]


def open_overdue(today: str | None = None) -> list[dict]:
    today = today or date.today().isoformat()
    return [t for t in all_tasks() if t["due_date"] and t["due_date"] < today and not t["done"] and not t["archived"]]


def open_undated(limit: int = 20) -> list[dict]:
    return [t for t in all_tasks() if not t["due_date"] and not t["done"] and not t["archived"]][:limit]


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
        result["overdue"] = [brief(t) for t in open_overdue()]
        result["undated"] = [brief(t) for t in open_undated()]
    except PlannerError as e:
        result["error"] = str(e)
    return result


def create_task(title: str, due_date: str | None = None, description: str = "", priority: int = 5) -> dict:
    """Planner'da yeni görev açar. Sütunu (panonun ilk sütunu) ve sırayı Planner seçer."""
    title = (title or "").strip()
    if not title:
        raise PlannerError("Görev başlığı boş olamaz.")
    if due_date:
        date.fromisoformat(due_date)  # geçersizse ValueError
    cfg = load_config()
    payload = {
        "boardId": cfg.effective_board_id,
        "title": title[:300],
        "description": text_to_html(description[:4000]),
        "priority": int(priority or 5),
        "dueDate": due_date,
        "tags": [SOURCE_TAG],
    }
    created = _request(cfg, "POST", "/app/tasks", json=payload)
    _cache.clear()
    return _to_task(created, DEFAULT_COLUMNS)


_EDITABLE = {"title": "title", "description": "description", "due_date": "dueDate", "priority": "priority", "status": "status", "done": "done"}


def update_task(task_id: str, fields: dict) -> dict:
    """Görevi düzenler: başlık, açıklama (HTML), son tarih (boş = tarihsiz), öncelik (1-10),
    sütun (status) ya da bitti (done). Yalnızca verilen alanlar değişir."""
    body = {}
    for key, api_key in _EDITABLE.items():
        if key not in fields:
            continue
        value = fields[key]
        if key == "title":
            value = str(value or "").strip()
            if not value:
                raise PlannerError("Görev başlığı boş olamaz.")
            value = value[:300]
        elif key == "description":
            value = str(value or "")
        elif key == "due_date":
            value = date.fromisoformat(str(value)).isoformat() if value else None  # geçersizse ValueError
        elif key == "priority":
            value = min(10, max(1, int(value or 5)))
        elif key == "status":
            value = str(value or "")
            if value not in columns():
                raise PlannerError("Panoda böyle bir sütun yok.")
        elif key == "done":
            value = bool(value)
        body[api_key] = value
    if not body:
        raise PlannerError("Değişecek bir şey yok.")
    updated = _request(load_config(), "PATCH", f"/app/tasks/{task_id}", json=body)
    _cache.clear()
    return _to_task(updated, columns())


def delete_task(task_id: str):
    """Görevi siler (Planner'da da silinir)."""
    _request(load_config(), "DELETE", f"/app/tasks/{task_id}")
    _cache.clear()


def test_connection() -> str:
    _cache.clear()
    tasks = all_tasks()
    open_count = sum(1 for t in tasks if not t["done"])
    return f"Bağlantı çalışıyor: panoda {len(tasks)} görev, {open_count} açık."


def task_line(task: dict, description_chars: int = 0, with_id: bool = False) -> str:
    """Modele verilecek görev özeti; istenirse açıklamanın başı (düz metin) ve kimliği de
    (sohbet görevi değiştirmeyi önerirken kimliği kullanır)."""
    state = "✓" if task["done"] else "☐"
    due = f" (son tarih {task['due_date']})" if task["due_date"] else ""
    line = f"{state} {task['title']} [{task['status']}]{due}"
    if with_id:
        line += f" (id: {task['id']})"
    text = task.get("description_text") or ""
    if description_chars and text:
        snippet = text[:description_chars].replace("\n", " / ")
        line += f"\n    açıklama: {snippet}{'…' if len(text) > description_chars else ''}"
    return line
