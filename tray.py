"""
Piyon Log - sistem tepsisi (saatin yanındaki simge).

Uygulama penceresi kapatılsa da toplayıcı çalışmaya devam eder; tepsi
simgesi "çalışıyor" göstergesi ve pencereyi geri açma / tamamen çıkma
yoludur. Bu modül sadece simgeyi ve menüsünü bilir; pencereyi gösterme ve
çıkış işini çağıran taraf (piyon_log.py) callback olarak verir.
"""

from typing import Callable

import pystray
from PIL import Image

import config

ICON_PATH = config.BASE_DIR / "web" / "favicon.png"


class TrayIcon:
    def __init__(self, on_open: Callable[[], None], on_quit: Callable[[], None]):
        menu = pystray.Menu(
            # default=True: simgeye sol tıklayınca bu çalışır.
            pystray.MenuItem("Paneli aç", lambda: on_open(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Çıkış", lambda: on_quit()),
        )
        self._icon = pystray.Icon("PiyonLog", Image.open(ICON_PATH), "Piyon Log — kayıt sürüyor", menu)
        self._hint_shown = False

    def start(self):
        """Simgeyi kendi iş parçacığında başlatır (ana iş parçacığı pencereye kalır)."""
        self._icon.run_detached()

    def stop(self):
        self._icon.stop()

    def notify(self, title: str, message: str):
        """Windows sistem tepsisi bildirimi gösterir (pencere gizliyken de çalışır)."""
        try:
            self._icon.notify(str(message or "")[:240], str(title or "Piyon Log")[:80])
        except Exception:
            pass

    def show_background_hint_once(self):
        """Pencere ilk kez kapatıldığında, uygulamanın kapanmadığını bildirir."""
        if self._hint_shown:
            return
        self._hint_shown = True
        self.notify("Piyon Log", "Kayıt arka planda sürüyor. Paneli açmak için saatin yanındaki simgeye tıkla.")
