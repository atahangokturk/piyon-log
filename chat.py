"""
Piyon Log - sohbet: kendi geçmişinle konuşmak.

Kullanıcı kayıtları, notları, özetleri ve Piyon Planner görevleri hakkında
soru sorar ("geçen hafta Nomad Box'ta ne yaptım?", "yarın için plan yap").
Model, önüne konan kısa bağlamla yetinmez; gerektiğinde araç çağırır
(geçmişte arama, bir günün detayı, aralık özeti, Planner görevleri).

Görev önerileri doğrudan Planner'a YAZILMAZ: model `gorev_oner` aracıyla
öneri bırakır, panel bunları "Planner'a ekle" düğmeli kartlar olarak
gösterir; karar kullanıcınındır.

Her yanıttan sonra hafıza arka planda güncellenir (memory.learn_async).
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
from ai_client import AiError
from digest import format_sure

HISTORY_MESSAGES = 20
MAX_TOOL_ROUNDS = 5
MAX_TOOL_RESULT_CHARS = 9000
TITLE_CHARS = 60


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


# --- araçlar ---

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "gun_detayi",
            "description": "Belirli bir günün ayrıntılı kaydı: zaman çizelgesi, projeler, siteler, o güne planlanmış Planner görevleri, kayıtlı özet ve not.",
            "parameters": {
                "type": "object",
                "properties": {"tarih": {"type": "string", "description": "YYYY-AA-GG"}},
                "required": ["tarih"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aralik_ozeti",
            "description": "İki tarih arasındaki her gün için toplam süre, en çok proje ve kayıtlı özet. 'Geçen ay / bu hafta ne yaptım' gibi sorular için.",
            "parameters": {
                "type": "object",
                "properties": {
                    "baslangic": {"type": "string", "description": "YYYY-AA-GG"},
                    "bitis": {"type": "string", "description": "YYYY-AA-GG"},
                },
                "required": ["baslangic", "bitis"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gecmiste_ara",
            "description": "Tüm geçmişte pencere başlığı, sekme adresi, yazılan metin ve notlarda kelime arar. Bir konuyu/projeyi/siteyi ne zaman ve ne kadar çalıştığını bulmak için.",
            "parameters": {
                "type": "object",
                "properties": {"sorgu": {"type": "string", "description": "Aranacak kelime veya ifade"}},
                "required": ["sorgu"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "planner_gorevleri",
            "description": "Piyon Planner'daki görevler: bir tarih aralığındakiler, ya da 'gecikmis' / 'tarihsiz' açık görevler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "baslangic": {"type": "string", "description": "YYYY-AA-GG (aralık için)"},
                    "bitis": {"type": "string", "description": "YYYY-AA-GG (aralık için)"},
                    "tur": {"type": "string", "enum": ["aralik", "gecikmis", "tarihsiz"]},
                },
                "required": ["tur"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gorev_oner",
            "description": "Kullanıcıya Piyon Planner'a eklemesi için bir görev ÖNER. Görev hemen eklenmez; kullanıcı onaylarsa eklenir. Plan istendiğinde her görev için ayrı çağır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "baslik": {"type": "string"},
                    "tarih": {"type": "string", "description": "YYYY-AA-GG, son tarih"},
                    "neden": {"type": "string", "description": "Tek cümle gerekçe"},
                },
                "required": ["baslik", "tarih"],
            },
        },
    },
]


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TOOL_RESULT_CHARS else text[:MAX_TOOL_RESULT_CHARS] + "\n…(kısaltıldı)"


def _valid_date(value: str) -> str:
    return date.fromisoformat(str(value)[:10]).isoformat()


def _tool_gun_detayi(args: dict, include_text: bool, _proposals: list) -> str:
    d = _valid_date(args["tarih"])
    # Gün bağlamı Planner görevlerini ve (izin varsa) notu zaten içerir.
    context = ai_context.build_day_context(d, include_text)
    if not context:
        context = "\n".join([f"{d}: bu gün için kayıt yok.", *ai_context.planner_lines(d, d, "Bu güne planlanmış görevler")])
    report = db.get_ai_report(d, "day")
    if report:
        context += f"\n\nKayıtlı gün özeti:\n{report['content']}"
    diary = db.get_ai_report(d, "diary")
    if diary:
        context += f"\n\nKullanıcının o günkü günlük yazısı (onun ağzından):\n{diary['content']}"
    return context


def _tool_aralik_ozeti(args: dict, _include_text: bool, _proposals: list) -> str:
    start, end = _valid_date(args["baslangic"]), _valid_date(args["bitis"])
    if end < start:
        start, end = end, start
    overviews = db.get_day_overviews(start, end)
    reports = db.get_ai_reports_between(start, end, "day")
    if not overviews:
        return f"{start} – {end} arasında kayıt yok."
    lines = [f"{start} – {end}: {len(overviews)} kayıtlı gün, toplam {format_sure(sum(v['total_seconds'] for v in overviews.values()))}"]
    for d in sorted(overviews):
        ov = overviews[d]
        summary = ai_context._first_section(reports[d]["content"], 350) if d in reports else "(özet yok)"
        project = f", en çok: {ov['top_project']}" if ov["top_project"] else ""
        lines.append(f"- {d} ({ai_context.weekday_name(d)}): {format_sure(ov['total_seconds'])}{project} — {summary}")
    lines += ai_context.planner_lines(start, end, "Bu aralıktaki Planner görevleri")
    return "\n".join(lines)


def _tool_gecmiste_ara(args: dict, include_text: bool, _proposals: list) -> str:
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
    if include_text:
        notes = db.search_journal_notes(query, 15)
        if notes:
            lines += ["", "Günlük notlarında geçtiği yerler:"]
            lines += [f"- {n['date']}: {n['content'].strip()[:300]}" for n in notes]
        free = db.list_notes(query)[:10]
        if free:
            lines += ["", "Serbest notlarda geçtiği yerler:"]
            lines += [f"- {n['title'] or '(başlıksız)'}: {n['content'].strip()[:300]}" for n in free]
    return "\n".join(lines) or f"'{query}' hiçbir kayıtta geçmiyor."


def _tool_planner_gorevleri(args: dict, _include_text: bool, _proposals: list) -> str:
    if not planner.is_configured():
        return "Piyon Planner bağlı değil."
    kind = args.get("tur", "aralik")
    try:
        if kind == "gecikmis":
            tasks = planner.open_overdue()
        elif kind == "tarihsiz":
            tasks = planner.open_undated(40)
        else:
            tasks = planner.tasks_between(_valid_date(args["baslangic"]), _valid_date(args["bitis"]))
    except planner.PlannerError as e:
        return str(e)
    return "\n".join(f"- {planner.task_line(t)}" for t in tasks) or "Görev yok."


def _tool_gorev_oner(args: dict, _include_text: bool, proposals: list) -> str:
    title = str(args.get("baslik", "")).strip()[:200]
    if not title:
        return "Başlık gerekli."
    try:
        due = _valid_date(args.get("tarih") or date.today().isoformat())
    except ValueError:
        due = date.today().isoformat()
    proposals.append({"title": title, "due_date": due, "reason": str(args.get("neden", "")).strip()[:300], "planner_id": None})
    return "Öneri kullanıcıya 'Planner'a ekle' düğmesiyle gösterildi."


_TOOL_HANDLERS = {
    "gun_detayi": _tool_gun_detayi,
    "aralik_ozeti": _tool_aralik_ozeti,
    "gecmiste_ara": _tool_gecmiste_ara,
    "planner_gorevleri": _tool_planner_gorevleri,
    "gorev_oner": _tool_gorev_oner,
}


def _run_tool(call: dict, include_text: bool, proposals: list) -> str:
    fn = call.get("function") or {}
    handler = _TOOL_HANDLERS.get(fn.get("name"))
    if handler is None:
        return "Bilinmeyen araç."
    try:
        args = json.loads(fn.get("arguments") or "{}")
        return _clip(handler(args, include_text, proposals))
    except (ValueError, KeyError, TypeError) as e:
        return f"Araç hatası: geçersiz parametre ({e})."


# --- sistem istemi ---


def _system_prompt(include_text: bool) -> str:
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    lines = [
        memory.prompt_block(),
        "Sen Piyon Log'un sohbet asistanısın. Piyon Log, kullanıcının bilgisayarda ne yaptığını "
        "kaydeden kişisel bir günlüktür; Piyon Planner ise kullanıcının görev planlayıcısıdır. "
        "Kullanıcıyı hafızadaki bilgilerden tanıyorsun, ona göre konuş.",
        f"Bugün: {today} ({ai_context.weekday_name(today)}).",
        "Kurallar:",
        "- Türkçe, samimi ve net yanıt ver. Uydurma; bilmiyorsan araçlarla bak.",
        "- Geçmişle ilgili sorularda önce araçları kullan (gun_detayi, aralik_ozeti, gecmiste_ara).",
        "- Plan veya görev istenirse her görev için gorev_oner aracını çağır, sonra planı kısaca anlat.",
        "- Süreleri yuvarla; tablo yerine kısa maddeler kullan.",
    ]
    summaries = ai_context.recent_summaries((date.today() - timedelta(days=1)).isoformat(), 7)
    if summaries:
        lines += ["", "Son günlerin özetleri:", *summaries]
    today_ctx = db.get_day_overviews(today, today).get(today)
    if today_ctx:
        lines += ["", f"Bugün şimdiye kadar: {format_sure(today_ctx['total_seconds'])}, en çok: {today_ctx['top_project'] or '—'}"]
    lines += ai_context.planner_lines(today, tomorrow, "Planner'da bugüne ve yarına planlanmış görevler")
    return "\n".join(line for line in lines if line is not None)


# --- konuşma ---


def send(session_id: int | None, text: str) -> dict:
    """Kullanıcı mesajını kaydeder, yanıtı üretir ve ikisini de döner."""
    text = (text or "").strip()
    if not text:
        raise AiError("Boş mesaj gönderilemez.")
    cfg = ai_client.require_config()

    now = _now()
    if not session_id:
        session_id = db.create_chat_session(text[:TITLE_CHARS], now)
    history = db.get_chat_messages(session_id, HISTORY_MESSAGES)
    user_id = db.add_chat_message(session_id, "user", text, None, now)

    messages = [{"role": "system", "content": _system_prompt(cfg.include_text)}]
    messages += [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": text})

    proposals: list = []
    reply = _converse(messages, cfg, proposals)

    extra = json.dumps({"proposals": proposals}, ensure_ascii=False) if proposals else None
    assistant_id = db.add_chat_message(session_id, "assistant", reply, extra, _now())
    db.update_chat_session(session_id, _now())
    memory.learn_async(f"Kullanıcı: {text}\nAsistan: {reply}", f"sohbet:{session_id}")

    return {
        "session_id": session_id,
        "user": {"id": user_id, "role": "user", "content": text, "created_at": now, "extra": None},
        "assistant": {
            "id": assistant_id,
            "role": "assistant",
            "content": reply,
            "created_at": _now(),
            "extra": {"proposals": proposals} if proposals else None,
        },
    }


def _converse(messages: list, cfg, proposals: list) -> str:
    """Araç çağrılarını çözerek son yanıtı üretir."""
    tools = TOOLS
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
        messages.append({"role": "assistant", "content": reply["content"] or "", "tool_calls": reply["tool_calls"]})
        for call in reply["tool_calls"]:
            messages.append(
                {"role": "tool", "tool_call_id": call.get("id", ""), "content": _run_tool(call, cfg.include_text, proposals)}
            )

    # Araç turları bitti ama metin gelmedi: araçsız son bir yanıt iste.
    final = ai_client.chat(messages + [{"role": "user", "content": "Şimdi bulduklarına göre kısaca yanıtla."}], cfg=cfg)
    if not final["content"]:
        raise AiError("Model boş yanıt döndürdü.")
    return final["content"]


def add_proposal_to_planner(message_id: int, index: int) -> dict:
    """Sohbetteki bir görev önerisini Piyon Planner'a ekler."""
    message = db.get_chat_message(message_id)
    extra = json.loads(message["extra"]) if message and message.get("extra") else None
    proposals = (extra or {}).get("proposals") or []
    if not (0 <= index < len(proposals)):
        raise AiError("Öneri bulunamadı.")
    item = proposals[index]
    if not item.get("planner_id"):
        created = planner.create_task(item["title"], item.get("due_date"), item.get("reason", ""))
        item["planner_id"] = created["id"]
        db.update_chat_message_extra(message_id, json.dumps(extra, ensure_ascii=False))
    return {"proposals": proposals}
