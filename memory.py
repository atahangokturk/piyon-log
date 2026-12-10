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
TIDY_SOURCE = "toparlama"
TIDY_MIN_KEEP = 0.25  # toparlama bundan azına indirirse bilgi kaybı sayılır, uygulanmaz

_learn_lock = threading.Lock()  # aynı anda iki öğrenme aynı bilgiyi iki kez eklemesin


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _clean(content: str) -> str:
    return " ".join(str(content or "").split())[:MAX_FACT_CHARS]


def _check_category(category: str) -> str:
    if category not in CATEGORIES:
        raise ValueError("Bilinmeyen hafıza kategorisi.")
    return category


# --- kullanıcı işlemleri ---


def list_facts() -> dict:
    return {"categories": CATEGORIES, "facts": db.list_memory_facts()}


def add_fact(category: str, content: str) -> int:
    content = _clean(content)
    if not content:
        raise ValueError("Boş madde eklenemez.")
    return db.add_memory_fact(_check_category(category), content, USER_SOURCE, _now())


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


def prompt_block(with_ids: bool = False) -> str:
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
        if used + size > MAX_PROMPT_CHARS:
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


def remember(category: str, content: str, source: str, replaces_id: int | None = None) -> str:
    """Sohbette kullanıcının söylediği bir bilgiyi hemen yazar. replaces_id verilirse o madde
    düzeltilir (kullanıcının elle yazdığı maddeye dokunulmaz; o zaman yeni madde eklenir).
    Ne yapıldığını anlatan kısa bir metin döner."""
    content = _clean(content)
    if not content:
        raise ValueError("Boş bilgi kaydedilemez.")
    _check_category(category)
    with _learn_lock:
        facts = db.list_memory_facts()
        now = _now()
        target = next((f for f in facts if replaces_id and f["id"] == replaces_id), None)
        if target and target["source"] != USER_SOURCE:
            db.update_memory_fact(target["id"], category, content, source, now)
            return f"Hafızadaki [{target['id']}] düzeltildi."
        if any(_same(content, f["content"]) for f in facts):
            return "Bu bilgi zaten hafızada."
        fact_id = db.add_memory_fact(category, content, source, now)
        note = " (kullanıcının yazdığı madde korunarak)" if target else ""
        return f"Hafızaya eklendi [{fact_id}]{note}."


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
    """Metinden yeni kalıcı bilgileri çıkarıp hafızaya yazar; yapılan değişiklikleri döner."""
    cfg = ai_client.load_config()
    if not (cfg.configured and cfg.auto_memory and text and text.strip()):
        return []

    with _learn_lock:
        facts = db.list_memory_facts()
        user_msg = f"MEVCUT HAFIZA:\n{_memory_listing(facts)}\n\nYENİ METİN ({source}):\n{text[:12000]}"
        result = ai_client.complete_json(_LEARN_SYSTEM, user_msg, cfg=cfg)

        changes = []
        by_id = {f["id"]: f for f in facts}
        now = _now()

        for item in (result.get("update") or [])[:MAX_NEW_PER_LEARN]:
            fact = by_id.get(item.get("id")) if isinstance(item, dict) else None
            content = _clean(item.get("content")) if isinstance(item, dict) else ""
            if not fact or not content or fact["source"] == USER_SOURCE or _same(fact["content"], content):
                continue
            db.update_memory_fact(fact["id"], fact["category"], content, source, now)
            changes.append({"action": "update", "category": fact["category"], "content": content})

        known = [f["content"] for f in facts]
        for item in (result.get("add") or [])[:MAX_NEW_PER_LEARN]:
            if not isinstance(item, dict):
                continue
            category, content = item.get("category"), _clean(item.get("content"))
            if category not in CATEGORIES or not content or any(_same(content, k) for k in known):
                continue
            db.add_memory_fact(category, content, source, now)
            known.append(content)
            changes.append({"action": "add", "category": category, "content": content})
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
    with _learn_lock:
        facts = db.list_memory_facts()
        learned = [f for f in facts if f["source"] != USER_SOURCE]
        if len(learned) < 2:
            return {"before": len(learned), "after": len(learned)}
        result = ai_client.complete_json(_TIDY_SYSTEM, f"HAFIZA:\n{_memory_listing(facts)}", cfg=cfg)

        mine = [f["content"] for f in facts if f["source"] == USER_SOURCE]
        items, seen = [], []
        for item in result.get("facts") or []:
            if not isinstance(item, dict):
                continue
            category, content = item.get("category"), _clean(item.get("content"))
            if category not in CATEGORIES or not content or any(_same(content, k) for k in mine + seen):
                continue
            items.append({"category": category, "content": content})
            seen.append(content)
        if len(items) < max(1, int(len(learned) * TIDY_MIN_KEEP)):
            raise ai_client.AiError("Yapay zekâ toparlarken çok fazla bilgi attı; hafıza değiştirilmedi. Yeniden dene.")
        db.replace_memory_facts([f["id"] for f in learned], items, TIDY_SOURCE, _now())
        return {"before": len(learned), "after": len(items)}


def learn_async(text: str, source: str):
    """Kullanıcıyı bekletmeden arka planda öğrenir; hata olursa sessizce geçer."""

    def run():
        try:
            learn(text, source)
        except Exception as e:  # ağ/sağlayıcı hatası hafızayı bozmamalı
            print(f"[Piyon Log] Hafıza güncellenemedi: {e}")

    threading.Thread(target=run, name="piyon-memory", daemon=True).start()
