"""
Piyon Log - sohbet: kendi geçmişinle konuşmak.

Kullanıcı kayıtları, notları, özetleri ve Piyon Planner'ı hakkında soru sorar
("geçen hafta Nomad Box'ta ne yaptım?", "yarın için plan yap"). Model önüne
konan kısa bağlamla yetinmez; gerektiğinde araç çağırır (bir günün ayrıntısı,
aralık özeti, geçmişte arama, notlar, Planner görevleri / odak / alışkanlık /
finans).

Hafıza: kullanıcı kendisi hakkında bir şey söyleyince ya da bir şeyi
düzeltince model `hafiza_kaydet` ile hemen yazar (memory.remember); her
yanıttan sonra ayrıca arka planda öğrenme çalışır (memory.learn_async).

Planner'da değişiklik doğrudan YAPILMAZ: model `*_oner` araçlarıyla öneri
bırakır, panel bunları "Uygula" düğmeli kartlar olarak gösterir; karar
kullanıcınındır (apply_proposal).

Hangi araçların modele verileceği ayarlara bağlıdır (bkz. _available_tools):
notlar, görev açıklamaları ve finans yalnızca `ai.include_text` açıkken;
odak / alışkanlık / finans ve görev değiştirme yalnızca Planner'a tam izinle
bağlıyken; hafızaya yazma yalnızca hafıza öğrenme açıkken.

Araç çağırmayı desteklemeyen modellerde (bazı yerel modeller) araçsız,
sadece bağlamla yanıt verilir.
"""

import json
from datetime import date, datetime, timedelta

import ai_client
import ai_context
import db
import memory
import planner
import planner_life
from ai_client import AiError
from digest import format_sure
from planner import PlannerError

HISTORY_MESSAGES = 30
MAX_TOOL_ROUNDS = 6
MAX_TOOL_RESULT_CHARS = 12000
TITLE_CHARS = 60
NOTE_CHARS = 3000  # bir notun modele giden en fazla uzunluğu
DESCRIPTION_CHARS = 400  # görev listesinde açıklamanın başı
MEMORY_SOURCE = "sohbet"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# --- oturumlar ---


def list_sessions() -> list:
    return db.list_chat_sessions()


def get_messages(session_id: int) -> list:
    messages = db.get_chat_messages(session_id)
    for m in messages:
        m["extra"] = json.loads(m["extra"]) if m.get("extra") else None
    return messages


def delete_session(session_id: int):
    db.delete_chat_session(session_id)


# --- araç tanımları ---

_DATE = {"type": "string", "description": "YYYY-AA-GG"}


def _tool(name: str, description: str, properties: dict, required: list | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required or []},
        },
    }


_TOOL_SPECS = {
    "gun_detayi": _tool(
        "gun_detayi",
        "Bir günün ayrıntılı kaydı: zaman çizelgesi, projeler, siteler, o güne planlanmış görevler, "
        "kayıtlı gün özeti ve günlük yazısı.",
        {"tarih": _DATE},
        ["tarih"],
    ),
    "aralik_ozeti": _tool(
        "aralik_ozeti",
        "İki tarih arasında her günün toplam süresi, en çok çalışılan proje, kayıtlı özetler (gün, hafta, ay) "
        "ve görevler. 'Bu hafta / geçen ay ne yaptım' gibi sorular için.",
        {"baslangic": _DATE, "bitis": _DATE},
        ["baslangic", "bitis"],
    ),
    "gecmiste_ara": _tool(
        "gecmiste_ara",
        "Tüm geçmişte pencere başlığı, sekme adresi ve (izin varsa) yazılan metin ve notlarda kelime arar. "
        "Bir konuyu / projeyi / siteyi ne zaman ve ne kadar çalıştığını bulmak için.",
        {"sorgu": {"type": "string", "description": "Aranacak kelime veya ifade"}},
        ["sorgu"],
    ),
    "notlar": _tool(
        "notlar",
        "Kullanıcının kendi notları: günlük notları (bir güne bağlı) ve serbest notlar. Tarih ya da aralık verirsen "
        "o günlerin notları, sorgu verirsen geçtiği notlar, not_id verirsen o serbest notun tamamı, hiçbiri "
        "yoksa son notlar ve tüm serbest notların listesi gelir.",
        {
            "tarih": _DATE,
            "baslangic": _DATE,
            "bitis": _DATE,
            "sorgu": {"type": "string"},
            "not_id": {"type": "integer", "description": "Serbest notun kimliği"},
        },
    ),
    "planner_gorevleri": _tool(
        "planner_gorevleri",
        "Piyon Planner görevleri: 'aralik' (son tarihi aralıkta olanlar), 'gecikmis', 'tarihsiz' ya da "
        "'acik' (tamamlanmamış hepsi). Her görevin kimliği (id) de gelir.",
        {
            "tur": {"type": "string", "enum": ["aralik", "gecikmis", "tarihsiz", "acik"]},
            "baslangic": _DATE,
            "bitis": _DATE,
        },
        ["tur"],
    ),
    "planner_ara": _tool(
        "planner_ara",
        "Planner görevlerinde başlığa (izin varsa açıklamaya da) göre arar; tamamlananlar dahil.",
        {"sorgu": {"type": "string"}},
        ["sorgu"],
    ),
    "gorev_detayi": _tool(
        "gorev_detayi",
        "Bir Planner görevinin tamamı: açıklaması, sütunu, son tarihi, önceliği.",
        {"gorev_id": {"type": "string"}},
        ["gorev_id"],
    ),
    "odak_kayitlari": _tool(
        "odak_kayitlari",
        "Planner'daki odak (pomodoro) oturumları: gün gün dakika ve hangi göreve çalışıldığı.",
        {"baslangic": _DATE, "bitis": _DATE},
        ["baslangic", "bitis"],
    ),
    "aliskanliklar": _tool(
        "aliskanliklar",
        "Planner alışkanlıkları (kimlikleriyle) ve aralıkta hangi günler yapıldığı.",
        {"baslangic": _DATE, "bitis": _DATE},
        ["baslangic", "bitis"],
    ),
    "finans": _tool(
        "finans",
        "Planner finansı: aralıktaki gelir / gider işlemleri ve toplamlar.",
        {"baslangic": _DATE, "bitis": _DATE},
        ["baslangic", "bitis"],
    ),
    "hafiza_kaydet": _tool(
        "hafiza_kaydet",
        "Kullanıcı hakkında bir ya da birden fazla kalıcı bilgiyi TEK seferde hafızaya yazar (kim olduğu, işi, "
        "projeleri, tercihleri, hedefleri, hayatındaki kişiler). Uzun bir metin ya da birden çok bilgi varsa "
        "hepsini tek tek tur harcamadan `maddeler` listesiyle toplu gönder; her madde ~250 karakteri geçmesin "
        "(aşarsa sistem yine otomatik bölüp eksiksiz kaydeder). Var olan bir maddeyi düzeltiyorsan `yerine_id` ver.",
        {
            "maddeler": {
                "type": "array",
                "description": "Toplu kayıt için bilgi listesi (birden fazla madde veya uzun metin için bunu kullan)",
                "items": {
                    "type": "object",
                    "properties": {
                        "kategori": {"type": "string", "enum": list(memory.CATEGORIES)},
                        "bilgi": {"type": "string", "description": "Kısa, üçüncü tekil şahısla yazılmış cümle"},
                        "yerine_id": {"type": "integer", "description": "Düzeltilen hafıza maddesinin kimliği"},
                    },
                    "required": ["kategori", "bilgi"],
                },
            },
            "kategori": {"type": "string", "enum": list(memory.CATEGORIES)},
            "bilgi": {"type": "string", "description": "Tek bilgi eklerken kısa cümle (uzunsa otomatik bölünür)"},
            "yerine_id": {"type": "integer", "description": "Düzeltilen hafıza maddesinin kimliği"},
        },
        [],
    ),
    "gorev_oner": _tool(
        "gorev_oner",
        "Planner'a yeni görev ÖNERİR (kullanıcı 'Uygula' derse eklenir). Plan istendiğinde her görev için ayrı çağır.",
        {
            "baslik": {"type": "string"},
            "tarih": {"type": "string", "description": "YYYY-AA-GG son tarih; tarihsizse boş bırak"},
            "aciklama": {"type": "string", "description": "İsteğe bağlı görev açıklaması"},
            "neden": {"type": "string", "description": "Tek cümle gerekçe"},
        },
        ["baslik"],
    ),
    "gorev_degistir_oner": _tool(
        "gorev_degistir_oner",
        "Var olan bir Planner görevinde değişiklik ÖNERİR (kullanıcı 'Uygula' derse yapılır): başlık, son tarih "
        "(boş metin = tarihsiz), tamamlandı, sütun ya da açıklamanın sonuna ekleme. Sadece değişecek alanları ver.",
        {
            "gorev_id": {"type": "string"},
            "baslik": {"type": "string"},
            "tarih": {"type": "string", "description": "YYYY-AA-GG; tarihi kaldırmak için boş metin"},
            "tamamlandi": {"type": "boolean"},
            "sutun": {"type": "string", "description": "Panodaki sütun adı"},
            "aciklama_ekle": {"type": "string", "description": "Açıklamanın sonuna eklenecek metin"},
            "neden": {"type": "string"},
        },
        ["gorev_id"],
    ),
    "gorev_sil_oner": _tool(
        "gorev_sil_oner",
        "Bir Planner görevini silmeyi ÖNERİR (kullanıcı onaylarsa silinir). Yalnızca kullanıcı silmek isterse.",
        {"gorev_id": {"type": "string"}, "neden": {"type": "string"}},
        ["gorev_id"],
    ),
    "aliskanlik_isaretle_oner": _tool(
        "aliskanlik_isaretle_oner",
        "Bir alışkanlığı bir gün için yapıldı (ya da yapılmadı) olarak işaretlemeyi ÖNERİR.",
        {"aliskanlik_id": {"type": "string"}, "tarih": _DATE, "yapildi": {"type": "boolean"}},
        ["aliskanlik_id", "tarih"],
    ),
    "para_islemi_oner": _tool(
        "para_islemi_oner",
        "Planner finansına gelir ya da gider kaydı eklemeyi ÖNERİR.",
        {
            "tur": {"type": "string", "enum": ["gelir", "gider"]},
            "tutar": {"type": "number"},
            "tarih": _DATE,
            "kategori": {"type": "string", "description": "Ör. Market, Ulaşım, Maaş"},
            "aciklama": {"type": "string"},
        },
        ["tur", "tutar", "tarih"],
    ),
    "pomodoro_oner": _tool(
        "pomodoro_oner",
        "Piyon Planner'da (web, mobil ve Piyon Log senkron) bir Pomodoro odak seansı ya da mola başlatmayı ÖNERİR.",
        {
            "gorev_id": {"type": "string", "description": "Varsa bağlı Planner görevinin kimliği"},
            "baslik": {"type": "string", "description": "Odaklanılacak işin kısa adı (görev yoksa)"},
            "sure": {"type": "integer", "description": "Dakika (varsayılan 25, en fazla 180)"},
            "mod": {"type": "string", "enum": ["pomo", "shortBreak", "longBreak"]},
        },
        [],
    ),
}


class _Access:
    """Bu konuşmada modelin neye erişebildiği (ayarlardan)."""

    def __init__(self, cfg):
        pcfg = planner.load_config()
        self.text = cfg.include_text  # notlar, yazılan metin, görev açıklamaları, finans
        self.memory = cfg.auto_memory
        self.planner = pcfg.configured
        self.planner_full = pcfg.configured and pcfg.full_access


def _available_tools(access: _Access) -> list:
    # hafiza_kaydet her zaman sunulur: otomatik öğrenme kapalıysa bile kullanıcı
    # sohbette açıkça "bunu hafızaya kaydet" dediğinde kaydedilebilsin.
    names = ["gun_detayi", "aralik_ozeti", "gecmiste_ara", "hafiza_kaydet"]
    if access.text:
        names.append("notlar")
    if access.planner:
        names += ["planner_gorevleri", "planner_ara", "gorev_oner"]
        if access.text:
            names.append("gorev_detayi")
    if access.planner_full:
        names += ["odak_kayitlari", "aliskanliklar", "gorev_degistir_oner", "gorev_sil_oner"]
        names += ["aliskanlik_isaretle_oner", "para_islemi_oner", "pomodoro_oner"]
        if access.text:
            names.append("finans")
    return [_TOOL_SPECS[n] for n in names]


# --- araçlar: okuma ---


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TOOL_RESULT_CHARS else text[:MAX_TOOL_RESULT_CHARS] + "\n…(kısaltıldı)"


def _valid_date(value) -> str:
    return date.fromisoformat(str(value)[:10]).isoformat()


def _date_range(args: dict) -> tuple[str, str]:
    start, end = _valid_date(args["baslangic"]), _valid_date(args["bitis"])
    return (end, start) if end < start else (start, end)


def _tool_gun_detayi(args: dict, ctx: "_Turn") -> str:
    d = _valid_date(args["tarih"])
    # Gün bağlamı Planner görevlerini ve (izin varsa) notu zaten içerir.
    context = ai_context.build_day_context(d, ctx.access.text)
    if not context:
        context = "\n".join([f"{d} ({ai_context.weekday_name(d)}): bu gün için bilgisayar kaydı yok.",
                             *ai_context.planner_lines(d, d, "Bu güne planlanmış görevler")])
    report = db.get_ai_report(d, "day")
    if report:
        context += f"\n\nKayıtlı gün özeti:\n{report['content']}"
    diary = db.get_ai_report(d, "diary")
    if diary:
        context += f"\n\nO günün günlük yazısı (kullanıcının ağzından):\n{diary['content']}"
    return context


def _tool_aralik_ozeti(args: dict, _ctx: "_Turn") -> str:
    start, end = _date_range(args)
    overviews = db.get_day_overviews(start, end)
    reports = db.get_ai_reports_between(start, end, "day")
    lines = [f"{start} – {end}: {len(overviews)} kayıtlı gün, toplam {format_sure(sum(v['total_seconds'] for v in overviews.values()))}"]
    for kind, label in (("month", "Ay özeti"), ("week", "Hafta özeti")):
        for d, r in sorted(db.get_ai_reports_between(start, end, kind).items()):
            lines.append(f"{label} ({d}): {ai_context._first_section(r['content'], 900)}")
    for d in sorted(overviews):
        ov = overviews[d]
        summary = ai_context._first_section(reports[d]["content"], 350) if d in reports else "(özet yok)"
        project = f", en çok: {ov['top_project']}" if ov["top_project"] else ""
        lines.append(f"- {d} ({ai_context.weekday_name(d)}): {format_sure(ov['total_seconds'])}{project} — {summary}")
    lines += ai_context.planner_lines(start, end, "Bu aralıktaki Planner görevleri")
    return "\n".join(lines)


def _tool_gecmiste_ara(args: dict, ctx: "_Turn") -> str:
    query = str(args.get("sorgu", "")).strip()
    if not query:
        return "Boş sorgu."
    sessions = db.search_sessions(query=query, limit=400)
    lines = []
    if sessions:
        by_day: dict[str, dict] = {}
        for s in sessions:
            day = by_day.setdefault(s["start_ts"][:10], {"seconds": 0, "titles": {}})
            day["seconds"] += s["duration_s"]
            key = (s.get("title") or "")[:80]
            day["titles"][key] = day["titles"].get(key, 0) + s["duration_s"]
        lines.append(f"'{query}' geçen oturumlar ({len(sessions)} kayıt, gün gün):")
        for d in sorted(by_day, reverse=True)[:40]:
            top = sorted(by_day[d]["titles"].items(), key=lambda kv: kv[1], reverse=True)[:3]
            lines.append(f"- {d}: {format_sure(by_day[d]['seconds'])} — " + "; ".join(t for t, _ in top))
    if ctx.access.text:
        notes = db.search_journal_notes(query, 15)
        if notes:
            lines += ["", "Günlük notlarında geçtiği yerler:"]
            lines += [f"- {n['date']}: {n['content'].strip()[:300]}" for n in notes]
        free = db.list_notes(query)[:10]
        if free:
            lines += ["", "Serbest notlarda geçtiği yerler:"]
            lines += [f"- [not {n['id']}] {n['title'] or '(başlıksız)'}: {n['content'].strip()[:300]}" for n in free]
    return "\n".join(lines) or f"'{query}' hiçbir kayıtta geçmiyor."


def _note_text(content: str) -> str:
    content = content.strip()
    return content if len(content) <= NOTE_CHARS else content[:NOTE_CHARS] + " …(devamı var)"


def _tool_notlar(args: dict, _ctx: "_Turn") -> str:
    if args.get("not_id"):
        note = db.get_free_note(int(args["not_id"]))
        if not note:
            return "Böyle bir not yok."
        return f"[not {note['id']}] {note['title'] or '(başlıksız)'} (son düzenleme {note['updated_at'][:10]}):\n{_note_text(note['content'])}"

    query = str(args.get("sorgu") or "").strip()
    if query:
        lines = [f"'{query}' geçen notlar:"]
        lines += [f"- {n['date']} günlük notu:\n{_note_text(n['content'])}" for n in db.search_journal_notes(query, 10)]
        lines += [f"- [not {n['id']}] {n['title'] or '(başlıksız)'}:\n{_note_text(n['content'])}" for n in db.list_notes(query)[:10]]
        return "\n".join(lines) if len(lines) > 1 else f"'{query}' hiçbir notta geçmiyor."

    if args.get("tarih") or args.get("baslangic"):
        start = _valid_date(args.get("tarih") or args["baslangic"])
        end = _valid_date(args.get("tarih") or args.get("bitis") or start)
        start, end = min(start, end), max(start, end)
        notes = db.get_notes_between(start, end)
        lines = [f"{d} ({ai_context.weekday_name(d)}) günlük notu:\n{_note_text(n['content'])}"
                 for d, n in sorted(notes.items()) if n["content"].strip()]
        return "\n\n".join(lines) or f"{start} – {end} arasında günlük notu yok."

    lines = ["Son günlük notları:"]
    lines += [f"- {n['date']}: {_note_text(n['content'])[:500]}" for n in db.list_journal_notes(8)]
    free = db.list_notes()
    if free:
        lines += ["", f"Serbest notlar ({len(free)}; tamamı için not_id ile iste):"]
        lines += [f"- [not {n['id']}] {'📌 ' if n['pinned'] else ''}{n['title'] or '(başlıksız)'} — {n['content'].strip()[:160]}"
                  for n in free[:40]]
    return "\n".join(lines)


def _task_lines(tasks: list, ctx: "_Turn") -> str:
    chars = DESCRIPTION_CHARS if ctx.access.text else 0
    return "\n".join(f"- {planner.task_line(t, chars, with_id=True)}" for t in tasks)


def _tool_planner_gorevleri(args: dict, ctx: "_Turn") -> str:
    kind = args.get("tur", "aralik")
    if kind == "gecikmis":
        tasks = planner.open_overdue()
    elif kind == "tarihsiz":
        tasks = planner.open_undated(60)
    elif kind == "acik":
        tasks = [t for t in planner.all_tasks() if not t["done"]][:80]
    else:
        tasks = planner.tasks_between(*_date_range(args))
    return _task_lines(tasks, ctx) or "Görev yok."


def _tool_planner_ara(args: dict, ctx: "_Turn") -> str:
    query = str(args.get("sorgu", "")).strip()
    if ctx.access.text:
        hits = planner.search_tasks(query, 30)
    else:
        needle = planner._normalize(query)
        hits = [t for t in planner.all_tasks() if needle and needle in planner._normalize(t["title"])][:30]
    return _task_lines(hits, ctx) or f"'{query}' geçen görev yok."


def _tool_gorev_detayi(args: dict, _ctx: "_Turn") -> str:
    t = planner.get_task(str(args["gorev_id"]))
    lines = [
        f"{t['title']} (id: {t['id']})",
        f"Durum: {'tamamlandı' if t['done'] else 'açık'}, sütun: {t['status']}, son tarih: {t['due_date'] or 'yok'}, öncelik: {t.get('priority', '-')}",
        "Açıklama:",
        t.get("description_text") or "(açıklama yok)",
    ]
    return "\n".join(lines)


def _tool_odak(args: dict, _ctx: "_Turn") -> str:
    return planner_life.focus_text(*_date_range(args))


def _tool_aliskanliklar(args: dict, _ctx: "_Turn") -> str:
    return planner_life.habits_text(*_date_range(args))


def _tool_finans(args: dict, _ctx: "_Turn") -> str:
    return planner_life.finance_text(*_date_range(args))


# --- araçlar: hafıza ---


def _tool_hafiza_kaydet(args: dict, ctx: "_Turn") -> str:
    items = []
    raw_list = args.get("maddeler")
    if isinstance(raw_list, list):
        items.extend(x for x in raw_list if isinstance(x, dict))
    if args.get("bilgi") or args.get("content"):
        items.append(
            {
                "kategori": args.get("kategori") or args.get("category") or "diger",
                "bilgi": args.get("bilgi") or args.get("content"),
                "yerine_id": args.get("yerine_id") or args.get("replaces_id"),
            }
        )
    if not items:
        return "Kaydedilecek bilgi verilmedi; `maddeler` listesi ya da `bilgi` alanını doldur."
    res = memory.remember_many(items, f"{MEMORY_SOURCE}:{ctx.session_id}")
    if res["added"] or res["updated"]:
        ctx.memory_changed = True
    return res["summary"]


# --- araçlar: öneriler (kullanıcı "Uygula" deyince yapılır) ---


_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _day_label(d: str | None) -> str:
    if not d:
        return "tarihsiz"
    day = date.fromisoformat(d)
    return f"{day.day} {_MONTHS[day.month - 1]}"


def _money(amount: float) -> str:
    """1234.5 -> "1.234,50" (Türkçe yazım)."""
    return f"{amount:,.2f}".translate(str.maketrans(",.", ".,"))


def _tool_gorev_oner(args: dict, ctx: "_Turn") -> str:
    title = str(args.get("baslik", "")).strip()[:200]
    if not title:
        return "Başlık gerekli."
    try:
        due = _valid_date(args["tarih"]) if args.get("tarih") else None
    except ValueError:
        due = None
    ctx.proposals.append({
        "kind": "task_create",
        "title": title,
        "due_date": due,
        "description": str(args.get("aciklama") or "").strip()[:4000],
        "reason": str(args.get("neden") or "").strip()[:300],
        "planner_id": None,
    })
    return "Öneri kullanıcıya 'Uygula' düğmesiyle gösterildi; henüz eklenmedi."


def _tool_gorev_degistir_oner(args: dict, ctx: "_Turn") -> str:
    task = planner.get_task(str(args["gorev_id"]))
    fields, parts = {}, []
    if args.get("baslik"):
        fields["title"] = str(args["baslik"]).strip()[:300]
        parts.append(f"başlık → “{fields['title']}”")
    if "tarih" in args and args["tarih"] is not None:
        fields["due_date"] = _valid_date(args["tarih"]) if str(args["tarih"]).strip() else None
        parts.append(f"son tarih → {_day_label(fields['due_date'])}")
    if args.get("sutun"):
        if args["sutun"] not in planner.columns():
            return f"Panoda '{args['sutun']}' sütunu yok. Sütunlar: {', '.join(planner.columns())}"
        fields["status"] = args["sutun"]
        parts.append(f"sütun → {args['sutun']}")
    elif "tamamlandi" in args and args["tamamlandi"] is not None:
        fields["done"] = bool(args["tamamlandi"])
        parts.append("tamamlandı olarak işaretle" if fields["done"] else "yeniden aç")
    append = str(args.get("aciklama_ekle") or "").strip()[:4000]
    if append:
        parts.append(f"açıklamaya ekle: “{append[:120]}{'…' if len(append) > 120 else ''}”")
    if not parts:
        return "Değişecek bir alan verilmedi."
    ctx.proposals.append({
        "kind": "task_update",
        "task_id": task["id"],
        "summary": f"“{task['title']}”: " + "; ".join(parts),
        "fields": fields,
        "append_description": append,
        "reason": str(args.get("neden") or "").strip()[:300],
        "applied": False,
    })
    return "Değişiklik önerisi kullanıcıya 'Uygula' düğmesiyle gösterildi; henüz yapılmadı."


def _tool_gorev_sil_oner(args: dict, ctx: "_Turn") -> str:
    task = planner.get_task(str(args["gorev_id"]))
    ctx.proposals.append({
        "kind": "task_delete",
        "task_id": task["id"],
        "summary": f"“{task['title']}” görevini sil",
        "reason": str(args.get("neden") or "").strip()[:300],
        "applied": False,
    })
    return "Silme önerisi kullanıcıya gösterildi; kullanıcı onaylamadan silinmez."


def _tool_aliskanlik_oner(args: dict, ctx: "_Turn") -> str:
    day = _valid_date(args["tarih"])
    if day > date.today().isoformat():
        return "Gelecekteki bir güne alışkanlık işaretlenemez."
    habit_id = str(args["aliskanlik_id"])
    habits = planner_life.habits_between(day, day)["habits"]
    habit = next((h for h in habits if h["id"] == habit_id), None)
    if not habit:
        return "Böyle bir alışkanlık yok; önce aliskanliklar aracıyla kimliğe bak."
    done = args.get("yapildi", True) is not False
    action = "yapıldı olarak işaretle" if done else "işaretini kaldır"
    ctx.proposals.append({
        "kind": "habit_log",
        "habit_id": habit_id,
        "date": day,
        "done": done,
        "summary": f"“{habit.get('name')}” · {_day_label(day)}: {action}",
        "reason": "",
        "applied": False,
    })
    return "Öneri kullanıcıya 'Uygula' düğmesiyle gösterildi."


def _tool_para_oner(args: dict, ctx: "_Turn") -> str:
    kind = "income" if args.get("tur") == "gelir" else "expense"
    try:
        amount = round(float(args["tutar"]), 2)
    except (TypeError, ValueError):
        return "Tutar bir sayı olmalı."
    if amount <= 0:
        return "Tutar sıfırdan büyük olmalı."
    day = _valid_date(args["tarih"])
    category = str(args.get("kategori") or "").strip()[:60]
    description = str(args.get("aciklama") or "").strip()[:300]
    label = "Gelir" if kind == "income" else "Gider"
    detail = " — ".join(x for x in (category, description) if x)
    ctx.proposals.append({
        "kind": "money_add",
        "type": kind,
        "amount": amount,
        "date": day,
        "category": category,
        "description": description,
        "summary": f"{label}: {_money(amount)}" + (f" — {detail}" if detail else "") + f" ({_day_label(day)})",
        "reason": "",
        "applied": False,
    })
    return "Öneri kullanıcıya 'Uygula' düğmesiyle gösterildi; henüz kaydedilmedi."


def _tool_pomodoro_oner(args: dict, ctx: "_Turn") -> str:
    mode = str(args.get("mod") or "pomo")
    if mode not in ("pomo", "shortBreak", "longBreak"):
        mode = "pomo"
    try:
        dur = max(1, min(180, int(args.get("sure") or (25 if mode == "pomo" else 5 if mode == "shortBreak" else 15))))
    except (TypeError, ValueError):
        dur = 25
    task_id = str(args.get("gorev_id") or "").strip() or None
    title = str(args.get("baslik") or "").strip()[:200]
    if task_id and not title:
        try:
            title = planner.get_task(task_id).get("title") or ""
        except PlannerError:
            task_id = None
    mode_label = {"pomo": "Pomodoro", "shortBreak": "Kısa mola", "longBreak": "Uzun mola"}[mode]
    label = f"{dur} dk {mode_label}" + (f": “{title}”" if title else "")
    ctx.proposals.append({
        "kind": "focus_start",
        "task_id": task_id,
        "task_title": title,
        "mode": mode,
        "duration": dur,
        "summary": label,
        "reason": "",
        "applied": False,
    })
    return "Pomodoro önerisi kullanıcıya 'Başlat' düğmesiyle gösterildi; henüz başlatılmadı."


_TOOL_HANDLERS = {
    "gun_detayi": _tool_gun_detayi,
    "aralik_ozeti": _tool_aralik_ozeti,
    "gecmiste_ara": _tool_gecmiste_ara,
    "notlar": _tool_notlar,
    "planner_gorevleri": _tool_planner_gorevleri,
    "planner_ara": _tool_planner_ara,
    "gorev_detayi": _tool_gorev_detayi,
    "odak_kayitlari": _tool_odak,
    "aliskanliklar": _tool_aliskanliklar,
    "finans": _tool_finans,
    "hafiza_kaydet": _tool_hafiza_kaydet,
    "gorev_oner": _tool_gorev_oner,
    "gorev_degistir_oner": _tool_gorev_degistir_oner,
    "gorev_sil_oner": _tool_gorev_sil_oner,
    "aliskanlik_isaretle_oner": _tool_aliskanlik_oner,
    "para_islemi_oner": _tool_para_oner,
    "pomodoro_oner": _tool_pomodoro_oner,
}


class _Turn:
    """Bir kullanıcı mesajının yanıtlanması boyunca araçların ortak durumu."""

    def __init__(self, session_id: int, access: _Access):
        self.session_id = session_id
        self.access = access
        self.tools = _available_tools(access)
        self.tool_names = {t["function"]["name"] for t in self.tools}
        self.proposals: list = []
        self.memory_changed = False

    def run(self, call: dict) -> str:
        fn = call.get("function") or {}
        name = fn.get("name")
        if name not in self.tool_names:  # kapalı bir aracı model yine de çağırırsa
            return "Bu araç şu an kullanılamıyor."
        try:
            args = json.loads(fn.get("arguments") or "{}")
            return _clip(_TOOL_HANDLERS[name](args, self))
        except PlannerError as e:
            return f"Planner: {e}"
        except (ValueError, KeyError, TypeError) as e:
            return f"Araç hatası: geçersiz parametre ({e})."


# --- sistem istemi ---


_RULES = """Nasıl konuşursun:
- Türkçe, doğal ve dolaysız; akıllı bir çalışma arkadaşı gibi. Kısa yaz: çoğu yanıt birkaç cümle ya da birkaç madde. Ayrıntı istenirse uzat.
- Kullanıcıyı tanıyorsun: aşağıdaki hafızayı kullan. Bildiğin bir şeyi yeniden sorma, kendini tanıtmasını bekleme, "sen bir yazılımcısın" gibi bildiğini ona anlatma.
- Nasihat verme, ahlak dersi verme; "dinlenmeyi unutma", "kendine iyi bak" gibi kalıp cümleler ve istenmemiş motivasyon konuşması ekleme.
- Kayıtları yorumlarken dikkatli ol: Piyon Log yalnızca bilgisayarda ön plandaki pencereyi görür. Kayıt yoksa kullanıcı başka bir şey yapıyordur (toplantı, telefon, dışarıda, uyku). Bundan "çalışmamışsın", "dağınıktın" gibi yargılar çıkarma.
- Uydurma. Bilmediğin her şeye önce araçlarla bak; bulamazsan bulamadığını açıkça söyle.
- Soru belirsizse en makul yorumu seçip yanıtla; gerekiyorsa sonunda tek kısa soru sor.
- Süreleri yuvarla (ör. "yaklaşık 3,5 saat"); tablo yerine kısa maddeler kullan.

Araçlar:
- Geçmiş, notlar, görevler, odak, alışkanlık ya da para hakkında her soruda önce ilgili araca bak; bağımsız araçları aynı turda birlikte çağırabilirsin.
- "Dün", "geçen salı", "geçen ay" gibi tarihleri bugüne göre kendin hesapla.
- Birden çok kaynağı birleştir: ör. bir proje sorulursa kayıtlar (gecmiste_ara) + notlar + Planner görevleri."""

_MEMORY_RULES = """Hafıza:
- Kullanıcı kendisi hakkında kalıcı bir şey söylediğinde (kim olduğu, işi, projeleri, tercihleri, hedefleri, hayatındaki kişiler) ya da hafızadaki bir bilgiyi düzelttiğinde, yanıt vermeden önce `hafiza_kaydet` çağır. Düzeltmede `yerine_id` ver.
- Kullanıcı uzun bir metin, özgeçmiş ya da birden fazla bilgi verdiğinde hepsini anlamlı kısa maddelere (her biri ~250 karakteri geçmeyecek şekilde) böl ve TEK bir `hafiza_kaydet` çağrısında `maddeler` listesiyle toplu kaydet — ayrı turlar harcama.
- Karakter sınırı gerekçesiyle kaydetmeyi asla reddetme; bir madde 300 karakteri aşsa bile sistem otomatik parçalayıp eksiksiz kaydeder.
- "Kaydettim", "not ettim", "hatırlayacağım" gibi şeyleri yalnızca `hafiza_kaydet` çağırdıysan söyle."""

_NO_MEMORY_RULES = """Hafıza:
- Otomatik hafıza öğrenme Ayarlar'da kapalı; kullanıcı istemeden kendiliğinden hafızaya yazma.
- Ancak kullanıcı açıkça "bunu hafızaya kaydet / unutma / hakkımda bunları bil" derse `hafiza_kaydet` çağırarak isteğini hemen yerine getir. Uzun metinleri anlamlı kısa maddelere bölüp TEK çağrıda `maddeler` listesiyle toplu kaydet; karakter sınırı diye reddetme.
- "Kaydettim" demeyi yalnızca `hafiza_kaydet` çağırdıysan kullan."""

_PLANNER_RULES = """Piyon Planner'da değişiklik:
- Görev ekleme / düzenleme / tamamlama / silme, alışkanlık işaretleme ve para kaydı için ilgili *_oner aracını çağır. Bunlar kullanıcıya "Uygula" düğmeli kart olarak görünür; o tıklayınca yapılır.
- Bu yüzden "ekledim / sildim / işaretledim" deme; "önerdim, Uygula'ya basarsan olur" de (kartlar zaten görünüyor, tekrar sıralama).
- Var olan bir görevi değiştirmek için kimliğine ihtiyacın var: önce planner_ara ya da planner_gorevleri ile bul."""


def _privacy_lines(access: _Access) -> list[str]:
    lines = []
    if not access.text:
        lines.append(
            "- Kullanıcının yazdığı metinler, notları, görev açıklamaları ve finansı sana gönderilmiyor "
            "(Ayarlar → Yapay zekâ → 'yazdığım bütün metinleri ve günlük notlarımı da modele gönder' kapalı). "
            "Bunlar sorulursa nedenini söyle."
        )
    if not access.planner:
        lines.append("- Piyon Planner bağlı değil; görevler sorulursa Ayarlar → Piyon Planner'dan bağlanabileceğini söyle.")
    elif not access.planner_full:
        lines.append(
            "- Planner'a eski izinlerle bağlı: görevleri görüp yeni görev önerebilirsin ama düzenleyemez, odak / alışkanlık / "
            "finansa bakamazsın. Gerekirse Ayarlar → Piyon Planner → 'Yeni izinlerle bağlan' de."
        )
    return lines


def _planner_now(access: _Access, today: str, tomorrow: str) -> list[str]:
    """Sohbetin başında modelin bilmesi gereken görevler: bugün, yarın ve gecikenler (kimlikleriyle)."""
    if not access.planner:
        return []
    try:
        soon = planner.tasks_between(today, tomorrow)
        overdue = planner.open_overdue(today)
    except PlannerError:
        return ["", "Piyon Planner: şu an ulaşılamıyor."]
    lines = []
    if soon:
        lines += ["", "Planner'da bugüne ve yarına tarihli görevler:", *(f"- {planner.task_line(t, with_id=True)}" for t in soon)]
    if overdue:
        lines += ["", f"Gecikmiş açık görevler ({len(overdue)}):", *(f"- {planner.task_line(t, with_id=True)}" for t in overdue[:15])]
    return lines


def _system_prompt(access: _Access, *, compact: bool = False) -> str:
    now = datetime.now()
    today = now.date().isoformat()
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    mem_limit = memory.LOCAL_MAX_PROMPT_CHARS if compact else memory.MAX_PROMPT_CHARS
    lines = [
        "Sen Piyon Log'un içindeki asistansın. Piyon Log, kullanıcının bilgisayarda ne yaptığını kaydeden kişisel, "
        "yerel bir günlüktür; Piyon Planner da onun görev, odak (pomodoro), alışkanlık ve finans uygulamasıdır. "
        "Kullanıcının kayıtlarına, günlüğüne, notlarına ve Planner'ına araçlarla erişirsin.",
        f"Şu an: {today} {ai_context.weekday_name(today)}, saat {now.strftime('%H:%M')}.",
        "",
        memory.prompt_block(with_ids=True, max_chars=mem_limit) or "Hafıza: henüz boş.",
        _RULES,
        "",
        _MEMORY_RULES if access.memory else _NO_MEMORY_RULES,
    ]
    if access.planner:
        lines += ["", _PLANNER_RULES]
    privacy = _privacy_lines(access)
    if privacy:
        lines += ["", "Erişim sınırları:", *privacy]

    summaries = ai_context.recent_summaries((now.date() - timedelta(days=1)).isoformat(), 3 if compact else 7)
    if summaries:
        lines += ["", "Son günlerin özetleri:", *summaries]
    today_ctx = db.get_day_overviews(today, today).get(today)
    if today_ctx:
        lines += ["", f"Bugün şimdiye kadar bilgisayarda: {format_sure(today_ctx['total_seconds'])}, en çok: {today_ctx['top_project'] or '—'}"]
    lines += _planner_now(access, today, tomorrow)
    return "\n".join(lines)


# --- konuşma ---


def _history_message(m: dict) -> dict:
    """Geçmiş mesaj; önerilerin durumu da yazılır ki model neyin uygulandığını bilsin."""
    content = m["content"]
    extra = json.loads(m["extra"]) if m.get("extra") else None
    items = (extra or {}).get("proposals") or []
    if items:
        states = [f"- {_proposal_title(p)}: {'uygulandı' if _applied(p) else 'bekliyor'}" for p in items]
        content += "\n\n[Bu yanıttaki öneriler]\n" + "\n".join(states)
    return {"role": m["role"], "content": content}


def send(session_id: int | None, text: str) -> dict:
    """Kullanıcı mesajını kaydeder, yanıtı üretir ve ikisini de döner."""
    text = (text or "").strip()
    if not text:
        raise AiError("Boş mesaj gönderilemez.")
    cfg = ai_client.require_config()
    access = _Access(cfg)

    now = _now()
    if not session_id:
        session_id = db.create_chat_session(text[:TITLE_CHARS], now)
    history = db.get_chat_messages(session_id, HISTORY_MESSAGES)
    user_id = db.add_chat_message(session_id, "user", text, None, now)

    messages = [{"role": "system", "content": _system_prompt(access, compact=cfg.is_local)}]
    messages += [_history_message(m) for m in history]
    messages.append({"role": "user", "content": text})

    turn = _Turn(session_id, access)
    reply = _converse(messages, cfg, turn)

    extra = {"proposals": turn.proposals} if turn.proposals else {}
    if turn.memory_changed:
        extra["memory_changed"] = True
    assistant_id = db.add_chat_message(session_id, "assistant", reply, json.dumps(extra, ensure_ascii=False) if extra else None, _now())
    db.update_chat_session(session_id, _now())
    if not turn.memory_changed:
        memory.learn_async(f"Kullanıcı: {text}\nAsistan: {reply}", f"{MEMORY_SOURCE}:{session_id}")

    return {
        "session_id": session_id,
        "user": {"id": user_id, "role": "user", "content": text, "created_at": now, "extra": None},
        "assistant": {"id": assistant_id, "role": "assistant", "content": reply, "created_at": _now(), "extra": extra or None},
    }


def _tool_status(tool_calls: list) -> str:
    labels = []
    for call in tool_calls:
        fn = call.get("function") or {}
        name = fn.get("name") or ""
        try:
            args = json.loads(fn.get("arguments") or "{}")
            if not isinstance(args, dict):
                args = {}
        except ValueError:
            args = {}
        if name == "gun_detayi" and args.get("tarih"):
            labels.append(f"{args['tarih']} gününün kaydına bakıyor")
        elif name == "aralik_ozeti" and args.get("baslangic"):
            labels.append(f"{args['baslangic']}–{args.get('bitis', '')} özetine bakıyor")
        elif name == "gecmiste_ara" and args.get("sorgu"):
            labels.append(f'geçmişte "{str(args["sorgu"])[:30]}" arıyor')
        elif name == "notlar":
            labels.append("notlarına bakıyor")
        elif name == "hafiza_kaydet":
            maddeler = args.get("maddeler")
            if isinstance(maddeler, list) and len(maddeler) > 1:
                labels.append(f"hafızaya {len(maddeler)} bilgi kaydediyor")
            else:
                labels.append("hafızaya kaydediyor")
        elif name.startswith("planner_") or name.endswith("_oner"):
            labels.append("Piyon Planner'a bakıyor")
        elif name:
            labels.append("kayıtlarına bakıyor")
    unique = list(dict.fromkeys(labels))
    return (", ".join(unique[:2]) + "…") if unique else "kayıtlarına bakıyor…"


def send_stream(session_id: int | None, text: str):
    """Kullanıcı mesajını kaydeder, asistan yanıtını canlı akışla üretir (SSE olayları)."""
    text = (text or "").strip()
    if not text:
        raise AiError("Boş mesaj gönderilemez.")
    cfg = ai_client.require_config()
    access = _Access(cfg)

    now = _now()
    if not session_id:
        session_id = db.create_chat_session(text[:TITLE_CHARS], now)
    history = db.get_chat_messages(session_id, HISTORY_MESSAGES)
    user_id = db.add_chat_message(session_id, "user", text, None, now)

    messages = [{"role": "system", "content": _system_prompt(access, compact=cfg.is_local)}]
    messages += [_history_message(m) for m in history]
    messages.append({"role": "user", "content": text})

    turn = _Turn(session_id, access)
    yield {"type": "status", "text": "düşünüyor…"}

    reply = None
    tools = turn.tools
    for _round in range(MAX_TOOL_ROUNDS):
        emitted = False
        round_reply = None
        try:
            for event, payload in ai_client.stream_chat(messages, tools=tools, cfg=cfg):
                if event == "delta":
                    emitted = True
                    yield {"type": "delta", "text": payload}
                elif event == "think":
                    yield {"type": "think", "text": payload}
                elif event == "final":
                    round_reply = payload
        except ai_client.AiBadRequest:
            if tools is None:
                raise
            tools = None  # model araçları desteklemiyor: araçsız dene
            if emitted:
                yield {"type": "reset"}
            continue

        if not round_reply:
            break
        if not round_reply["tool_calls"]:
            if round_reply["content"]:
                reply = round_reply["content"]
            break

        if emitted:
            yield {"type": "reset"}
        yield {"type": "status", "text": _tool_status(round_reply["tool_calls"])}
        assistant = {"role": "assistant", "content": round_reply["content"] or "", "tool_calls": round_reply["tool_calls"]}
        if round_reply.get("reasoning_content"):
            assistant["reasoning_content"] = round_reply["reasoning_content"]
        messages.append(assistant)
        for call in round_reply["tool_calls"]:
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": turn.run(call)})

    if not reply:
        for event, payload in ai_client.stream_chat(
            messages + [{"role": "user", "content": "Şimdi bulduklarına göre kısaca yanıtla."}], cfg=cfg
        ):
            if event == "delta":
                yield {"type": "delta", "text": payload}
            elif event == "think":
                yield {"type": "think", "text": payload}
            elif event == "final":
                reply = payload["content"]
    if not reply:
        raise AiError("Model boş yanıt döndürdü.")

    extra = {"proposals": turn.proposals} if turn.proposals else {}
    if turn.memory_changed:
        extra["memory_changed"] = True
    assistant_id = db.add_chat_message(session_id, "assistant", reply, json.dumps(extra, ensure_ascii=False) if extra else None, _now())
    db.update_chat_session(session_id, _now())
    if not turn.memory_changed:
        memory.learn_async(f"Kullanıcı: {text}\nAsistan: {reply}", f"{MEMORY_SOURCE}:{session_id}")

    yield {
        "type": "done",
        "session_id": session_id,
        "user": {"id": user_id, "role": "user", "content": text, "created_at": now, "extra": None},
        "assistant": {"id": assistant_id, "role": "assistant", "content": reply, "created_at": _now(), "extra": extra or None},
    }


def _converse(messages: list, cfg, turn: _Turn) -> str:
    """Araç çağrılarını çözerek son yanıtı üretir."""
    tools = turn.tools
    for _round in range(MAX_TOOL_ROUNDS):
        try:
            reply = ai_client.chat(messages, tools=tools, cfg=cfg)
        except ai_client.AiBadRequest:
            if tools is None:
                raise
            tools = None  # model araçları desteklemiyor: araçsız dene
            continue
        if not reply["tool_calls"]:
            if reply["content"]:
                return reply["content"]
            break
        assistant = {"role": "assistant", "content": reply["content"] or "", "tool_calls": reply["tool_calls"]}
        if reply.get("reasoning_content"):  # düşünen modeller araç turunda bunu geri ister
            assistant["reasoning_content"] = reply["reasoning_content"]
        messages.append(assistant)
        for call in reply["tool_calls"]:
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": turn.run(call)})

    # Araç turları bitti ama metin gelmedi: araçsız son bir yanıt iste.
    final = ai_client.chat(messages + [{"role": "user", "content": "Şimdi bulduklarına göre kısaca yanıtla."}], cfg=cfg)
    if not final["content"]:
        raise AiError("Model boş yanıt döndürdü.")
    return final["content"]


# --- önerileri uygulama ---


def _applied(item: dict) -> bool:
    return bool(item.get("applied") or item.get("planner_id"))


def _proposal_title(item: dict) -> str:
    if item.get("summary"):
        return item["summary"]
    due = f" ({_day_label(item['due_date'])})" if item.get("due_date") else ""
    return f"Yeni görev: {item.get('title', '')}{due}"


def _apply(item: dict):
    kind = item.get("kind") or "task_create"  # 1.4'teki öneriler yalnızca görev ekleme
    if kind == "task_create":
        created = planner.create_task(item["title"], item.get("due_date"), item.get("description") or item.get("reason", ""))
        item["planner_id"] = created["id"]
    elif kind == "task_update":
        fields = dict(item.get("fields") or {})
        if item.get("append_description"):
            current = planner.get_task(item["task_id"], fresh=True).get("description") or ""
            fields["description"] = current + planner.text_to_html(item["append_description"])
        planner.update_task(item["task_id"], fields)
    elif kind == "task_delete":
        planner.delete_task(item["task_id"])
    elif kind == "habit_log":
        planner_life.log_habit(item["habit_id"], item["date"], item["done"])
    elif kind == "money_add":
        tx = planner_life.add_transaction(item["type"], item["amount"], item["date"], item.get("category", ""), item.get("description", ""))
        item["tx_id"] = (tx or {}).get("id")
    elif kind == "focus_start":
        planner_life.start_focus(
            item.get("task_id"),
            item.get("task_title") or "",
            item.get("mode") or "pomo",
            int(item.get("duration") or 25),
        )
    else:
        raise AiError("Bilinmeyen öneri türü.")
    item["applied"] = True


def apply_proposal(message_id: int, index: int) -> dict:
    """Sohbetteki bir öneriyi uygular (görev ekle/düzenle/sil, alışkanlık, para). Bir kez uygulanır."""
    message = db.get_chat_message(message_id)
    extra = json.loads(message["extra"]) if message and message.get("extra") else None
    proposals = (extra or {}).get("proposals") or []
    if not (0 <= index < len(proposals)):
        raise AiError("Öneri bulunamadı.")
    item = proposals[index]
    if not _applied(item):
        _apply(item)
        db.update_chat_message_extra(message_id, json.dumps(extra, ensure_ascii=False))
    return {"proposals": proposals}
