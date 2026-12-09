"""
Piyon Log - akşam raporu üretici.

Kullanım:
    python digest.py            # bugünün raporu
    python digest.py 2026-08-28 # belirli bir günün raporu

Rapor şablon tabanlıdır ve hiçbir yere istek atmaz. O gün için panelden
bir yapay zekâ özeti üretilmişse (bkz. ai.py), raporun sonuna eklenir.
"""

import re
import sys
from datetime import date, datetime

import config
import db

AY_ADLARI = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]


def format_sure(saniye: int) -> str:
    """Saniyeyi 'X saat Y dakika' biçiminde okunabilir Türkçe metne çevirir."""
    saniye = int(saniye or 0)
    saat, kalan = divmod(saniye, 3600)
    dakika = kalan // 60
    if saat and dakika:
        return f"{saat} saat {dakika} dakika"
    if saat:
        return f"{saat} saat"
    if dakika:
        return f"{dakika} dakika"
    return "1 dakikadan az"


def format_saat(iso_ts: str) -> str:
    try:
        return datetime.fromisoformat(iso_ts).strftime("%H:%M")
    except Exception:
        return iso_ts


def format_baslik_tarih(date_str: str) -> str:
    try:
        d = date.fromisoformat(date_str)
        return f"{d.day} {AY_ADLARI[d.month - 1]} {d.year}"
    except Exception:
        return date_str


def compute_focus(sessions: list) -> dict:
    """Oturum listesinden odak skorunu türetir.

    config.FOCUS_MIN_SESSION_S'den uzun süren oturumlar "odaklı çalışma"
    sayılır. Skor, odaklı sürenin toplam süreye oranıdır (0-100).
    """
    toplam = sum(s["duration_s"] for s in sessions)
    odakli = sum(s["duration_s"] for s in sessions if s["duration_s"] >= config.FOCUS_MIN_SESSION_S)
    oran = round((odakli / toplam) * 100) if toplam else 0

    derin_calisma = [s for s in sessions if s["duration_s"] >= config.DEEP_WORK_MIN_SESSION_S]
    derin_calisma_saniye = sum(s["duration_s"] for s in derin_calisma)

    return {
        "focus_ratio": oran,
        "focus_seconds": odakli,
        "scattered_seconds": toplam - odakli,
        "deep_work_seconds": derin_calisma_saniye,
        "deep_work_count": len(derin_calisma),
    }


def build_summary(date_str: str) -> dict:
    """O güne ait tüm veriyi tek bir yapılandırılmış özet sözlüğünde toplar."""
    sessions = db.get_sessions_for_day(date_str)
    project_totals = db.get_project_totals(date_str)
    app_totals = db.get_app_totals(date_str)
    toplam_sure = sum(s["duration_s"] for s in sessions)
    focus = compute_focus(sessions)

    return {
        "date_str": date_str,
        "sessions": sessions,
        "project_totals": project_totals,
        "app_totals": app_totals,
        "toplam_sure": toplam_sure,
        **focus,
    }


def render_template_report(summary: dict) -> str:
    """Modele ihtiyaç duymayan, doğrudan verilerden markdown rapor üretir."""
    date_str = summary["date_str"]
    sessions = summary["sessions"]
    project_totals = summary["project_totals"]
    app_totals = summary["app_totals"]
    toplam_sure = summary["toplam_sure"]

    baslik_tarih = format_baslik_tarih(date_str)
    satirlar = [f"# Piyon Log — Günlük Rapor — {baslik_tarih}", ""]

    if not sessions:
        satirlar.append("Bu gün için herhangi bir kayıt bulunamadı.")
        return "\n".join(satirlar) + "\n"

    # --- Günün Özeti ---
    satirlar.append("## Günün Özeti")
    satirlar.append("")
    satirlar.append(f"- Toplam kayıtlı süre: **{format_sure(toplam_sure)}**")
    satirlar.append(f"- Oturum sayısı: **{len(sessions)}**")
    if project_totals:
        en_cok_proje = max(project_totals, key=project_totals.get)
        satirlar.append(
            f"- En çok zaman ayrılan proje: **{en_cok_proje}** "
            f"({format_sure(project_totals[en_cok_proje])})"
        )
    if app_totals:
        en_cok_app = max(app_totals, key=app_totals.get)
        satirlar.append(
            f"- En çok kullanılan uygulama: **{en_cok_app}** "
            f"({format_sure(app_totals[en_cok_app])})"
        )
    satirlar.append(
        f"- Odak skoru: **%{summary['focus_ratio']}** "
        f"({format_sure(summary['focus_seconds'])} kesintisiz, "
        f"{config.FOCUS_MIN_SESSION_S // 60}+ dakikalık bloklarda)"
    )
    satirlar.append("")

    # --- Zaman Çizelgesi ---
    satirlar.append("## Zaman Çizelgesi")
    satirlar.append("")
    for s in sessions:
        baslangic = format_saat(s["start_ts"])
        bitis = format_saat(s["end_ts"])
        proje_etiketi = f" · _{s['project']}_" if s.get("project") else ""
        baslik = s.get("title") or ""
        satirlar.append(
            f"- `{baslangic}–{bitis}` **{s.get('app') or 'Bilinmeyen'}**{proje_etiketi}"
            f"{' — ' + baslik if baslik else ''}"
        )
    satirlar.append("")

    # --- Projeler ---
    if project_totals:
        satirlar.append("## Projeler")
        satirlar.append("")
        for proje, sure in project_totals.items():
            satirlar.append(f"- **{proje}**: {format_sure(sure)}")
        satirlar.append("")

    # --- Uygulamalar ---
    if app_totals:
        satirlar.append("## Uygulamalar")
        satirlar.append("")
        for app, sure in app_totals.items():
            satirlar.append(f"- {app}: {format_sure(sure)}")
        satirlar.append("")

    # --- Notlar / Yazdıkların ---
    notlar = [s for s in sessions if s.get("text") and len(s["text"].strip()) >= 20]
    if notlar:
        satirlar.append("## Notlar / Yazdıkların")
        satirlar.append("")
        for s in notlar:
            baslangic = format_saat(s["start_ts"])
            metin = s["text"].strip().replace("\n", " ")
            satirlar.append(f"- `{baslangic}` ({s.get('app') or 'Bilinmeyen'}): {metin}")
        satirlar.append("")

    return "\n".join(satirlar) + "\n"


def generate_report(date_str: str) -> str:
    markdown = render_template_report(build_summary(date_str))

    note = db.get_note(date_str)
    if note and note["content"].strip():
        markdown += f"\n## Notlarım\n\n{note['content'].strip()}\n"

    ai_report = db.get_ai_report(date_str, "day")
    if ai_report:
        # Modelin "## " başlıkları bu bölümün alt başlığı olsun diye bir seviye iner.
        content = re.sub(r"^(#{2,5}) ", r"#\1 ", ai_report["content"].strip(), flags=re.MULTILINE)
        markdown += f"\n## Yapay Zekâ Yorumu\n\n{content}\n"
    return markdown


def save_report(date_str: str, markdown: str):
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    rapor_yolu = config.REPORTS_DIR / f"{date_str}.md"
    rapor_yolu.write_text(markdown, encoding="utf-8")
    return rapor_yolu


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    date_str = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()

    markdown = generate_report(date_str)
    rapor_yolu = save_report(date_str, markdown)

    print(markdown)
    print(f"[Piyon Log] Rapor kaydedildi: {rapor_yolu}")


if __name__ == "__main__":
    main()
