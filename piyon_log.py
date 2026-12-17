"""
Piyon Log - birleşik giriş noktası.

Toplayıcıyı arka plan iş parçacığında, canlı web panelini de aynı süreç
içinde başlatır ve paneli kendi penceremizde (pywebview + WebView2)
gösterir. `.exe` paketlemesi (PyInstaller) bu dosyayı hedef alır.

Yaşam döngüsü:
- Saatin yanında (sistem tepsisi) bir simge durur; kayıt sürdüğü sürece
  oradadır.
- Pencereyi kapatmak uygulamayı KAPATMAZ, sadece gizler; kayıt sürer.
  Tamamen çıkmak için tepsi simgesi -> "Çıkış".
- Tek örnek kilidi: uygulama zaten çalışıyorsa ikinci bir kopya açılmaz,
  çalışan kopyanın penceresi öne getirilir.

Kullanım:
    python piyon_log.py
    -> Toplayıcı arka planda başlar, panel kendi penceresinde açılır.
    python piyon_log.py --background
    -> Pencere gizli başlar, sadece tepsi simgesi görünür (bilgisayar açılışı için).
    python piyon_log.py --restart-after <pid>
    -> Önce o süreç kapanana kadar bekler (uygulamanın kendini yeniden başlatması;
       ör. geri yüklenen yedek açılışta uygulanır, bkz. backup.py).
"""

import os
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer

import psutil
import requests
import win32con
import win32gui

import backup
import config
import db
import ui_server
from auto_summary import AutoSummarizer
from collector import Collector
from tray import TrayIcon

LOCK_PATH = config.DB_PATH.parent / "app.lock"
WINDOW_TITLE = "Piyon Log"
RESTART_WAIT_S = 30


def _acquire_lock() -> bool:
    """Uygulamanın aynı anda birden fazla kopyasının çalışmasını önler."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            pid = int(LOCK_PATH.read_text().strip())
            if psutil.pid_exists(pid):
                return False
        except (ValueError, OSError):
            pass
    LOCK_PATH.write_text(str(os.getpid()))
    return True


def _release_lock():
    try:
        LOCK_PATH.unlink()
    except FileNotFoundError:
        pass


def _wait_for_previous():
    """--restart-after <pid>: eski kopya kapanana (kilidi bırakana) kadar bekler."""
    if "--restart-after" not in sys.argv:
        return
    try:
        pid = int(sys.argv[sys.argv.index("--restart-after") + 1])
        psutil.Process(pid).wait(timeout=RESTART_WAIT_S)
    except (IndexError, ValueError, psutil.NoSuchProcess, psutil.TimeoutExpired):
        pass


def _start_new_copy():
    """Uygulamanın yeni bir kopyasını başlatır; o kopya bu süreç kapanınca açılır."""
    if getattr(sys, "frozen", False):
        args = [sys.executable]
    else:
        args = [sys.executable, os.path.abspath(__file__)]
    # Tek dosyalık .exe: yeni kopya bu sürecin geçici klasörünü değil kendininkini kullansın.
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args + ["--restart-after", str(os.getpid())], env=env, creationflags=flags, close_fds=True)


def _show_running_instance(url: str):
    """Zaten çalışan kopyanın penceresini (gizli olsa bile) öne getirir."""
    try:
        requests.post(url + "api/window/show", timeout=3).raise_for_status()
        return
    except requests.RequestException:
        pass

    # Eski sürümle çalışan bir kopya olabilir: pencereyi başlığından bul.
    hwnd = win32gui.FindWindow(None, WINDOW_TITLE)
    if hwnd:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    else:
        ui_server.open_app_window(url)


class DesktopApp:
    """Panel penceresi + tepsi simgesi; ikisinin birbirini nasıl etkilediği burada."""

    def __init__(self, url: str, start_hidden: bool):
        self._url = url
        self._start_hidden = start_hidden
        self._quitting = False
        self._window = None
        self._tray = TrayIcon(on_open=self.show, on_quit=self.quit)

    def run(self):
        """Pencere kapanana kadar (tepsiden "Çıkış") ana iş parçacığını tutar."""
        import webview

        self._window = webview.create_window(
            WINDOW_TITLE,
            self._url,
            width=1180,
            height=760,
            min_size=(760, 480),
            hidden=self._start_hidden,
            text_select=True,
        )
        self._window.events.closing += self._on_closing
        ui_server.set_desktop_handlers(show=self.show, quit=self.quit, restart=self.restart, notify=self._tray.notify)
        self._tray.start()
        try:
            webview.start()
        finally:
            ui_server.set_desktop_handlers()
            self._tray.stop()

    def show(self):
        if self._window is None or self._quitting:
            return
        self._window.show()
        self._window.restore()

    def quit(self):
        self._quitting = True
        if self._window is not None:
            self._window.destroy()

    def restart(self):
        _start_new_copy()
        self.quit()

    def _on_closing(self):
        """Pencerenin X'i uygulamayı kapatmaz, gizler. False dönmek kapanmayı iptal eder."""
        if self._quitting:
            return True
        self._window.hide()
        self._tray.show_background_hint_once()
        return False


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    url = f"http://{ui_server.HOST}:{ui_server.PORT}/"
    background = "--background" in sys.argv  # bilgisayar açılışında sessizce başlamak için

    _wait_for_previous()
    if not _acquire_lock():
        print("[Piyon Log] Uygulama zaten çalışıyor, pencere öne getiriliyor.")
        _show_running_instance(url)
        return

    server = None
    collector = Collector()
    auto_summary = AutoSummarizer()
    auto_backup = backup.AutoBackup()
    try:
        restored = backup.apply_pending_restore()  # veritabanı açılmadan önce
        if restored:
            print(f"[Piyon Log] {restored}")
        db.init_db()
        threading.Thread(target=collector.start, name="piyon-collector", daemon=True).start()

        server = ThreadingHTTPServer((ui_server.HOST, ui_server.PORT), ui_server.PiyonLogHandler)
        threading.Thread(target=server.serve_forever, name="piyon-http", daemon=True).start()
        print(f"[Piyon Log] Uygulama çalışıyor: {url}")
        auto_summary.start()
        auto_backup.start()

        DesktopApp(url, start_hidden=background).run()
    finally:
        auto_summary.stop()
        auto_backup.stop()
        collector.stop()  # açık oturum kaybolmasın, veritabanına yazılsın
        if server is not None:
            server.shutdown()
        _release_lock()
        print("[Piyon Log] Uygulama durduruldu.")


if __name__ == "__main__":
    main()
