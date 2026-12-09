"""
Piyon Log - otomatik günlük özet.

Ayarlardan "her günü otomatik özetle" açıksa, arka planda saatte bir:
- son LOOKBACK_DAYS gün içinde kaydı olup özeti olmayan günleri (bugün
  hariç; gün bitmeden özetlenmez) birer birer özetler;
- biten son haftanın (Pazartesi–Pazar) ve biten son ayın özeti yoksa
  onları da çıkarır.
Böylece günlük, kullanıcı hiçbir şeye basmadan kendiliğinden dolar.

Varsayılan olarak kapalıdır: çevrim içi bir sağlayıcıda her özet küçük
de olsa bir ücret ve veri gönderimi demektir.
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
        """Eksik gün/hafta/ay özetlerini çıkarır; üretilen özet sayısını döner."""
        try:
            cfg = ai_client.load_config()
            if not (cfg.auto_daily and cfg.configured):
                return 0
            done = 0
            for kind, date_str in _missing_jobs():
                if self._stop.is_set():
                    break
                try:
                    ai.summarize(kind, date_str)
                except ai_client.AiError as e:
                    if "kayıt yok" in str(e):
                        continue  # o aralıkta kayıt yoksa özetlenecek bir şey de yok
                    raise
                done += 1
            return done
        except ai_client.AiError as e:
            # Bağlantı yok / bakiye bitti: bir sonraki turda tekrar denenir.
            print(f"[Piyon Log] Otomatik özet atlandı: {e}")
            return 0
        except Exception as e:
            print(f"[Piyon Log] Otomatik özet hatası: {e}")
            return 0


def _missing_jobs() -> list[tuple[str, str]]:
    """(tür, tarih) listesi: eksik gün özetleri, biten hafta ve biten ay."""
    jobs = [("day", d) for d in ai.days_missing_summary(LOOKBACK_DAYS)]

    today = date.today()
    last_sunday = (today - timedelta(days=today.weekday() + 1)).isoformat()
    if not db.get_ai_report(last_sunday, "week"):
        jobs.append(("week", last_sunday))

    last_month_end = (today.replace(day=1) - timedelta(days=1)).isoformat()
    if not db.get_ai_report(last_month_end, "month"):
        jobs.append(("month", last_month_end))
    return jobs
