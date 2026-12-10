"""
Piyon Log - yedekleme: parolalı yedek dosyası, Google Drive'a gönderme, geri yükleme.

Neden: veritabanı bu Windows hesabına bağlı bir anahtarla şifreli (crypto_key);
bilgisayar bozulursa ya da değişirse dosyanın kendisi başka yerde açılamaz.
Yedek ise kullanıcının seçtiği PAROLAYLA şifrelenir (SQLCipher export):
parolayı bilen her bilgisayarda açılır, bilmeyen (Google dahil) açamaz.
Parola unutulursa yedek açılamaz.

- create_backup(): yedeği data/backups'a yazar, açıp doğrular; Google Drive
  bağlıysa (gdrive.py) oraya da gönderir. Yerelde son LOCAL_KEEP yedek kalır;
  Drive'da son DRIVE_KEEP yedek kalır, eskiler çöp kutusuna taşınır.
- AutoBackup: ayarda açıksa (varsayılan açık; parola yoksa hiçbir şey yapmaz)
  günde bir yedek alır.
- Geri yükleme iki adımdır, çünkü uygulama çalışırken veritabanı dosyası
  değiştirilemez: stage_restore() yedeği bu bilgisayarın anahtarıyla
  data/restore/pending.db olarak hazırlar; bir sonraki açılışta
  apply_pending_restore() şimdiki veritabanını data/restore/ altına taşır
  (SİLİNMEZ) ve hazırlananı yerine koyar. Bu bilgisayarın yedekleme ve Google
  ayarları geri yüklenen veritabanına aynen taşınır.

Parola DPAPI ile korunarak saklanır (otomatik yedek için gerekir); panele
hiç gönderilmez.
"""

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

import config
import crypto_key
import db
import gdrive

SUFFIX = ".piyonlog"
LOCAL_KEEP = 10
DRIVE_KEEP = 30
MIN_PASSWORD_CHARS = 8
AUTO_EVERY = timedelta(hours=24)
CHECK_INTERVAL_S = 3600
FIRST_CHECK_DELAY_S = 300  # açılışta toplayıcı ve panel önce otursun
KEEP_ON_RESTORE = ("backup.", "google.")  # bu bilgisayara ait ayarlar

_SETTING_PREFIX = "backup."
_lock = threading.Lock()  # elle ve otomatik yedek / geri yükleme üst üste binmesin


class BackupError(Exception):
    """Kullanıcıya gösterilecek yedekleme hatası."""


def _backup_dir() -> Path:
    return config.DB_PATH.parent / "backups"


def _restore_dir() -> Path:
    return config.DB_PATH.parent / "restore"


def _pending() -> Path:
    return _restore_dir() / "pending.db"


def _pending_info() -> Path:
    return _restore_dir() / "pending.json"


def _last_restore_info() -> Path:
    return _restore_dir() / "last.json"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- ayarlar ---


def _settings() -> dict:
    return db.get_settings(_SETTING_PREFIX)


def _password() -> str | None:
    return crypto_key.unprotect_text(_settings().get("backup.password"))


def set_password(password: str):
    password = password or ""
    if len(password) < MIN_PASSWORD_CHARS:
        raise BackupError(f"Parola en az {MIN_PASSWORD_CHARS} karakter olmalı.")
    db.set_settings({"backup.password": crypto_key.protect_text(password)})


def set_auto(enabled: bool):
    db.set_settings({"backup.auto": "1" if enabled else "0"})


def status() -> dict:
    """Panel için durum (parola yok, yalnızca var olup olmadığı)."""
    s = _settings()
    stored = bool(s.get("backup.password"))
    has_password = bool(_password())
    return {
        "has_password": has_password,
        # geri yüklenen yedekte başka bilgisayarın parolası vardı: burada çözülemez
        "password_unreadable": stored and not has_password,
        "auto": s.get("backup.auto", "1") == "1",
        "last_at": s.get("backup.last_at", ""),
        "last_name": s.get("backup.last_name", ""),
        "last_error": s.get("backup.last_error", ""),
        "drive_at": s.get("backup.drive_at", ""),
        "drive_error": s.get("backup.drive_error", ""),
        "local": list_local(),
        "folder": str(_backup_dir()),
        "keep": {"local": LOCAL_KEEP, "drive": DRIVE_KEEP},
        "google": gdrive.public_config(),
        "pending": _read_json(_pending_info()) if _pending().exists() else None,
        "last_restore": _read_json(_last_restore_info()),
    }


# --- yedek alma ---


def _newest_first(folder: Path) -> list[Path]:
    """Yedekler, adlarındaki zamana göre yeniden eskiye (aynı saniyedekiler: -2, -3...)."""

    def order(path: Path) -> tuple:
        stem = path.name[: -len(SUFFIX)]
        head, _, n = stem.rpartition("-") if stem.count("-") > 4 else (stem, "", "1")
        return head, int(n) if n.isdigit() else 0

    return sorted(folder.glob(f"*{SUFFIX}"), key=order, reverse=True) if folder.exists() else []


def list_local() -> list[dict]:
    files = _newest_first(_backup_dir())
    return [
        {"name": p.name, "size": p.stat().st_size, "created_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
        for p in files
    ]


def create_backup() -> dict:
    """Şimdi yedek alır (Drive bağlıysa oraya da gönderir) ve güncel durumu döner."""
    password = _password()
    if not password:
        raise BackupError("Önce bir yedek parolası belirle.")
    with _lock:
        folder = _backup_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"PiyonLog_{datetime.now():%Y-%m-%d_%H-%M-%S}"
        target, n = folder / f"{stem}{SUFFIX}", 1
        while target.exists():  # aynı saniyede ikinci yedek
            n += 1
            target = folder / f"{stem}-{n}{SUFFIX}"
        part = target.with_name(target.name + ".part")
        try:
            db.export_encrypted(str(part), password)
            db.read_backup_stats(str(part), password)  # açılabildiğini doğrula
            part.replace(target)
        except Exception as e:
            part.unlink(missing_ok=True)  # yarım kalan kopya
            db.set_settings({"backup.last_error": f"Yedek alınamadı: {e}"})
            raise BackupError(f"Yedek alınamadı: {e}") from None
        db.set_settings({"backup.last_at": _now(), "backup.last_name": target.name, "backup.last_error": ""})
        _prune_local()
        _send_to_drive(target)
    return status()


def _prune_local():
    """En yeni LOCAL_KEEP yedek kalır (yedekler kaydın kopyasıdır; kayıt veritabanında durur)."""
    for old in _newest_first(_backup_dir())[LOCAL_KEEP:]:
        old.unlink(missing_ok=True)


def _send_to_drive(path: Path):
    """Drive bağlıysa yükler. Hata yerel yedeği bozmaz; durumda gösterilir."""
    if not gdrive.is_connected():
        return
    try:
        gdrive.upload(path)
        gdrive.trash_older(SUFFIX, DRIVE_KEEP)
        db.set_settings({"backup.drive_at": _now(), "backup.drive_error": ""})
    except gdrive.DriveError as e:
        db.set_settings({"backup.drive_error": str(e)})


def list_drive() -> list[dict]:
    return gdrive.list_backups(SUFFIX)


# --- geri yükleme ---


def _local_file(name: str) -> Path:
    path = _backup_dir() / Path(str(name)).name  # klasör dışına çıkılmasın
    if not path.name.endswith(SUFFIX) or not path.exists():
        raise BackupError("Yedek dosyası bulunamadı.")
    return path


def _from_drive(file_id: str, name: str) -> Path:
    name = Path(str(name)).name
    if not name.endswith(SUFFIX):
        raise BackupError("Bu bir Piyon Log yedeği değil.")
    folder = _backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if not path.exists():
        part = path.with_name(path.name + ".part")
        try:
            gdrive.download(str(file_id), part)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
    return path


def stage_restore(password: str = "", name: str = "", drive_id: str = "") -> dict:
    """Yedeği bir sonraki açılışta yerine konacak şekilde hazırlar.
    Parola boşsa kayıtlı yedek parolası denenir."""
    password = password or _password() or ""
    if not password:
        raise BackupError("Bu yedeğin parolasını yaz.")
    with _lock:
        path = _from_drive(drive_id, name) if drive_id else _local_file(name)
        try:
            stats = db.read_backup_stats(str(path), password)
        except ValueError as e:
            raise BackupError(str(e)) from None
        restore_dir = _restore_dir()
        restore_dir.mkdir(parents=True, exist_ok=True)
        part = restore_dir / "pending.db.part"
        part.unlink(missing_ok=True)
        _pending().unlink(missing_ok=True)
        try:
            db.import_backup(str(path), password, str(part), KEEP_ON_RESTORE)
            db.read_backup_stats(str(part), db.machine_key())  # bu bilgisayarda açılıyor mu
            part.replace(_pending())
        finally:
            part.unlink(missing_ok=True)
        info = {"name": path.name, "staged_at": _now(), **stats}
        _pending_info().write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        return info


def cancel_restore():
    """Hazırlanan geri yüklemeyi bırakır (hazırlanan kopya silinir; yedek dosyası durur)."""
    with _lock:
        _pending().unlink(missing_ok=True)
        _pending_info().unlink(missing_ok=True)


def apply_pending_restore() -> str | None:
    """Açılışta, veritabanı açılmadan önce çağrılır: hazırlanan geri yükleme varsa
    şimdiki veritabanını data/restore/ altına taşır ve yedeği yerine koyar."""
    pending = _pending()
    if not pending.exists():
        return None
    info = _read_json(_pending_info()) or {}
    db.close_pool()
    previous = None
    try:
        if config.DB_PATH.exists():
            previous = _restore_dir() / f"log-onceki-{datetime.now():%Y-%m-%d_%H-%M-%S}.db"
            config.DB_PATH.replace(previous)
        pending.replace(config.DB_PATH)
    except OSError as e:
        if previous is not None and previous.exists() and not config.DB_PATH.exists():
            previous.replace(config.DB_PATH)  # yarıda kaldı: eskisi yerinde kalsın, boş veritabanı açılmasın
        print(f"[Piyon Log] Geri yükleme uygulanamadı, bir sonraki açılışta yeniden denenecek: {e}")
        return None
    _pending_info().unlink(missing_ok=True)
    done = {**info, "restored_at": _now(), "previous": str(previous) if previous else ""}
    _last_restore_info().write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
    return f"Yedek geri yüklendi: {info.get('name', '?')}; önceki veritabanı: {previous}"


# --- otomatik yedek ---


class AutoBackup:
    """Ayarda açıksa günde bir yedek alır (parola yoksa hiçbir şey yapmaz)."""

    def __init__(self):
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="piyon-auto-backup", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        if self._stop.wait(FIRST_CHECK_DELAY_S):
            return
        while not self._stop.is_set():
            self.run_once()
            if self._stop.wait(CHECK_INTERVAL_S):
                return

    def run_once(self) -> bool:
        try:
            s = _settings()
            if s.get("backup.auto", "1") != "1" or not _password():
                return False
            last = s.get("backup.last_at")
            if last and datetime.now() - datetime.fromisoformat(last) < AUTO_EVERY:
                return False
            create_backup()
            return True
        except Exception as e:  # yedek hatası kaydı durdurmamalı
            print(f"[Piyon Log] Otomatik yedek alınamadı: {e}")
            return False
