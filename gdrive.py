"""
Piyon Log - yedekleri Google Drive'a göndermek.

Bağlanma: kullanıcı Ayarlar'da "Google Drive'a bağlan"a basar; tarayıcıda
Google'ın izin sayfası açılır. İstenen tek izin `drive.file`dır: Piyon Log
Drive'da yalnızca kendi oluşturduğu dosyaları görebilir, başka hiçbir dosyaya
erişemez. İzin verilince Google tarayıcıyı bu bilgisayardaki tek kullanımlık
bir adrese (127.0.0.1, rastgele port; masaüstü uygulamaları için Google'ın
önerdiği yol) geri gönderir; anahtar alınır (PKCE) ve DPAPI ile korunarak
saklanır (crypto_key.protect_text). Anahtar panele gönderilmez.

Drive'a yalnızca parolayla şifrelenmiş yedek dosyaları gider (bkz.
backup.py); Google onları açamaz. Dosyalar "Piyon Log Yedekleri" klasöründe
durur; eskiler silinmez, çöp kutusuna taşınır (Google 30 gün saklar).

Google bağlantısı için bir OAuth istemcisi ("Masaüstü uygulaması") gerekir.
Kullanıcı kendi Google Cloud projesinde oluşturur, kimliğini ve gizli
anahtarını bir kez Ayarlar'a yazar (bkz. README).
"""

import base64
import hashlib
import html
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

import crypto_key
import db

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API_URL = "https://www.googleapis.com/drive/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_NAME = "Piyon Log Yedekleri"
FOLDER_MIME = "application/vnd.google-apps.folder"
CONNECT_TTL_S = 10 * 60  # izin sayfasında beklenen en uzun süre
TIMEOUT_S = 30
UPLOAD_TIMEOUT_S = 600

_SETTING_PREFIX = "google."


class DriveError(Exception):
    """Kullanıcıya gösterilecek Google Drive hatası."""


# --- ayarlar ---


def _settings() -> dict:
    return db.get_settings(_SETTING_PREFIX)


def _client() -> tuple[str, str]:
    s = _settings()
    return s.get("google.client_id", ""), crypto_key.unprotect_text(s.get("google.client_secret")) or ""


def _refresh_token() -> str | None:
    return crypto_key.unprotect_text(_settings().get("google.refresh_token"))


def is_connected() -> bool:
    return bool(_refresh_token())


def public_config() -> dict:
    """Panel için: sırlar yok, yalnızca durum."""
    s = _settings()
    client_id, secret = _client()
    return {
        "client_configured": bool(client_id and secret),
        "client_id": client_id,
        "connected": is_connected(),
        "email": s.get("google.email", ""),
        "connect_error": _connect["error"],
        "waiting": _connect["server"] is not None,
    }


def save_client(client_id: str, client_secret: str):
    """Google Cloud'daki OAuth istemcisinin (masaüstü uygulaması) kimliği ve gizli anahtarı."""
    client_id = (client_id or "").strip()
    client_secret = (client_secret or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise DriveError("İstemci kimliği '...apps.googleusercontent.com' ile bitmeli.")
    if not client_secret:
        raise DriveError("Gizli anahtar boş olamaz.")
    if client_id != _settings().get("google.client_id"):
        disconnect()  # başka istemcinin anahtarı bununla yenilenemez
    db.set_settings({"google.client_id": client_id, "google.client_secret": crypto_key.protect_text(client_secret)})


def disconnect():
    """Google'daki izni geri alır (olmazsa sessizce geçer) ve anahtarı unutur."""
    token = _refresh_token()
    if token:
        try:
            requests.post(REVOKE_URL, data={"token": token}, timeout=10)
        except requests.RequestException:
            pass
    _access["token"], _access["expires"] = None, 0.0
    db.set_settings({"google.refresh_token": "", "google.email": "", "google.folder_id": ""})


# --- bağlanma (OAuth, masaüstü + PKCE) ---

_connect = {"server": None, "state": None, "verifier": None, "redirect": None, "error": None}
_connect_lock = threading.Lock()


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def start_connect() -> str:
    """Tek kullanımlık geri dönüş adresini açar, izin sayfasını tarayıcıda açar, adresini döner."""
    client_id, secret = _client()
    if not (client_id and secret):
        raise DriveError("Önce Google istemci kimliğini ve gizli anahtarını kaydet.")
    with _connect_lock:
        _stop_callback()
        server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        redirect = f"http://127.0.0.1:{server.server_address[1]}/"
        _connect.update(server=server, state=state, verifier=verifier, redirect=redirect, error=None)
    threading.Thread(target=server.serve_forever, name="piyon-google-callback", daemon=True).start()
    expire = threading.Timer(CONNECT_TTL_S, lambda: _finish_waiting(server))
    expire.daemon = True  # uygulamanın kapanmasını bekletmesin
    expire.start()

    url = AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "code_challenge": _challenge(verifier),
        "code_challenge_method": "S256",
        "access_type": "offline",  # yenileme anahtarı için
        "prompt": "consent",  # her bağlanışta yeni yenileme anahtarı gelsin
    })
    webbrowser.open(url)
    return url


def _stop_callback():
    server = _connect["server"]
    _connect["server"] = None
    if server is not None:
        threading.Thread(target=server.shutdown, daemon=True).start()


def _finish_waiting(server):
    with _connect_lock:
        if _connect["server"] is server:
            _stop_callback()


def _finish_connect(query: dict) -> tuple[bool, str]:
    """Google'ın geri gönderdiği isteği işler; (başarılı mı, kullanıcıya gösterilecek metin)."""
    with _connect_lock:
        state, verifier, redirect = _connect["state"], _connect["verifier"], _connect["redirect"]
        if not state or query.get("state") != state:
            return False, "Bu bağlantı isteği geçersiz ya da süresi dolmuş. Piyon Log'dan yeniden dene."
        _connect.update(state=None, verifier=None)  # tek kullanımlık
    if query.get("error"):
        message = "Google izni verilmedi." if query["error"] == "access_denied" else f"Google hata döndürdü: {query['error']}"
        _connect["error"] = message
        return False, message
    try:
        client_id, secret = _client()
        response = requests.post(TOKEN_URL, data={
            "client_id": client_id,
            "client_secret": secret,
            "code": query.get("code", ""),
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
        }, timeout=TIMEOUT_S)
        data = response.json() if response.content else {}
        if not response.ok or not data.get("refresh_token"):
            raise DriveError(f"Google anahtar vermedi: {data.get('error_description') or data.get('error') or response.status_code}")
        db.set_settings({"google.refresh_token": crypto_key.protect_text(data["refresh_token"]), "google.folder_id": ""})
        _access["token"], _access["expires"] = data.get("access_token"), time.time() + int(data.get("expires_in", 0)) - 60
        db.set_settings({"google.email": _account_email()})
    except (DriveError, requests.RequestException, ValueError) as e:
        _connect["error"] = str(e)
        return False, str(e)
    return True, "Piyon Log Google Drive'ına bağlandı. Bu sekmeyi kapatıp uygulamaya dönebilirsin."


class _CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        if not query.get("state"):  # favicon vb.
            self.send_error(404)
            return
        ok, message = _finish_connect(query)
        body = (
            "<!doctype html><meta charset='utf-8'><title>Piyon Log</title>"
            "<body style='font-family:Segoe UI,sans-serif;background:#0a0b0d;color:#e8eaed;"
            "display:grid;place-items:center;height:100vh;margin:0'>"
            f"<div style='max-width:420px;text-align:center'><h2>{'Bağlandı ✓' if ok else 'Bağlanamadı'}</h2>"
            f"<p>{html.escape(message)}</p></div></body>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        with _connect_lock:
            _stop_callback()


# --- Drive API ---

_access = {"token": None, "expires": 0.0}
_access_lock = threading.Lock()


def _access_token() -> str:
    with _access_lock:
        if _access["token"] and time.time() < _access["expires"]:
            return _access["token"]
        refresh = _refresh_token()
        if not refresh:
            raise DriveError("Google Drive bağlı değil.")
        client_id, secret = _client()
        try:
            response = requests.post(TOKEN_URL, data={
                "client_id": client_id,
                "client_secret": secret,
                "refresh_token": refresh,
                "grant_type": "refresh_token",
            }, timeout=TIMEOUT_S)
        except requests.RequestException:
            raise DriveError("Google'a bağlanılamadı. İnternet bağlantını kontrol et.") from None
        data = response.json() if response.content else {}
        if data.get("error") == "invalid_grant":
            db.set_settings({"google.refresh_token": ""})
            raise DriveError("Google Drive izninin süresi dolmuş ya da geri alınmış; Ayarlar'dan yeniden bağlan.")
        if not response.ok or not data.get("access_token"):
            raise DriveError(f"Google anahtarı yenilenemedi ({data.get('error') or response.status_code}).")
        _access["token"] = data["access_token"]
        _access["expires"] = time.time() + int(data.get("expires_in", 3600)) - 60
        return _access["token"]


def _call(method: str, url: str, *, timeout: int = TIMEOUT_S, **kwargs) -> requests.Response:
    headers = {**kwargs.pop("headers", {}), "Authorization": f"Bearer {_access_token()}"}
    try:
        response = requests.request(method, url, headers=headers, timeout=timeout, **kwargs)
    except requests.Timeout:
        raise DriveError("Google Drive yanıt vermedi.") from None
    except requests.RequestException:
        raise DriveError("Google Drive'a bağlanılamadı. İnternet bağlantını kontrol et.") from None
    if response.status_code == 401:
        _access["token"] = None
    if response.status_code >= 400 and response.status_code != 404:
        try:
            detail = response.json().get("error", {}).get("message", "")
        except ValueError:
            detail = ""
        raise DriveError(f"Google Drive hata döndürdü ({response.status_code}){': ' + detail if detail else ''}.")
    return response


def _account_email() -> str:
    try:
        return _call("GET", f"{API_URL}/about", params={"fields": "user(emailAddress)"}).json().get("user", {}).get("emailAddress", "")
    except (DriveError, ValueError):
        return ""


def _folder_id() -> str:
    """'Piyon Log Yedekleri' klasörü (yoksa oluşturulur). drive.file izniyle yalnızca
    Piyon Log'un oluşturduğu klasör görünür."""
    saved = _settings().get("google.folder_id")
    if saved:
        response = _call("GET", f"{API_URL}/files/{saved}", params={"fields": "id,trashed"})
        if response.status_code != 404 and not response.json().get("trashed"):
            return saved
    query = f"name = '{FOLDER_NAME}' and mimeType = '{FOLDER_MIME}' and trashed = false"
    found = _call("GET", f"{API_URL}/files", params={"q": query, "fields": "files(id)", "spaces": "drive"}).json().get("files", [])
    if found:
        folder_id = found[0]["id"]
    else:
        folder_id = _call("POST", f"{API_URL}/files", json={"name": FOLDER_NAME, "mimeType": FOLDER_MIME}, params={"fields": "id"}).json()["id"]
    db.set_settings({"google.folder_id": folder_id})
    return folder_id


def upload(path) -> dict:
    """Dosyayı klasöre yükler (devam ettirilebilir yükleme; büyük dosyada da tek istek)."""
    size = path.stat().st_size
    start = _call(
        "POST",
        UPLOAD_URL,
        params={"uploadType": "resumable", "fields": "id,name,size,createdTime"},
        json={"name": path.name, "parents": [_folder_id()], "mimeType": "application/octet-stream"},
        headers={"X-Upload-Content-Type": "application/octet-stream", "X-Upload-Content-Length": str(size)},
    )
    location = start.headers.get("Location")
    if not location:
        raise DriveError("Google Drive yüklemeyi başlatmadı.")
    with path.open("rb") as f:
        done = _call("PUT", location, data=f, headers={"Content-Length": str(size)}, timeout=UPLOAD_TIMEOUT_S)
    return done.json()


def list_backups(suffix: str) -> list[dict]:
    """Klasördeki yedekler, yeniden eskiye: [{id, name, size, created_at}]."""
    query = f"'{_folder_id()}' in parents and trashed = false"
    files, page = [], None
    while True:
        params = {"q": query, "fields": "nextPageToken,files(id,name,size,createdTime)", "orderBy": "createdTime desc", "pageSize": 100}
        if page:
            params["pageToken"] = page
        data = _call("GET", f"{API_URL}/files", params=params).json()
        files += data.get("files", [])
        page = data.get("nextPageToken")
        if not page:
            break
    return [
        {"id": f["id"], "name": f["name"], "size": int(f.get("size") or 0), "created_at": f.get("createdTime", "")}
        for f in files
        if f["name"].endswith(suffix)
    ]


def download(file_id: str, dest) -> None:
    response = _call("GET", f"{API_URL}/files/{file_id}", params={"alt": "media"}, stream=True, timeout=UPLOAD_TIMEOUT_S)
    if response.status_code == 404:
        raise DriveError("Yedek Drive'da bulunamadı.")
    with dest.open("wb") as f:
        for chunk in response.iter_content(1024 * 1024):
            f.write(chunk)


def trash_older(suffix: str, keep: int) -> int:
    """En yeni `keep` yedek dışındakileri çöp kutusuna taşır (silmez); taşınan sayısını döner."""
    old = list_backups(suffix)[keep:]
    for f in old:
        _call("PATCH", f"{API_URL}/files/{f['id']}", json={"trashed": True}, params={"fields": "id"})
    return len(old)
