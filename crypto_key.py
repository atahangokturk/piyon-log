"""
Piyon Log - Windows DPAPI ile korunan sırlar: veritabanı anahtarı ve ayarlarda
saklanan küçük sırlar (yedek parolası, Google bağlantı anahtarı).

Veritabanı anahtarı rastgele üretilir ve Windows DPAPI (CryptProtectData) ile
bu Windows kullanıcı hesabına bağlı olarak şifrelenmiş şekilde diske yazılır.
Anahtar dosyası çalınsa bile, aynı Windows hesabında oturum açılmadan
çözülemez. Bu, "diskteki dosyayı biri kopyalarsa okuyamasın" tehdidine karşı
makul bir korumadır; tam bir güvenlik garantisi değildir (bkz. README).

Aynı nedenle yedeği şifreleyen parola başka bir bilgisayarda açılamaz:
taşınabilir olan yedek dosyasıdır (kullanıcının parolasıyla), anahtar değil.
"""

import base64
import secrets

import win32crypt

import config

KEY_PATH = config.DB_PATH.parent / "key.bin"

# DPAPI'ye ek bağlam olarak veriyoruz; anahtarın başka bir DPAPI korumalı
# veriyle karıştırılmasını zorlaştırır.
_ENTROPY = b"piyon-log-db-key-v1"
_SECRET_ENTROPY = b"piyon-log-secret-v1"


def get_or_create_key() -> str:
    """Şifreleme anahtarını döner; yoksa yeni bir tane üretip DPAPI ile korur."""
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)

    if KEY_PATH.exists():
        protected = KEY_PATH.read_bytes()
        _desc, raw = win32crypt.CryptUnprotectData(protected, _ENTROPY, None, None, 0)
        return raw.decode("utf-8")

    key = secrets.token_hex(32)
    protected = win32crypt.CryptProtectData(
        key.encode("utf-8"), "Piyon Log DB Key", _ENTROPY, None, None, 0
    )
    KEY_PATH.write_bytes(protected)
    return key


def protect_text(text: str) -> str:
    """Küçük bir sırrı bu Windows hesabına bağlı olarak şifreler (ayarlarda saklamak için, base64)."""
    blob = win32crypt.CryptProtectData(text.encode("utf-8"), "Piyon Log", _SECRET_ENTROPY, None, None, 0)
    return base64.b64encode(blob).decode("ascii")


def unprotect_text(value: str | None) -> str | None:
    """protect_text'in tersi. Başka bir bilgisayardan / hesaptan geldiyse (ör. geri
    yüklenen yedekteki ayar) çözülemez: None döner."""
    if not value:
        return None
    try:
        _desc, raw = win32crypt.CryptUnprotectData(base64.b64decode(value), _SECRET_ENTROPY, None, None, 0)
        return raw.decode("utf-8")
    except Exception:  # pywintypes.error, binascii.Error, UnicodeDecodeError
        return None
