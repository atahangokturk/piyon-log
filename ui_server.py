"""
Piyon Log - yerel web paneli sunucusu.

Paneli (web/ klasörü) ve HTTP API'yi (api.py) yalnızca bu bilgisayara,
127.0.0.1 üzerinden sunar. Sadece Python standart kütüphanesini kullanır.

Bu dosya HTTP ayrıntılarını bilir: güvenlik kontrolü, statik dosyalar,
JSON okuma/yazma, hata kodları. Uç noktaların kendisi api.py'dedir.

Kullanım:
    python ui_server.py
    -> http://127.0.0.1:8420 tarayıcıda otomatik açılır.
"""

import json
import shutil
import socket
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import api
import config
import db

WEB_DIR = (config.BASE_DIR / "web").resolve()
HOST = "127.0.0.1"
PORT = 8420
MAX_BODY_BYTES = 2 * 1024 * 1024

# Yalnızca bu adreslerden gelen isteklere yanıt verilir. Host kontrolü DNS
# rebinding'e, Origin kontrolü de başka bir web sitesinin tarayıcı
# üzerinden bu sunucuya istek atmasına (CSRF) karşıdır. Bu ikincisi
# önemlidir: yapay zekâ ve Planner ayarları, verinin gönderileceği adresi
# belirler.
_ALLOWED_HOSTS = {f"{HOST}:{PORT}", f"localhost:{PORT}"}
_ALLOWED_ORIGINS = {f"http://{h}" for h in _ALLOWED_HOSTS}

# web/ altında sunulabilecek dosya türleri; listede olmayan uzantı 404'tür.
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}


def set_desktop_handlers(show=None, quit=None, restart=None, notify=None):
    """piyon_log.py'nin pencere, çıkış, yeniden başlama ve bildirim işlevlerini API'ye bağlar."""
    api.set_desktop_handlers(show=show, quit=quit, restart=restart, notify=notify)


def _static_path(url_path: str) -> Path | None:
    """URL yolunu web/ içindeki bir dosyaya çevirir; dışarı çıkılamaz."""
    rel = unquote(url_path).lstrip("/") or "index.html"
    path = (WEB_DIR / rel).resolve()
    if WEB_DIR not in path.parents or path.suffix not in _CONTENT_TYPES or not path.is_file():
        return None
    return path


class PiyonLogHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # sessiz sunucu: konsolu istek kayıtlarıyla kirletme

    def do_GET(self):
        if not self._is_trusted():
            self.send_error(403)
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            self._dispatch(api.GET_ROUTES.get(parsed.path), api.Request(query=query, host=self.headers.get("Host")))
            return
        path = _static_path(parsed.path)
        if path is None:
            self.send_error(404)
            return
        self._write(200, path.read_bytes(), _CONTENT_TYPES[path.suffix])

    def do_POST(self):
        if not self._is_trusted():
            self.send_error(403)
            return
        try:
            body = self._read_json_body()
        except (ValueError, UnicodeDecodeError):
            self.send_error(400)
            return
        self._dispatch(api.POST_ROUTES.get(urlparse(self.path).path), api.Request(body=body, host=self.headers.get("Host")))

    def _dispatch(self, handler, request):
        if handler is None:
            self.send_error(404)
            return
        try:
            result = handler(request)
        except api.BadRequest:
            self.send_error(400)
            return
        except api.USER_ERRORS as e:
            result = {"ok": False, "error": str(e)}

        if isinstance(result, api.Stream):
            self._write_stream(result.events)
        elif isinstance(result, api.Raw):
            self._write(200, result.body, result.content_type, result.headers)
        else:
            body = json.dumps(result, ensure_ascii=False, default=str).encode("utf-8")
            self._write(200, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _write_stream(self, events):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def emit(payload: dict):
            chunk = f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n".encode("utf-8")
            self.wfile.write(chunk)
            self.wfile.flush()

        try:
            for event in events:
                emit(event)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # tarayıcı bağlantıyı kapattı; aşağıda generator kapanınca üst istek de kesilir
        except api.USER_ERRORS as e:
            try:
                emit({"type": "error", "error": str(e)})
            except OSError:
                pass
        except Exception as e:
            try:
                emit({"type": "error", "error": f"Beklenmeyen hata: {e}"})
            except OSError:
                pass
        finally:
            if hasattr(events, "close"):
                events.close()

    def _is_trusted(self) -> bool:
        if self.headers.get("Host") not in _ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in _ALLOWED_ORIGINS

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_BODY_BYTES:
            raise ValueError("gövde çok büyük")
        raw = self.rfile.read(length) if length else b""
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("gövde bir JSON nesnesi olmalı")
        return data

    def _write(self, status: int, body: bytes, content_type: str, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def _port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((HOST, PORT)) == 0


def _find_edge() -> str | None:
    """Adres çubuğu olmayan 'uygulama' penceresi açabilmek için Edge'i arar."""
    edge = shutil.which("msedge")
    if edge:
        return edge
    for candidate in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(candidate).exists():
            return candidate
    return None


def open_app_window(url: str):
    """Mümkünse pencereyi bir masaüstü uygulaması gibi (adres çubuksuz) açar."""
    edge = _find_edge()
    if edge:
        # stdin'i de DEVNULL'a bağlamak şart: .exe olarak paketlenmiş
        # (--windowed) sürümde konsol/stdin olmadığından, belirtilmezse
        # Popen çağrısı süreci kapanmayan bir tutamaca (handle) takılıp
        # asılı bırakabiliyor.
        subprocess.Popen(
            [edge, f"--app={url}", "--window-size=1180,760"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    else:
        webbrowser.open(url)


def main():
    url = f"http://{HOST}:{PORT}/"

    if _port_in_use():
        # Panel zaten arka planda çalışıyor; ikinci bir sunucu açmadan
        # sadece pencereyi göster.
        print(f"[Piyon Log] Panel zaten çalışıyor, pencere açılıyor: {url}")
        open_app_window(url)
        return

    db.init_db()
    server = ThreadingHTTPServer((HOST, PORT), PiyonLogHandler)
    print(f"[Piyon Log] Panel çalışıyor: {url}  (durdurmak için Ctrl+C)")

    threading.Timer(0.5, lambda: open_app_window(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("[Piyon Log] Panel durduruldu.")


if __name__ == "__main__":
    main()
