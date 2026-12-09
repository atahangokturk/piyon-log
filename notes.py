"""
Piyon Log - notlar: tüm notlar tek yerde.

İki tür not vardır:
- günlük notu: bir güne bağlı (journal_notes, Günlük sayfasından da yazılır);
- serbest not: bir güne bağlı olmayan fikir, proje notu, liste (notes).

Notlar sayfası ikisini tek listede, aranabilir şekilde gösterir.
"""

import re
from datetime import date, datetime

import db

PREVIEW_CHARS = 160

# Liste önizlemesi için markdown işaretlerini atan kurallar (sırası önemli).
_MD_CLEANUP = [
    (re.compile(r"^\s{0,3}#{1,6}\s+", re.M), ""),  # başlık
    (re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[[xX]\]\s+", re.M), "✓ "),  # bitmiş görev
    (re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[ \]\s+", re.M), "☐ "),  # açık görev
    (re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.M), ""),  # liste
    (re.compile(r"^\s*>\s?", re.M), ""),  # alıntı
    (re.compile(r"^\s*\|?[\s:|-]+\|?\s*$", re.M), ""),  # tablo çizgisi
    (re.compile(r"\[([^\]]+)\]\([^)]+\)"), r"\1"),  # bağlantı
    (re.compile(r"[*_~`|]+"), ""),  # vurgu, kod, tablo ayracı
]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _plain_lines(content: str) -> list[str]:
    text = content or ""
    for pattern, repl in _MD_CLEANUP:
        text = pattern.sub(repl, text)
    return [line.strip() for line in text.splitlines() if line.strip()]


def _preview(content: str) -> str:
    return " ".join(_plain_lines(content))[:PREVIEW_CHARS]


def _first_line_title(content: str) -> str:
    lines = _plain_lines(content)
    return lines[0][:80] if lines else ""


def list_all(query: str | None = None) -> list[dict]:
    """Serbest notlar (sabitlenenler önce) + günlük notları, yeniden eskiye."""
    query = (query or "").strip() or None
    items = []
    for n in db.list_notes(query):
        items.append(
            {
                "kind": "free",
                "id": n["id"],
                "title": n["title"] or _first_line_title(n["content"]) or "Başlıksız not",
                "preview": _preview(n["content"]),
                "pinned": bool(n["pinned"]),
                "updated_at": n["updated_at"],
            }
        )
    daily = db.search_journal_notes(query, 500) if query else db.list_journal_notes()
    for n in daily:
        items.append(
            {
                "kind": "daily",
                "id": n["date"],
                "title": _first_line_title(n["content"]) or n["date"],
                "date": n["date"],
                "preview": _preview(n["content"]),
                "pinned": False,
                "updated_at": n["updated_at"],
            }
        )
    pinned = [i for i in items if i["pinned"]]
    rest = sorted((i for i in items if not i["pinned"]), key=lambda i: i["updated_at"], reverse=True)
    return pinned + rest


def get(kind: str, note_id: str) -> dict | None:
    if kind == "daily":
        note = db.get_note(date.fromisoformat(note_id).isoformat())
        return {"kind": "daily", "id": note_id, "date": note_id, "content": note["content"] if note else ""}
    note = db.get_free_note(int(note_id))
    return {**note, "kind": "free"} if note else None


def create(title: str = "", content: str = "") -> dict:
    note_id = db.create_free_note(title.strip()[:200], content, _now())
    return get("free", str(note_id))


def update(note_id: int, fields: dict) -> bool:
    clean = {}
    if "title" in fields:
        clean["title"] = str(fields["title"]).strip()[:200]
    if "content" in fields:
        clean["content"] = str(fields["content"])
    if "pinned" in fields:
        clean["pinned"] = 1 if fields["pinned"] else 0
    return db.update_free_note(note_id, clean, _now())


def delete(note_id: int):
    db.delete_free_note(note_id)
