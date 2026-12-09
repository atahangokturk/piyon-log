"""
Piyon Log - otomatik günlük özet ve günlük yazısı.

Ayarlarda açıksa, arka planda saatte bir:
- "biten günleri özetle" (ai.auto_daily): son LOOKBACK_DAYS gün içinde
  kaydı olup özeti olmayan günleri (bugün hariç; gün bitmeden özetlenmez)
  birer birer özetler; biten son haftanın (Pazartesi–Pazar) ve biten son
  ayın özeti yoksa onları da çıkarır.
- "günlük yazısını kendiliğinden yaz" (ai.auto_diary): aynı günler için
  eksik günlük yazılarını yazar (özetten sonra; yazı özeti de kullanır).
Böylece günlük, kullanıcı hiçbir şeye basmadan kendiliğinden dolar.

İkisi de varsayılan olarak kapalıdır: çevrim içi bir sağlayıcıda her
yazı küçük de olsa bir ücret ve veri gönderimi demektir.
"""

import threading
from datetime import date, timedelta

import ai
import ai_client
import db

CHECK_INTERVAL_S = 3600
FIRST_CHECK_DELAY_S = 60  # açılışta toplayıcı ve panel önce otursun
LOOKBACK_DAYS = 7


class AutoSummarizer:
    def __init__(self):
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="piyon-auto-summary", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        if self._stop.wait(FIRST_CHECK_DELAY_S):
            return
        while not self._stop.is_set():
            self.run_once()
            if self._stop.wait(CHECK_INTERVAL_S):
                return

    def run_once(self) -> int:
        """Eksik özetleri ve günlük yazılarını çıkarır; üretilen yazı sayısını döner."""
        try:
            cfg = ai_client.load_config()
            if not cfg.configured:
                return 0
            done = 0
            for kind, date_str in _missing_jobs(cfg):
                if self._stop.is_set():
                    break
                try:
                    ai.generate(kind, date_str)
                except ai.NothingToWrite:
                    continue  # o aralıkta kayıt yoksa yazılacak bir şey de yok
                done += 1
            return done
        except ai_client.AiError as e:
            # Bağlantı yok / bakiye bitti: bir sonraki turda tekrar denenir.
            print(f"[Piyon Log] Otomatik özet atlandı: {e}")
            return 0
        except Exception as e:
            print(f"[Piyon Log] Otomatik özet hatası: {e}")
            return 0


def _missing_jobs(cfg: ai_client.AiConfig) -> list[tuple[str, str]]:
    """(tür, tarih) listesi: eksik gün özetleri, biten hafta ve ay, eksik
    günlük yazıları. Ayarda kapalı olan tür listeye girmez."""
    jobs = []
    if cfg.auto_daily:
        jobs += [("day", d) for d in ai.days_missing("day", LOOKBACK_DAYS)]

        today = date.today()
        last_sunday = (today - timedelta(days=today.weekday() + 1)).isoformat()
        if not db.get_ai_report(last_sunday, "week"):
            jobs.append(("week", last_sunday))

        last_month_end = (today.replace(day=1) - timedelta(days=1)).isoformat()
        if not db.get_ai_report(last_month_end, "month"):
            jobs.append(("month", last_month_end))

    if cfg.auto_diary:
        jobs += [(ai.DIARY_KIND, d) for d in ai.days_missing(ai.DIARY_KIND, LOOKBACK_DAYS)]
    return jobs
