"""
Piyon Log - hafıza: programın kullanıcıyı tanıması.

Kullanıcı hakkında kalıcı bilgiler (kim olduğu, projeleri, çalışma biçimi,
hedefleri) kısa maddeler hâlinde tutulur ve her yapay zekâ çağrısının
başına eklenir (bkz. prompt_block). Böylece özetler, planlar ve sohbet
kullanıcıya göre şekillenir.

Hafıza iki yoldan dolar:
- Yapay zekâ, gün/hafta/ay özetlerinden ve sohbetlerden yeni kalıcı
  bilgileri kendisi çıkarır (learn / learn_async). Ayarlardan kapatılabilir.
- Kullanıcı Hafıza sayfasından ekler, düzeltir, siler.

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
MAX_PROMPT_CHARS = 5000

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


def prompt_block() -> str:
    """Her yapay zekâ çağrısının başına eklenen 'seni tanıyorum' bölümü."""
    facts = db.list_memory_facts()
    projects = sorted({row["project"] for row in db.get_project_keywords()})

    lines = []
    for key, label in CATEGORIES.items():
        items = [f["content"] for f in facts if f["category"] == key]
        if items:
            lines.append(f"{label}:")
            lines += [f"- {item}" for item in items]
    if projects:
        lines.append(f"Piyon Log'da takip edilen projeler: {', '.join(projects)}")
    if not lines:
        return ""
    text = "\n".join(lines)[:MAX_PROMPT_CHARS]
    return f"KULLANICI HAKKINDA BİLDİKLERİN (hafıza):\n{text}\n"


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


def learn_async(text: str, source: str):
    """Kullanıcıyı bekletmeden arka planda öğrenir; hata olursa sessizce geçer."""

    def run():
        try:
            learn(text, source)
        except Exception as e:  # ağ/sağlayıcı hatası hafızayı bozmamalı
            print(f"[Piyon Log] Hafıza güncellenemedi: {e}")

    threading.Thread(target=run, name="piyon-memory", daemon=True).start()
