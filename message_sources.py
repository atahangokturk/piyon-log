"""
Piyon Log - mesaj kaynakları: günlük yazısına kullanıcının nerede
yazdıkları katılsın?

Kullanıcı Ayarlar'da, klavyeyle yazdığı metnin hangi uygulama ve
sitelerden günlük yazısına (ai.write_diary) girebileceğini seçer:
WhatsApp, Telegram, web.whatsapp.com, kendi günlük notları... Hiçbir şey
seçilmedikçe bu yolla modele metin gitmez (seçim `ai.message_sources`
ayarında tutulur, bkz. ai_client).

Kaynak kimliği:
    app:<exe adı>      ör. app:whatsapp.root.exe
    site:<alan adı>    ör. site:web.telegram.org (adresi bilinen tarayıcı oturumu)
    note:gunluk        Günlük sayfasında o güne yazılan not

Kayıtta yalnızca kullanıcının KENDİ yazdığı vardır (klavye); gelen
mesajlar hiç kaydedilmez.
"""

from datetime import date, timedelta
from urllib.parse import urlsplit

import db

JOURNAL_NOTE = "note:gunluk"
LOOKBACK_DAYS = 30
MAX_LISTED = 30
MAX_SELECTED = 50

# Mesajlaşma uygulamaları ve siteleri: listede önce gelir, adıyla görünür.
MESSAGING = {
    "app:whatsapp.exe": "WhatsApp",
    "app:whatsapp.root.exe": "WhatsApp",
    "app:telegram.exe": "Telegram",
    "app:signal.exe": "Signal",
    "app:discord.exe": "Discord",
    "app:slack.exe": "Slack",
    "app:ms-teams.exe": "Microsoft Teams",
    "app:teams.exe": "Microsoft Teams",
    "app:messenger.exe": "Messenger",
    "site:web.whatsapp.com": "WhatsApp Web",
    "site:web.telegram.org": "Telegram Web",
    "site:discord.com": "Discord",
    "site:app.slack.com": "Slack",
    "site:messenger.com": "Messenger",
    "site:instagram.com": "Instagram",
    "site:teams.microsoft.com": "Microsoft Teams",
    "site:teams.live.com": "Microsoft Teams",
}


# Adresi okunamayan tarayıcı oturumları uygulama olarak listelenir.
BROWSERS = {
    "app:msedge.exe": "Microsoft Edge",
    "app:chrome.exe": "Google Chrome",
    "app:firefox.exe": "Firefox",
    "app:brave.exe": "Brave",
    "app:opera.exe": "Opera",
    "app:vivaldi.exe": "Vivaldi",
}


def domain(url: str | None) -> str | None:
    """Adresin alan adı, başındaki 'www.' olmadan (adres yoksa None)."""
    if not url:
        return None
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


def source_id(app: str | None, url: str | None) -> str:
    """Bir oturumun kaynağı: adresi biliniyorsa site, yoksa uygulama."""
    site = domain(url)
    return f"site:{site}" if site else f"app:{(app or '').lower()}"


def label(sid: str) -> str:
    if sid == JOURNAL_NOTE:
        return "Günlük notlarım"
    if sid in MESSAGING:
        return MESSAGING[sid]
    name = sid.split(":", 1)[1]
    return name[:-4] if name.endswith(".exe") else name


def normalize(ids) -> list[str]:
    """Panelden gelen seçimi doğrular: bilinen önekler, küçük harf, tekrarsız."""
    if not isinstance(ids, (list, tuple)):
        raise ValueError("Kaynak listesi bekleniyordu.")
    clean = []
    for raw in ids:
        sid = str(raw).strip().lower()
        kind, _, name = sid.partition(":")
        if sid == JOURNAL_NOTE or (kind in ("app", "site") and name and len(name) <= 200):
            if sid not in clean:
                clean.append(sid)
    return clean[:MAX_SELECTED]


def matches(session: dict, selected: set) -> bool:
    return source_id(session.get("app"), session.get("url")) in selected


def list_sources(selected: list[str]) -> list[dict]:
    """Ayarlar için seçilebilir kaynaklar: son 30 günde metin yazılan
    uygulama/siteler (mesajlaşma olanlar önce), günlük notları ve seçili
    olup artık görünmeyenler."""
    since = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    stats: dict[str, dict] = {}
    for app, url, day, chars in db.get_text_volume(since):
        sid = source_id(app, url)
        s = stats.setdefault(sid, {"chars": 0, "days": set(), "detail": app or ""})
        s["chars"] += chars or 0
        s["days"].add(day)

    notes = [n for n in db.get_notes_between(since, date.today().isoformat()).values() if n["content"].strip()]
    note_stats = {"chars": sum(len(n["content"]) for n in notes), "days": {n["date"] for n in notes}, "detail": ""}

    def item(sid: str) -> dict:
        s = note_stats if sid == JOURNAL_NOTE else stats.get(sid, {"chars": 0, "days": set(), "detail": ""})
        kind, _, name = sid.partition(":")
        shown = label(sid)
        if kind == "app" and sid not in MESSAGING:
            shown = BROWSERS.get(sid) or (s["detail"] or name).removesuffix(".exe").removesuffix(".EXE")
            shown = shown[:1].upper() + shown[1:]
        return {
            "id": sid,
            "name": shown,
            "kind": kind,
            # uygulamada exe'nin kayıttaki yazılışı, sitede alan adı
            "detail": "" if kind == "note" else name if kind == "site" else s["detail"] or name,
            "messaging": sid in MESSAGING,
            "chars": s["chars"],
            "days": len(s["days"]),
            "selected": sid in selected,
        }

    ranked = sorted(stats, key=lambda sid: (sid not in MESSAGING, -stats[sid]["chars"]))[:MAX_LISTED]
    extra = [sid for sid in selected if sid not in ranked and sid != JOURNAL_NOTE]
    return [item(JOURNAL_NOTE), *(item(sid) for sid in ranked + extra)]
