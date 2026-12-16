"""
Piyon Log - hafıza: programın kullanıcıyı tanıması.

Kullanıcı hakkında kalıcı bilgiler (kim olduğu, projeleri, çalışma biçimi,
hedefleri) kısa maddeler hâlinde tutulur ve her yapay zekâ çağrısının
başına eklenir (bkz. prompt_block). Böylece özetler, planlar ve sohbet
kullanıcıya göre şekillenir.

Hafıza üç yoldan dolar:
- Yapay zekâ, gün/hafta/ay özetlerinden ve sohbetlerden yeni kalıcı
  bilgileri kendisi çıkarır (learn / learn_async). Ayarlardan kapatılabilir.
- Sohbette kullanıcı kendisi hakkında bir şey söyleyince ya da bir şeyi
  düzeltince asistan onu hemen yazar (remember; sohbetin hafiza_kaydet aracı).
- Kullanıcı Hafıza sayfasından ekler, düzeltir, siler; isterse yapay zekânın
  öğrendiklerini tekrarsız bir listeye toparlatır (tidy).

Kural: kullanıcının yazdığı veya düzelttiği bir madde (source == "elle")
yapay zekâ tarafından değiştirilmez; yapay zekâ ancak yeni madde ekleyebilir.
"""

import re
import threading
from datetime import datetime

import ai_client
import db

CATEGORIES = {
    "kisi": "Hakkımda",
    "proje": "Projeler",
    "tercih": "Çalışma biçimi ve tercihler",
    "hedef": "Hedefler",
    "diger": "Diğer",
}
USER_SOURCE = "elle"
MAX_FACT_CHARS = 300
MAX_NEW_PER_LEARN = 5
MAX_PROMPT_CHARS = 16000  # ~4-5 bin token: yüzü aşkın madde sığar
LOCAL_MAX_PROMPT_CHARS = 4000  # yerel (CPU) modellerde bağlam şişmesin diye daha kompakt sınır
TIDY_SOURCE = "toparlama"
TIDY_MIN_KEEP = 0.25  # toparlama bundan azına indirirse bilgi kaybı sayılır, uygulanmaz

_learn_lock = threading.Lock()  # aynı anda iki öğrenme aynı bilgiyi iki kez eklemesin


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _clean(content: str) -> str:
    return " ".join(str(content or "").split())[:MAX_FACT_CHARS]


_BULLET_RE = re.compile(r"^\s*(?:[-*•–—]+|\d+[.)])\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[;,:])\s+")


def _split_long_piece(piece: str, limit: int) -> list[str]:
    """Tek bir uzun cümleyi önce noktalama, yetmezse kelime sınırından böl."""
    piece = " ".join(piece.split())
    if not piece:
        return []
    if len(piece) <= limit:
        return [piece]

    # Önce virgül / noktalı virgül gibi doğal duraklardan dene
    clauses = _CLAUSE_SPLIT_RE.split(piece)
    if len(clauses) > 1:
        grouped = _pack_segments(clauses, limit)
        if all(len(g) <= limit for g in grouped):
            return grouped

    # Kelime sınırından böl (kelime ortasından kesme)
    parts: list[str] = []
    cur = ""
    for word in piece.split():
        if len(word) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            for i in range(0, len(word), limit):
                parts.append(word[i : i + limit])
            continue
        candidate = f"{cur} {word}" if cur else word
        if len(candidate) <= limit:
            cur = candidate
        else:
            if cur:
                parts.append(cur)
            cur = word
    if cur:
        parts.append(cur)
    return parts


def _pack_segments(segments: list[str], limit: int) -> list[str]:
    """Kısa parçaları `limit` karakteri aşmadan anlamlı bütünler hâlinde gruplar."""
    out: list[str] = []
    cur = ""
    for seg in segments:
        seg = " ".join(seg.split())
        if not seg:
            continue
        if len(seg) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(_split_long_piece(seg, limit))
            continue
        candidate = f"{cur} {seg}" if cur else seg
        if len(candidate) <= limit:
            cur = candidate
        else:
            if cur:
                out.append(cur)
            cur = seg
    if cur:
        out.append(cur)
    return out


def split_content(content: str, limit: int = MAX_FACT_CHARS) -> list[str]:
    """Uzun bir metni bilgi kaybı olmadan `limit` karakteri aşmayan anlamlı
    maddelere böler (satır/paragraf -> cümle -> durak -> kelime sırası)."""
    raw = str(content or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []

    chunks: list[str] = []
    for line in raw.split("\n"):
        line = _BULLET_RE.sub("", line).strip()
        line = " ".join(line.split())
        if not line:
            continue
        if len(line) <= limit:
            chunks.append(line)
        else:
            sentences = _SENTENCE_SPLIT_RE.split(line)
            chunks.extend(_pack_segments(sentences, limit))
    return chunks


_CATEGORY_ALIASES = {
    "kisi": "kisi",
    "kişi": "kisi",
    "hakkimda": "kisi",
    "hakkımda": "kisi",
    "proje": "proje",
    "projeler": "proje",
    "tercih": "tercih",
    "tercihler": "tercih",
    "hedef": "hedef",
    "hedefler": "hedef",
    "diger": "diger",
    "diğer": "diger",
}


def _normalize_category(category: str | None) -> str:
    key = str(category or "").strip().casefold()
    if key in CATEGORIES:
        return key
    if key in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[key]
    for cid, label in CATEGORIES.items():
        if key == label.casefold():
            return cid
    return "diger"


def _check_category(category: str) -> str:
    if category not in CATEGORIES:
        raise ValueError("Bilinmeyen hafıza kategorisi.")
    return category


# --- kullanıcı işlemleri ---


def list_facts() -> dict:
    return {"categories": CATEGORIES, "facts": db.list_memory_facts()}


def add_fact(category: str, content: str) -> int:
    cat = _check_category(category)
    chunks = split_content(content)
    if not chunks:
        raise ValueError("Boş madde eklenemez.")
    now = _now()
    with _learn_lock:
        existing = [f["content"] for f in db.list_memory_facts()]
        additions = []
        for chunk in chunks:
            if not any(_same(chunk, k) for k in existing):
                additions.append((cat, chunk))
                existing.append(chunk)
        if not additions:
            raise ValueError("Bu bilgi zaten hafızada.")
        ids = db.apply_memory_changes([], additions, USER_SOURCE, now)
    return ids[0]


def update_fact(fact_id: int, category: str, content: str):
    content = _clean(content)
    if not content:
        raise ValueError("Madde boş olamaz; silmek için sil düğmesini kullan.")
    db.update_memory_fact(fact_id, _check_category(category), content, USER_SOURCE, _now())


def delete_fact(fact_id: int):
    db.delete_memory_fact(fact_id)


# --- modele verilen hafıza ---


def _by_priority(facts: list) -> list:
    """Önce kullanıcının yazdıkları, sonra en yeni öğrenilenler (sınıra sığmayan eskiler düşer)."""
    newest_first = sorted(facts, key=lambda f: f.get("updated_at") or "", reverse=True)
    return sorted(newest_first, key=lambda f: f["source"] != USER_SOURCE)


def prompt_block(with_ids: bool = False, max_chars: int = MAX_PROMPT_CHARS) -> str:
    """Her yapay zekâ çağrısının başına eklenen 'seni tanıyorum' bölümü.
    with_ids: sohbet bir maddeyi düzeltebilsin diye kimlikler de yazılır."""

    def line(f: dict) -> str:
        if not with_ids:
            return f"- {f['content']}"
        mark = ", senin yazdığın" if f["source"] == USER_SOURCE else ""
        return f"- [{f['id']}{mark}] {f['content']}"

    chosen, used = [], 0
    for f in _by_priority(db.list_memory_facts()):
        size = len(line(f)) + 1
        if used + size > max_chars:
            continue
        chosen.append(f)
        used += size

    lines = []
    for key, label in CATEGORIES.items():
        items = sorted((f for f in chosen if f["category"] == key), key=lambda f: f["id"])
        if items:
            lines.append(f"{label}:")
            lines += [line(f) for f in items]
    projects = sorted({row["project"] for row in db.get_project_keywords()})
    if projects:
        lines.append(f"Piyon Log'da takip edilen projeler: {', '.join(projects)}")
    if not lines:
        return ""
    text = "\n".join(lines)
    return f"KULLANICI HAKKINDA BİLDİKLERİN (hafıza; kullanıcının kendi yazdıkları en doğrusudur):\n{text}\n"


def remember_many(items: list[dict], source: str) -> dict:
    """Sohbetten gelen bir ya da daha fazla bilgiyi tek veritabanı işleminde
    hızlıca kaydeder. `MAX_FACT_CHARS` sınırını aşan metinler kesilip atılmaz;
    anlamlı cümle/paragraflara bölünerek eksiksiz kaydedilir.

    Kullanıcının elle yazdığı maddelere (`source == "elle"`) asla dokunulmaz.
    """
    if not items:
        raise ValueError("Kaydedilecek bilgi verilmedi.")

    now = _now()
    with _learn_lock:
        facts = db.list_memory_facts()
        by_id = {f["id"]: f for f in facts}
        known = [f["content"] for f in facts]

        updates: list[tuple[int, str, str]] = []
        additions: list[tuple[str, str]] = []
        updated_ids: set[int] = set()
        skipped = 0
        protected = 0

        for raw in items:
            if not isinstance(raw, dict):
                continue
            cat = _normalize_category(raw.get("category") or raw.get("kategori"))
            chunks = split_content(raw.get("content") or raw.get("bilgi") or "")
            if not chunks:
                continue

            replaces_id = raw.get("replaces_id") if "replaces_id" in raw else raw.get("yerine_id")
            try:
                replaces_id = int(replaces_id) if replaces_id else None
            except (TypeError, ValueError):
                replaces_id = None

            target = by_id.get(replaces_id) if replaces_id else None
            if target and target["source"] == USER_SOURCE:
                protected += 1
                target = None

            for idx, chunk in enumerate(chunks):
                if idx == 0 and target and target["id"] not in updated_ids:
                    if _same(target["content"], chunk) and target["category"] == cat:
                        skipped += 1
                    else:
                        updates.append((target["id"], cat, chunk))
                        updated_ids.add(target["id"])
                        known.append(chunk)
                    continue
                if any(_same(chunk, k) for k in known):
                    skipped += 1
                    continue
                additions.append((cat, chunk))
                known.append(chunk)

        if not updates and not additions and skipped == 0:
            raise ValueError("Boş bilgi kaydedilemez.")

        added_ids = db.apply_memory_changes(updates, additions, source, now) if (updates or additions) else []

    parts = []
    if added_ids:
        parts.append(f"{len(added_ids)} yeni madde hafızaya eklendi")
    if updates:
        parts.append(f"{len(updates)} madde güncellendi")
    if skipped:
        parts.append(f"{skipped} zaten hafızadaydı")
    if protected:
        parts.append("kullanıcının elle yazdığı madde korundu")
    summary = "; ".join(parts) + "." if parts else "Değişiklik yapılmadı."
    return {
        "added": len(added_ids),
        "updated": len(updates),
        "skipped": skipped,
        "protected": protected,
        "added_ids": added_ids,
        "summary": summary,
    }


def remember(category: str, content: str, source: str, replaces_id: int | None = None) -> str:
    """Tek bir bilgiyi (uzunsa otomatik parçalayarak) hemen hafızaya yazar."""
    res = remember_many([{"category": category, "content": content, "replaces_id": replaces_id}], source)
    return res["summary"]


# --- yapay zekânın kendiliğinden öğrenmesi ---

_LEARN_SYSTEM = (
    "Bir kişisel asistanın uzun süreli hafızasını yönetiyorsun. Sana kullanıcının "
    "mevcut hafızası ve yeni bir metin (gün özeti ya da sohbet) verilecek.\n"
    "Görevin: yeni metinden kullanıcı hakkında KALICI ve gelecekte işe yarayacak "
    "bilgileri çıkarmak:\n"
    "- kisi: kim olduğu, işi, rolü, şirketi\n"
    "- proje: üzerinde çalıştığı projeler; adı, ne olduğu, durumu\n"
    "- tercih: çalışma alışkanlıkları, verimli olduğu saatler, kullandığı araçlar\n"
    "- hedef: belirttiği veya açıkça görülen hedefler\n"
    "- diger: yukarıdakilere uymayan ama kalıcı bilgiler\n"
    "Kurallar:\n"
    "- Geçici olayları ekleme ('bugün 3 saat kod yazdı' gibi). Sadece haftalar "
    "sonra da doğru olacak bilgileri ekle.\n"
    "- Hafızada zaten olan bir bilgiyi tekrar ekleme.\n"
    "- Mevcut bir maddeyi daha doğru/güncel hâle getiriyorsan 'update' kullan "
    "(sadece 'duzenlenebilir: evet' olan maddeler).\n"
    "- Kullanıcının sohbette kendisi hakkında söylediği ya da düzelttiği bilgi en "
    "güvenilir kaynaktır; onunla çelişen eski maddeyi 'update' ile düzelt.\n"
    "- Her madde tek, kısa, üçüncü tekil şahısla yazılmış Türkçe bir cümle olsun.\n"
    f"- En fazla {MAX_NEW_PER_LEARN} yeni madde. Yeni bilgi yoksa boş liste döndür.\n"
    'Yalnızca şu JSON\'u döndür: {"add": [{"category": "...", "content": "..."}], '
    '"update": [{"id": 0, "content": "..."}]}'
)


def _memory_listing(facts: list) -> str:
    if not facts:
        return "(hafıza boş)"
    return "\n".join(
        f"[id {f['id']}] ({f['category']}, duzenlenebilir: {'hayır' if f['source'] == USER_SOURCE else 'evet'}) {f['content']}"
        for f in facts
    )


def _same(a: str, b: str) -> bool:
    return a.casefold().strip(" .") == b.casefold().strip(" .")


def learn(text: str, source: str) -> list[dict]:
    """Metinden yeni kalıcı bilgileri çıkarıp hafızaya yazar; yapılan değişiklikleri döner.

    Kilidi (`_learn_lock`) yalnızca veritabanı yazımı sırasında tutar; model
    çağrısı sürerken sohbetteki anında hafıza kayıtlarını bloke etmez.
    """
    cfg = ai_client.load_config()
    if not (cfg.configured and cfg.auto_memory and text and text.strip()):
        return []

    snapshot = db.list_memory_facts()
    user_msg = f"MEVCUT HAFIZA:\n{_memory_listing(snapshot)}\n\nYENİ METİN ({source}):\n{text[:12000]}"
    result = ai_client.complete_json(_LEARN_SYSTEM, user_msg, cfg=cfg)

    with _learn_lock:
        facts = db.list_memory_facts()
        by_id = {f["id"]: f for f in facts}
        known = [f["content"] for f in facts]
        now = _now()

        updates: list[tuple[int, str, str]] = []
        additions: list[tuple[str, str]] = []
        changes = []

        for item in (result.get("update") or [])[:MAX_NEW_PER_LEARN]:
            fact = by_id.get(item.get("id")) if isinstance(item, dict) else None
            content = _clean(item.get("content")) if isinstance(item, dict) else ""
            if not fact or not content or fact["source"] == USER_SOURCE or _same(fact["content"], content):
                continue
            updates.append((fact["id"], fact["category"], content))
            known.append(content)
            changes.append({"action": "update", "category": fact["category"], "content": content})

        for item in (result.get("add") or [])[:MAX_NEW_PER_LEARN]:
            if not isinstance(item, dict):
                continue
            category = _normalize_category(item.get("category"))
            for chunk in split_content(item.get("content") or ""):
                if any(_same(chunk, k) for k in known):
                    continue
                additions.append((category, chunk))
                known.append(chunk)
                changes.append({"action": "add", "category": category, "content": chunk})

        if updates or additions:
            db.apply_memory_changes(updates, additions, source, now)
        return changes


_TIDY_SYSTEM = (
    "Bir kişisel asistanın uzun süreli hafızasını toparlıyorsun. Sana kullanıcının "
    "tüm hafızası verilecek. Yapay zekânın öğrendiği maddeleri (duzenlenebilir: evet) "
    "tekrarsız, çelişkisiz ve güncel bir listeye dönüştür:\n"
    "- Aynı şeyi söyleyen maddeleri tek maddede birleştir; ayrıntıyı kaybetme.\n"
    "- Çelişen maddelerde kullanıcının yazdığını (duzenlenebilir: hayır), o yoksa daha "
    "yeni olanı (id'si büyük) esas al.\n"
    "- Tek bir güne ait geçici olayları at ('bugün 3 saat çalıştı' gibi); kalıcı bilgileri koru.\n"
    "- Kullanıcının yazdığı maddeleri (duzenlenebilir: hayır) listeye yazma; onlar aynen kalır.\n"
    "- Her madde tek, kısa, üçüncü tekil şahısla yazılmış Türkçe bir cümle olsun.\n"
    "- Kategoriler: kisi, proje, tercih, hedef, diger.\n"
    'Yalnızca şu JSON\'u döndür: {"facts": [{"category": "...", "content": "..."}]}'
)


def tidy() -> dict:
    """Yapay zekânın öğrendiği maddeleri tekrarsız bir listeye toparlar (kullanıcı isteğiyle).
    Kullanıcının yazdıkları değişmez. Liste çok küçülürse (bilgi kaybı) hiçbir şey değişmez."""
    cfg = ai_client.require_config()
    snapshot = db.list_memory_facts()
    learned_snapshot = [f for f in snapshot if f["source"] != USER_SOURCE]
    if len(learned_snapshot) < 2:
        return {"before": len(learned_snapshot), "after": len(learned_snapshot)}
    result = ai_client.complete_json(_TIDY_SYSTEM, f"HAFIZA:\n{_memory_listing(snapshot)}", cfg=cfg)

    with _learn_lock:
        facts = db.list_memory_facts()
        learned_ids = {f["id"] for f in learned_snapshot}
        to_remove = [f["id"] for f in facts if f["id"] in learned_ids and f["source"] != USER_SOURCE]
        mine = [f["content"] for f in facts if f["source"] == USER_SOURCE]
        items, seen = [], []
        for item in result.get("facts") or []:
            if not isinstance(item, dict):
                continue
            category = _normalize_category(item.get("category"))
            for chunk in split_content(item.get("content") or ""):
                if any(_same(chunk, k) for k in mine + seen):
                    continue
                items.append({"category": category, "content": chunk})
                seen.append(chunk)
        if len(items) < max(1, int(len(to_remove) * TIDY_MIN_KEEP)):
            raise ai_client.AiError("Yapay zekâ toparlarken çok fazla bilgi attı; hafıza değiştirilmedi. Yeniden dene.")
        db.replace_memory_facts(to_remove, items, TIDY_SOURCE, _now())
        return {"before": len(to_remove), "after": len(items)}


def learn_async(text: str, source: str):
    """Kullanıcıyı bekletmeden arka planda öğrenir; hata olursa sessizce geçer."""

    def run():
        try:
            learn(text, source)
        except Exception as e:  # ağ/sağlayıcı hatası hafızayı bozmamalı
            print(f"[Piyon Log] Hafıza güncellenemedi: {e}")

    threading.Thread(target=run, name="piyon-memory", daemon=True).start()
