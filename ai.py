"""
Piyon Log - yapay zekâ özetleri ve gelecek planı.

- Özet: bir gün, o güne biten 7 gün ya da bir ay için "ne yaptım, odak
  nasıldı, ne yapmalıyım" değerlendirmesi (markdown). `ai_reports`
  tablosunda saklanır, kullanıcı düzeltebilir.
- Günlük yazısı: günün kaydından ve kullanıcının seçtiği yerlerde (WhatsApp,
  Telegram, notları...) KENDİ yazdıklarından, onun ağzından kısa bir günlük:
  gün nasıl geçti, ne düşündü, ne hissetti. Kullanıcı düzeltip saklar.
- Plan: geçmişe (son özetler) ve Piyon Planner'daki açık görevlere bakıp
  önümüzdeki günler için somut görev önerileri üretir; kullanıcı her birini
  tek tıkla Planner'a ekleyebilir. Geçmişi tutmamızın sebebi gelecek.

Her çağrıya kullanıcının hafızası eklenir; her özetten sonra hafıza arka
planda güncellenir (bkz. memory.py).
"""

import calendar
import json
from datetime import date, datetime, timedelta

import ai_client
import ai_context
import db
import memory
import planner
from ai_client import AiError

SUMMARY_KINDS = ("day", "week", "month")
DIARY_KIND = "diary"
REPORT_KINDS = (*SUMMARY_KINDS, DIARY_KIND)  # panelden üretilip düzeltilebilenler
PLAN_KIND = "plan"
PLAN_DAYS = 7
MAX_PLAN_TASKS = 8

_COMMON_RULES = (
    "Sen Piyon Log'un yapay zekâ asistanısın. Kullanıcının kendi bilgisayar "
    "aktivite kaydını okuyup ona Türkçe, kısa ve işe yarar bir değerlendirme "
    "yazarsın. Kullanıcıyı hafızadaki bilgilere göre tanıyorsun; buna göre "
    "konuş, projelerini adıyla an. Kurallar:\n"
    "- Yalnızca verilen veriye dayan. Tahmin yürütüyorsan 'muhtemelen' de.\n"
    "- Pencere başlıklarından ve adreslerden kullanıcının GERÇEKTE ne iş "
    "yaptığını çıkar: hangi dosya, hangi konu, hangi site. Uygulama adını "
    "tekrarlamak yetmez.\n"
    "- Planner görevleri verildiyse planla gerçekleşeni karşılaştır.\n"
    "- Süreleri yuvarla, sayı yığını yapma. Yargılama, net ve samimi ol.\n"
    "- [SAYI], [MAIL] gibi etiketler gizlenmiş bilgidir, yorumlama.\n"
    "- Yalnızca aşağıdaki başlıkları kullan, başka başlık ekleme.\n\n"
)

_SUMMARY_FORMATS = {
    "day": "## Özet\n2-3 cümle: gün genel olarak neye gitti.\n"
    "## Ne yaptın\nİş/konu bazında maddeler; her maddede proje (varsa) ve yaklaşık süre.\n"
    "## Plan ve gerçekleşen\nPlanner'da bu güne planlananlarla yapılanın kısa karşılaştırması "
    "(görev verilmediyse bu başlığı yazma).\n"
    "## Odak\nEn verimli zaman aralığı, en çok bölen şeyler, bağlam değişimi.\n"
    "## Öneriler\nYarın için 3 somut, uygulanabilir öneri.",
    "week": "## Haftanın özeti\n3-4 cümle.\n"
    "## Projelere göre\nHer proje için ne ilerledi, yaklaşık süre.\n"
    "## Örüntüler\nHangi gün/saatler verimli, neler zaman yedi.\n"
    "## Gelecek hafta\n3 somut öneri.",
    "month": "## Ayın özeti\n4-5 cümle: ay neye gitti, öne çıkan dönemler.\n"
    "## Projelere göre\nHer proje için ayda ne ilerledi, yaklaşık süre.\n"
    "## Örüntüler ve gelişim\nAyın başı ile sonu arasında ne değişti, alışkanlıklar.\n"
    "## Gelecek ay\n3 somut hedef önerisi.",
}

_BUILDERS = {
    "day": ai_context.build_day_context,
    "week": ai_context.build_week_context,
    "month": ai_context.build_month_context,
}


class NothingToWrite(AiError):
    """O gün / aralıkta modele verilecek kayıt yok (hata değil, atlanır)."""


def _system(instructions: str, *, compact: bool = False) -> str:
    limit = memory.LOCAL_MAX_PROMPT_CHARS if compact else memory.MAX_PROMPT_CHARS
    return f"{memory.prompt_block(max_chars=limit)}\n{instructions}".strip()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# --- özetler ---


def get_saved(kind: str, date_str: str):
    return db.get_ai_report(date_str, kind)


def edit_saved(kind: str, date_str: str, content: str):
    """Kullanıcının elle düzelttiği özeti / günlük yazısını kaydeder."""
    if kind not in REPORT_KINDS:
        raise AiError("Bilinmeyen özet türü.")
    if not content.strip():
        raise AiError("Metin boş bırakılamaz; istersen yeniden oluştur.")
    if not db.update_ai_report_content(date_str, kind, content, edited_at=_now()):
        raise AiError("Düzenlenecek özet bulunamadı.")
    return db.get_ai_report(date_str, kind)


def days_missing(kind: str, lookback_days: int) -> list[str]:
    """Son N günde (bugün hariç) kaydı olup bu türde ("day" / "diary")
    yazısı olmayan günler, eskiden yeniye."""
    today = date.today()
    start = (today - timedelta(days=lookback_days)).isoformat()
    end = (today - timedelta(days=1)).isoformat()
    with_data = db.get_day_overviews(start, end)
    written = db.get_ai_reports_between(start, end, kind)
    return sorted(d for d in with_data if d not in written)


def _prepare_report(kind: str, date_str: str) -> tuple:
    """Özet ya da günlük yazısı çağrısı için (cfg, date_str, system, context, temperature, learn_source)."""
    if kind not in REPORT_KINDS:
        raise AiError("Bilinmeyen özet türü.")
    cfg = ai_client.require_config()
    compact = cfg.is_local
    if kind == DIARY_KIND:
        context = ai_context.build_diary_context(date_str, set(cfg.message_sources), compact=compact)
        if not context:
            raise NothingToWrite("Bu gün için yazılacak bir şey yok.")
        return cfg, date_str, _system(_DIARY_SYSTEM, compact=compact), context, 0.7, f"gunluk:{date_str}"

    if kind == "month":
        date_str = month_key_date(date_str)
    context = _BUILDERS[kind](date_str, cfg.include_text, compact=compact)
    if not context:
        raise NothingToWrite("Bu aralıkta özetlenecek kayıt yok.")
    instructions = _COMMON_RULES + "Çıktı biçimi (markdown):\n" + _SUMMARY_FORMATS[kind]
    return cfg, date_str, _system(instructions, compact=compact), context, 0.4, f"ozet:{kind}:{date_str}"


def generate(kind: str, date_str: str) -> dict:
    """Panelden ve otomatik işten: özet ya da günlük yazısı üretir."""
    if kind == DIARY_KIND:
        return write_diary(date_str)
    return summarize(kind, date_str)


def generate_stream(kind: str, date_str: str):
    """Özet ya da günlük yazısını canlı akışla üretir (SSE olayları)."""
    cfg, date_str, system, context, temperature, learn_source = _prepare_report(kind, date_str)
    label = "günlük hazırlanıyor…" if kind == DIARY_KIND else "özet hazırlanıyor…"
    yield {"type": "status", "text": label}

    messages = [{"role": "system", "content": system}, {"role": "user", "content": context}]
    content = ""
    for event, payload in ai_client.stream_chat(messages, temperature=temperature, cfg=cfg):
        if event == "delta":
            yield {"type": "delta", "text": payload}
        elif event == "think":
            yield {"type": "think", "text": payload}
        elif event == "final":
            content = payload["content"]

    if not content:
        raise AiError("Model boş yanıt döndürdü.")
    db.save_ai_report(date_str, kind, content, cfg.model, _now())
    memory.learn_async(content, learn_source)
    yield {"type": "done", "report": db.get_ai_report(date_str, kind)}


def summarize(kind: str, date_str: str) -> dict:
    """Gün / o güne biten 7 gün / o günün ayı için yeni özet üretip kaydeder.

    Aylık özet ayın son gününe (bu ay ise bugüne değil, ayın son gününe)
    kaydedilir ki aynı ay için tek kayıt olsun.
    """
    if kind not in SUMMARY_KINDS:
        raise AiError("Bilinmeyen özet türü.")
    cfg, date_str, system, context, temperature, learn_source = _prepare_report(kind, date_str)
    content = ai_client.complete(system, context, cfg=cfg, temperature=temperature)
    db.save_ai_report(date_str, kind, content, cfg.model, _now())
    memory.learn_async(content, learn_source)
    return db.get_ai_report(date_str, kind)


def month_key_date(date_str: str) -> str:
    """Bir ayın özetinin saklandığı gün: ayın son günü."""
    d = date.fromisoformat(date_str)
    return d.replace(day=calendar.monthrange(d.year, d.month)[1]).isoformat()


# --- günlük yazısı ---

_DIARY_SYSTEM = (
    "Sen kullanıcının günlüğünü onun ağzından yazan yardımcısısın. Sana günün "
    "kaydını ve kullanıcının o gün kendi yazdıklarını (mesajları, notları) "
    "veriyoruz; sen bunlardan onun yazacağı gibi, birinci tekil şahısla ('ben') "
    "kısa bir günlük yazısı çıkarırsın. Kullanıcıyı hafızadaki bilgilere göre "
    "tanıyorsun. Kurallar:\n"
    "- Türkçe, sıcak ve sade yaz; rapor gibi değil, günlük gibi. Kullanıcının "
    "kendi üslubuna yakın ol.\n"
    "- Düşünce ve duyguları YALNIZCA kullanıcının kendi yazdıklarından çıkar. "
    "Yazmadığı bir duyguyu uydurma; emin değilsen daha az şey söyle.\n"
    "- Anlamlı yerlerde onun kendi cümlelerinden kısa alıntılar yapabilirsin "
    "(tırnak içinde).\n"
    "- Mesajlarda geçen kişileri adlarıyla anabilirsin ama onların özel "
    "ayrıntılarını açma; odak kullanıcının kendisi.\n"
    "- Yazılanlar klavye kaydıdır: yazım hataları ve yarım cümleler olabilir; "
    "anlamı çıkar, hataları tekrarlama.\n"
    "- [SAYI], [MAIL] gibi etiketler gizlenmiş bilgidir, yorumlama.\n"
    "- Süre, sayı ve uygulama adı yığını yapma; ne yaptığımı birkaç cümlede anlat.\n"
    "- Yalnızca aşağıdaki başlıkları kullan; içi boş kalacak başlığı hiç yazma.\n\n"
    "Çıktı biçimi (markdown):\n"
    "## Günüm\nBir-iki paragraf: gün nasıl geçti, neyle uğraştım, neler oldu.\n"
    "## Düşüncelerim ve duygularım\nYazdıklarımdan çıkan düşünceler, sevinçler, "
    "endişeler, kafamı meşgul edenler.\n"
    "## Aklımda kalanlar\nKararlar, fikirler, öğrendiklerim, kendime notlar "
    "(madde madde, en fazla 5)."
)


def write_diary(date_str: str) -> dict:
    """Bir gün için kullanıcının ağzından günlük yazısı üretip kaydeder.

    Kullanıcının kendi yazdıkları yalnızca Ayarlar'da seçtiği kaynaklardan
    gelir (bkz. message_sources.py); hiçbiri seçili değilse yazı yalnızca
    günün kaydına dayanır.
    """
    cfg, date_str, system, context, temperature, learn_source = _prepare_report(DIARY_KIND, date_str)
    content = ai_client.complete(system, context, cfg=cfg, temperature=temperature)
    db.save_ai_report(date_str, DIARY_KIND, content, cfg.model, _now())
    memory.learn_async(content, learn_source)
    return db.get_ai_report(date_str, DIARY_KIND)


# --- gelecek planı ---

_PLAN_SYSTEM = (
    "Sen kullanıcının kişisel planlama asistanısın. Geçmişine (son günlerin "
    "özetleri), hafızadaki hedeflerine ve Piyon Planner'daki görevlerine bakıp "
    "önümüzdeki günler için gerçekçi bir plan önerirsin.\n"
    "Kurallar:\n"
    "- Gecikmiş görevleri öne al, zaten planlı olanları tekrar önerme.\n"
    "- Projelerde yarım kalan işleri devam ettirecek somut adımlar öner "
    "('X projesinde Y dosyasını bitir' gibi), genel tavsiye verme.\n"
    "- Kullanıcının verimli olduğu gün/saat örüntülerini dikkate al.\n"
    f"- En fazla {MAX_PLAN_TASKS} görev. Her görevin tarihi verilen aralıkta olsun.\n"
    "- Türkçe yaz.\n"
    'Yalnızca şu JSON\'u döndür: {"overview": "2-3 cümlelik plan özeti", '
    '"tasks": [{"title": "kısa görev başlığı", "due_date": "YYYY-AA-GG", '
    '"reason": "neden bu görev, tek cümle", "priority": 1-10}]}'
)


def get_plan(start_date: str):
    report = db.get_ai_report(start_date, PLAN_KIND)
    if not report:
        return None
    try:
        report["plan"] = json.loads(report["content"])
    except json.JSONDecodeError:
        return None
    return report


def make_plan(start_date: str, days: int = PLAN_DAYS) -> dict:
    """start_date'ten itibaren N gün için görev önerileri üretip kaydeder."""
    cfg = ai_client.require_config()
    start = date.fromisoformat(start_date)
    horizon = (start + timedelta(days=days - 1)).isoformat()

    context = ai_context.build_plan_context(start_date, days, cfg.include_text)
    data = ai_client.complete_json(_system(_PLAN_SYSTEM, compact=cfg.is_local), context, cfg=cfg)

    tasks = []
    for item in (data.get("tasks") or [])[:MAX_PLAN_TASKS]:
        if not isinstance(item, dict) or not str(item.get("title", "")).strip():
            continue
        due = str(item.get("due_date") or "")[:10]
        if not (start_date <= due <= horizon):
            due = start_date
        try:
            priority = max(1, min(10, int(item.get("priority") or 5)))
        except (TypeError, ValueError):
            priority = 5
        tasks.append(
            {
                "title": str(item["title"]).strip()[:200],
                "due_date": due,
                "reason": str(item.get("reason") or "").strip()[:300],
                "priority": priority,
                "planner_id": None,  # Planner'a eklenince doldurulur
            }
        )
    plan = {"overview": str(data.get("overview") or "").strip(), "start": start_date, "end": horizon, "tasks": tasks}
    db.save_ai_report(start_date, PLAN_KIND, json.dumps(plan, ensure_ascii=False), cfg.model, _now())
    return get_plan(start_date)


def add_plan_task_to_planner(start_date: str, index: int) -> dict:
    """Plan önerisindeki bir görevi Piyon Planner'a ekler ve planda işaretler."""
    report = get_plan(start_date)
    if not report or not (0 <= index < len(report["plan"]["tasks"])):
        raise AiError("Plan önerisi bulunamadı.")
    plan = report["plan"]
    item = plan["tasks"][index]
    if item.get("planner_id"):
        return report
    created = planner.create_task(item["title"], item["due_date"], item.get("reason", ""), item.get("priority", 5))
    item["planner_id"] = created["id"]
    db.update_ai_report_content(start_date, PLAN_KIND, json.dumps(plan, ensure_ascii=False))
    return get_plan(start_date)
