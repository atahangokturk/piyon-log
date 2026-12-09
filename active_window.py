"""
Piyon Log - ön plandaki pencereyi okuma.

Toplayıcı (collector.py) ve sekme adresi okuyucu (browser_url.py) aynı
bilgiye ihtiyaç duyduğu için tek yerde tutulur.
"""

import psutil
import win32gui
import win32process

UNKNOWN_APP = "bilinmeyen.exe"


def get_foreground() -> tuple[int, str, str]:
    """Ön plandaki pencerenin (hwnd, uygulama_adi.exe, başlık) bilgisini döner."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd) or ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            app = psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            app = UNKNOWN_APP
        return (hwnd, app, title)
    except Exception:
        return (0, UNKNOWN_APP, "")
