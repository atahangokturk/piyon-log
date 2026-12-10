"""
Piyon Log - yapay zekâ bağlantısı.

Tek bir istemci: OpenAI uyumlu `/chat/completions`. Ollama (yerel),
DeepSeek, OpenRouter, LM Studio gibi sağlayıcıların hepsi bu biçimi
konuştuğu için sağlayıcı değiştirmek sadece ayar değişikliğidir (bkz.
PRESETS). Ayarlar, API anahtarı dahil, şifreli veritabanının `settings`
tablosunda tutulur.

Bu modül sadece "modelle nasıl konuşulur" sorusunu bilir. Modele NE
gönderileceği ai_context.py'de, özetler ai.py'de, sohbet chat.py'de,
hafıza memory.py'dedir.
"""

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests

import config
import db
import message_sources

PRESETS = {
    "ollama": {
        "label": "Ollama — yerel, ücretsiz, veri bilgisayardan çıkmaz",
        "base_url": "http://localhost:11434/v1",
        "model": "qwen2.5:7b",
        "needs_key": False,
    },
    "deepseek": {
        "label": "DeepSeek — çevrim içi, çok ucuz, daha iyi Türkçe",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
        "needs_key": True,
    },
    "custom": {
        "label": "Özel — OpenAI uyumlu herhangi bir sağlayıcı",
        "base_url": "",
        "model": "",
        "needs_key": False,
    },
}

_SETTING_PREFIX = "ai."
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


class AiError(Exception):
    """Kullanıcıya olduğu gibi gösterilebilecek, Türkçe hata mesajı taşır."""


class AiBadRequest(AiError):
    """Sağlayıcı isteği reddetti (400): ör. model araç çağırmayı desteklemiyor."""


# --- ayarlar ---


@dataclass
class AiConfig:
    provider: str = ""
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    include_text: bool = False  # yazılan metinler + notlar modele gitsin mi
    auto_daily: bool = False  # biten günleri arka planda özetle
    auto_memory: bool = True  # özet ve sohbetlerden hafızayı kendiliğinden güncelle
    auto_diary: bool = False  # biten günlerin günlük yazısını arka planda yaz
    # günlük yazısına metni katılacak kaynaklar (bkz. message_sources.py);
    # include_text'ten bağımsızdır, varsayılan: hiçbiri
    message_sources: tuple = ()

    @property
    def is_local(self) -> bool:
        host = urlsplit(self.base_url).hostname or ""
        return host in ("localhost", "127.0.0.1", "::1")

    @property
    def configured(self) -> bool:
        if self.provider not in PRESETS or not self.base_url or not self.model:
            return False
        return bool(self.api_key) or not PRESETS[self.provider]["needs_key"]


def load_config() -> AiConfig:
    raw = db.get_settings(_SETTING_PREFIX)
    return AiConfig(
        provider=raw.get("ai.provider", ""),
        base_url=raw.get("ai.base_url", ""),
        model=raw.get("ai.model", ""),
        api_key=raw.get("ai.api_key", ""),
        include_text=raw.get("ai.include_text") == "1",
        auto_daily=raw.get("ai.auto_daily") == "1",
        auto_memory=raw.get("ai.auto_memory", "1") == "1",
        auto_diary=raw.get("ai.auto_diary") == "1",
        message_sources=tuple(_load_sources(raw.get("ai.message_sources"))),
    )


def _load_sources(value: str | None) -> list[str]:
    try:
        return message_sources.normalize(json.loads(value or "[]"))
    except (ValueError, TypeError):
        return []


def require_config() -> AiConfig:
    cfg = load_config()
    if not cfg.configured:
        raise AiError("Yapay zekâ henüz ayarlanmadı. Ayarlar sayfasından bir sağlayıcı seç.")
    return cfg


def public_config() -> dict:
    """Panel için ayarlar; API anahtarının kendisi asla dışarı verilmez."""
    cfg = load_config()
    return {
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "has_key": bool(cfg.api_key),
        "include_text": cfg.include_text,
        "auto_daily": cfg.auto_daily,
        "auto_memory": cfg.auto_memory,
        "auto_diary": cfg.auto_diary,
        "message_sources": list(cfg.message_sources),
        "configured": cfg.configured,
        "is_local": cfg.is_local,
        "presets": PRESETS,
    }


def save_config(data: dict):
    """Panelden gelen ayarları doğrular ve kaydeder.

    `api_key` boş gönderilirse mevcut anahtar korunur; silmek için
    `clear_key: true` gönderilir.
    """
    provider = str(data.get("provider", "")).strip()
    base_url = str(data.get("base_url", "")).strip().rstrip("/")
    model = str(data.get("model", "")).strip()
    if provider not in PRESETS:
        raise AiError("Bilinmeyen sağlayıcı.")
    if not base_url.startswith(("http://", "https://")):
        raise AiError("Adres http:// veya https:// ile başlamalı.")
    if not model:
        raise AiError("Model adı boş olamaz.")

    values = {
        "ai.provider": provider,
        "ai.base_url": base_url,
        "ai.model": model,
        "ai.include_text": "1" if data.get("include_text") else "0",
        "ai.auto_daily": "1" if data.get("auto_daily") else "0",
        "ai.auto_memory": "1" if data.get("auto_memory", True) else "0",
    }
    api_key = str(data.get("api_key") or "").strip()
    if data.get("clear_key"):
        values["ai.api_key"] = ""
    elif api_key:
        values["ai.api_key"] = api_key
    db.set_settings(values)


OPTION_KEYS = ("include_text", "auto_daily", "auto_memory", "auto_diary")


def save_options(data: dict):
    """Sağlayıcıya dokunmadan sadece seçenekleri (aç/kapa ve mesaj
    kaynakları) kaydeder."""
    values = {f"ai.{k}": "1" if data[k] else "0" for k in OPTION_KEYS if k in data}
    if "message_sources" in data:
        values["ai.message_sources"] = json.dumps(message_sources.normalize(data["message_sources"]))
    if not values:
        raise AiError("Kaydedilecek seçenek yok.")
    db.set_settings(values)


# --- model çağrısı ---


def chat(
    messages: list,
    *,
    tools: list | None = None,
    json_mode: bool = False,
    temperature: float = 0.4,
    cfg: AiConfig | None = None,
) -> dict:
    """Modelden bir asistan mesajı alır: {"content": str, "tool_calls": [...]}.

    `tools` verilirse model araç çağırabilir (OpenAI biçimi). `json_mode`
    modelden geçerli bir JSON nesnesi ister.
    """
    cfg = cfg or require_config()
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = {"model": cfg.model, "messages": messages, "temperature": temperature, "stream": False}
    if tools:
        body["tools"] = tools
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    try:
        response = requests.post(url, json=body, headers=headers, timeout=config.AI_TIMEOUT_S)
    except requests.Timeout:
        raise AiError(f"Model {config.AI_TIMEOUT_S} saniyede yanıt vermedi.") from None
    except requests.ConnectionError:
        hint = " Ollama açık mı?" if cfg.is_local else " İnternet bağlantını kontrol et."
        raise AiError(f"{cfg.base_url} adresine bağlanılamadı.{hint}") from None

    if response.status_code == 401:
        raise AiError("API anahtarı geçersiz.")
    if response.status_code == 402:
        raise AiError("Sağlayıcı hesabında bakiye yetersiz.")
    if response.status_code == 404:
        raise AiError(f"Model veya adres bulunamadı ('{cfg.model}'). Ollama'da `ollama pull {cfg.model}` gerekebilir.")
    if response.status_code == 400:
        raise AiBadRequest(f"Sağlayıcı isteği reddetti (400): {response.text[:200]}")
    if not response.ok:
        raise AiError(f"Sağlayıcı hata döndürdü ({response.status_code}): {response.text[:200]}")

    try:
        message = response.json()["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise AiError("Sağlayıcıdan beklenmeyen bir yanıt geldi.") from None

    # Düşünen modeller (deepseek-r1, qwen3...) iç düşünceyi <think> ile verir.
    content = _THINK_RE.sub("", message.get("content") or "").strip()
    # reasoning_content: DeepSeek gibi düşünen modeller araç turunda bunu geri ister (bkz. chat.py).
    return {"content": content, "tool_calls": message.get("tool_calls") or [], "reasoning_content": message.get("reasoning_content")}


def complete(system: str, user: str, *, cfg: AiConfig | None = None, temperature: float = 0.4) -> str:
    """Tek soruluk çağrı: sistem talimatı + kullanıcı metni -> yanıt metni."""
    reply = chat([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=temperature, cfg=cfg)
    if not reply["content"]:
        raise AiError("Model boş yanıt döndürdü.")
    return reply["content"]


def complete_json(system: str, user: str, *, cfg: AiConfig | None = None) -> dict:
    """Modelden JSON nesnesi ister ve ayrıştırır; bozuksa AiError."""
    reply = chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        json_mode=True,
        temperature=0.2,
        cfg=cfg,
    )
    text = reply["content"].strip()
    # Bazı modeller JSON'u ```json ... ``` içine sarar.
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise AiError("Model geçerli JSON döndürmedi.") from None
    if not isinstance(data, dict):
        raise AiError("Model beklenen biçimde yanıt vermedi.")
    return data


def test_connection() -> str:
    cfg = load_config()
    if not cfg.configured:
        raise AiError("Önce sağlayıcıyı, modeli (ve gerekiyorsa API anahtarını) kaydet.")
    reply = complete("Kısa yanıt ver.", "Sadece 'tamam' yaz.", cfg=cfg)
    return f"Bağlantı çalışıyor ({cfg.model}): {reply[:60]}"
