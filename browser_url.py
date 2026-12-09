"""
Piyon Log - tarayıcı sekmesi adresi (URL) okuyucu.

Pencere başlığı sekmenin adını zaten verir; adresini vermez. Adres,
Windows UI Automation ile tarayıcının adres çubuğundan okunur (Chrome,
Edge, Brave, Opera, Vivaldi ve Firefox). Eklenti kurmak gerekmez.

Neden ayrı bir iş parçacığı? Bir pencerede adres çubuğunu aramak 0.3 ile
5 saniye arası sürebilir. Bu, klavye kancasının içinde yapılırsa Windows
yavaş kancayı sessizce devre dışı bırakır; yoklama döngüsünde yapılırsa
oturum zamanlamaları kayar. Bu yüzden okuma kendi döngüsünde yapılır,
sonuç (uygulama, başlık) -> URL önbelleğine yazılır, toplayıcı oturumu
kapatırken buradan sadece okur (bkz. UrlWatcher.lookup).

Gizlilik: adresin sorgu (?...) ve parça (#...) kısmı her zaman atılır;
oturum anahtarı, arama terimi, e-posta gibi bilgiler genelde oradadır.
"""

import threading
import time
from collections import OrderedDict
from urllib.parse import urlsplit, urlunsplit

import active_window

BROWSER_APPS = {
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "firefox.exe",
}

CHECK_INTERVAL_S = 1.5
CACHE_SIZE = 500
# Adres çubuğu bulunamayan pencereler (ör. Edge/Chrome "uygulama"
# pencereleri, tam ekran video) bu süre boyunca tekrar aranmaz.
NO_BAR_RETRY_S = 300
SEARCH_DEPTH = 10

# Chromium tabanlı tarayıcılarda adres çubuğunun sınıf adı; Firefox'ta
# otomasyon kimliği. İkisi de dilden bağımsızdır (yerelleştirilmez).
_CHROMIUM_OMNIBOX_CLASS = "OmniboxViewViews"
_FIREFOX_URLBAR_ID = "urlbar-input"


def is_browser(app: str) -> bool:
    return (app or "").lower() in BROWSER_APPS


def normalize_url(raw: str | None) -> str | None:
    """Adres çubuğu değerini kısa ve güvenli bir URL'ye çevirir.

    Geçerli bir web adresi değilse (kullanıcı adres çubuğuna arama metni
    yazıyorsa, edge:// gibi iç sayfalarsa) None döner.
    """
    value = (raw or "").strip()
    if not value or " " in value:
        return None
    if "://" not in value:
        # Chromium, odakta değilken "https://" önekini gizler.
        host_part = value.split("/", 1)[0]
        scheme = "http" if host_part.startswith(("localhost", "127.")) else "https"
        value = f"{scheme}://{value}"

    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host:
        return None
    if "." not in host and host != "localhost":
        return None

    netloc = f"{host}:{port}" if port else host  # kullanıcı:parola@ kısmı atılır
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _read_address_bar(hwnd: int, auto) -> tuple[bool, str | None]:
    """(adres çubuğu bulundu mu, normalize edilmiş URL) döner."""
    root = auto.ControlFromHandle(hwnd)
    if root is None:
        return (False, None)
    bar = root.Control(
        searchDepth=SEARCH_DEPTH,
        Compare=lambda c, _depth: c.ClassName == _CHROMIUM_OMNIBOX_CLASS
        or c.AutomationId == _FIREFOX_URLBAR_ID,
    )
    if not bar.Exists(0, 0):
        return (False, None)
    pattern = bar.GetPattern(auto.PatternId.ValuePattern)
    return (True, normalize_url(pattern.Value if pattern else None))


class UrlWatcher:
    """Ön plandaki tarayıcı sekmesinin adresini arka planda takip eder."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._no_bar_until: dict[int, float] = {}
        self._last_key = None
        self._running = False

    def start(self):
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._run, name="piyon-url-watcher", daemon=True).start()

    def stop(self):
        self._running = False

    def lookup(self, app: str, title: str) -> str | None:
        """Bu (uygulama, başlık) için en son okunan URL; bilinmiyorsa None."""
        with self._lock:
            return self._cache.get(((app or "").lower(), title or ""))

    def _remember(self, app: str, title: str, url: str):
        key = (app.lower(), title)
        with self._lock:
            self._cache[key] = url
            self._cache.move_to_end(key)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)

    def _run(self):
        try:
            import uiautomation as auto
        except ImportError:
            print("[Piyon Log] 'uiautomation' kurulu değil, sekme adresleri kaydedilmeyecek.")
            return

        # UI Automation bir COM arayüzüdür; her iş parçacığında ayrıca
        # başlatılması gerekir.
        with auto.UIAutomationInitializerInThread():
            while self._running:
                try:
                    self._tick(auto)
                except Exception:
                    # Tarayıcı kapanırken / pencere yok olurken UIA hata
                    # fırlatabilir; bir sonraki turda tekrar denenir.
                    self._last_key = None
                time.sleep(CHECK_INTERVAL_S)

    def _tick(self, auto):
        hwnd, app, title = active_window.get_foreground()
        if not hwnd or not title or not is_browser(app):
            return

        key = (hwnd, title)
        if key == self._last_key:
            return
        if self._no_bar_until.get(hwnd, 0) > time.time():
            return

        found, url = _read_address_bar(hwnd, auto)
        self._last_key = key
        if not found:
            self._no_bar_until[hwnd] = time.time() + NO_BAR_RETRY_S
            return
        if url:
            self._remember(app, title, url)
