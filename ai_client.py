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


def _timeout(cfg: AiConfig) -> int:
    return config.AI_LOCAL_TIMEOUT_S if cfg.is_local else config.AI_TIMEOUT_S


def _raise_for_status(response: requests.Response, cfg: AiConfig):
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


def _build_request(messages: list, *, tools: list | None, json_mode: bool, temperature: float, stream: bool, cfg: AiConfig):
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = {"model": cfg.model, "messages": messages, "temperature": temperature, "stream": stream}
    if tools:
        body["tools"] = tools
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if cfg.is_local:
        # Yerel küçük modeller (qwen3.5 vb.) uzun düşünme döngüsüne girip yavaşlamasın.
        body["reasoning_effort"] = "none"
    return url, headers, body


class _ThinkFilter:
    """Akış sırasında `<think>...</think>` bloklarını metinden ayırır (görünür + düşünce)."""

    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self):
        self._buf = ""
        self._in_think = False
        self._started = False

    def feed(self, chunk: str) -> tuple[str, str]:
        if not chunk:
            return "", ""
        self._buf += chunk
        out, think = [], []
        while self._buf:
            if self._in_think:
                idx = self._buf.find(self._CLOSE)
                if idx != -1:
                    if idx:
                        think.append(self._buf[:idx])
                    self._buf = self._buf[idx + len(self._CLOSE) :]
                    self._in_think = False
                    continue
                keep = self._partial(self._buf, self._CLOSE)
                emit = self._buf[: len(self._buf) - keep]
                if emit:
                    think.append(emit)
                self._buf = self._buf[len(self._buf) - keep :]
                break
            idx = self._buf.find(self._OPEN)
            if idx != -1:
                if idx:
                    out.append(self._buf[:idx])
                self._buf = self._buf[idx + len(self._OPEN) :]
                self._in_think = True
                continue
            keep = self._partial(self._buf, self._OPEN)
            emit = self._buf[: len(self._buf) - keep]
            if emit:
                out.append(emit)
            self._buf = self._buf[len(self._buf) - keep :]
            break
        return self._trim_start("".join(out)), "".join(think)

    def flush(self) -> tuple[str, str]:
        if not self._buf:
            return "", ""
        text, self._buf = self._buf, ""
        if self._in_think:
            return "", text
        return self._trim_start(text), ""

    def _trim_start(self, text: str) -> str:
        if not self._started and text:
            text = text.lstrip()
            if text:
                self._started = True
        return text

    @staticmethod
    def _partial(text: str, tag: str) -> int:
        limit = min(len(text), len(tag) - 1)
        for n in range(limit, 0, -1):
            if text.endswith(tag[:n]):
                return n
        return 0


def _merge_tool_deltas(acc: dict, deltas: list):
    for item in deltas:
        idx = item.get("index", 0)
        slot = acc.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
        if item.get("id"):
            slot["id"] = item["id"]
        if item.get("type"):
            slot["type"] = item["type"]
        fn = item.get("function") or {}
        if fn.get("name"):
            slot["function"]["name"] += fn["name"]
        if fn.get("arguments"):
            slot["function"]["arguments"] += fn["arguments"]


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
    timeout_s = _timeout(cfg)
    url, headers, body = _build_request(messages, tools=tools, json_mode=json_mode, temperature=temperature, stream=False, cfg=cfg)

    try:
        response = requests.post(url, json=body, headers=headers, timeout=timeout_s)
    except requests.Timeout:
        raise AiError(f"Model {timeout_s} saniyede yanıt vermedi.") from None
    except requests.ConnectionError:
        hint = " Ollama açık mı?" if cfg.is_local else " İnternet bağlantını kontrol et."
        raise AiError(f"{cfg.base_url} adresine bağlanılamadı.{hint}") from None

    _raise_for_status(response, cfg)

    try:
        message = response.json()["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise AiError("Sağlayıcıdan beklenmeyen bir yanıt geldi.") from None

    # Düşünen modeller (deepseek-r1, qwen3...) iç düşünceyi <think> ile verir.
    content = _THINK_RE.sub("", message.get("content") or "").strip()
    # reasoning_content: DeepSeek gibi düşünen modeller araç turunda bunu geri ister (bkz. chat.py).
    return {"content": content, "tool_calls": message.get("tool_calls") or [], "reasoning_content": message.get("reasoning_content")}


def stream_chat(
    messages: list,
    *,
    tools: list | None = None,
    temperature: float = 0.4,
    cfg: AiConfig | None = None,
):
    """Modelden canlı akışla yanıt alır.

    Sırayla `("delta", metin_parcasi)` ve sonda `("final", yanit_dict)` üretir.
    Generator kapatılırsa (ör. tarayıcı bağlantıyı keserse) üst HTTP isteği de
    kapatılır; yerel model gereksiz yere çalışmaya devam etmez.
    """
    cfg = cfg or require_config()
    timeout_s = _timeout(cfg)
    url, headers, body = _build_request(messages, tools=tools, json_mode=False, temperature=temperature, stream=True, cfg=cfg)

    try:
        response = requests.post(url, json=body, headers=headers, timeout=(15, timeout_s), stream=True)
    except requests.Timeout:
        raise AiError(f"Model {timeout_s} saniyede yanıt vermedi.") from None
    except requests.ConnectionError:
        hint = " Ollama açık mı?" if cfg.is_local else " İnternet bağlantını kontrol et."
        raise AiError(f"{cfg.base_url} adresine bağlanılamadı.{hint}") from None

    try:
        _raise_for_status(response, cfg)
        ctype = (response.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in ctype:
            # Akış desteklemeyen bir sağlayıcı düz JSON döndüyse yine de çalışsın.
            try:
                message = response.json()["choices"][0]["message"]
            except (ValueError, KeyError, IndexError, TypeError):
                raise AiError("Sağlayıcıdan beklenmeyen bir yanıt geldi.") from None
            content = _THINK_RE.sub("", message.get("content") or "").strip()
            if content:
                yield ("delta", content)
            yield (
                "final",
                {
                    "content": content,
                    "tool_calls": message.get("tool_calls") or [],
                    "reasoning_content": message.get("reasoning_content"),
                },
            )
            return

        think_filter = _ThinkFilter()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_acc: dict[int, dict] = {}

        try:
            # Bazı yerel sunucular (Ollama vb.) `text/event-stream` başlığına
            # `charset=utf-8` eklemez; requests bunu ISO-8859-1 saymasın diye
            # ham baytları doğrudan UTF-8 çözüyoruz.
            for raw_line in response.iter_lines(decode_unicode=False):
                if not raw_line:
                    continue
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("reasoning_content"):
                    reasoning_parts.append(delta["reasoning_content"])
                    yield ("think", delta["reasoning_content"])
                if delta.get("tool_calls"):
                    _merge_tool_deltas(tool_acc, delta["tool_calls"])
                text = delta.get("content")
                if text:
                    visible, think = think_filter.feed(text)
                    if think:
                        yield ("think", think)
                    if visible:
                        content_parts.append(visible)
                        yield ("delta", visible)
        except requests.Timeout:
            raise AiError(f"Model {timeout_s} saniyede yanıt vermedi.") from None
        except requests.RequestException:
            raise AiError("Modelle bağlantı akış sırasında kesildi.") from None

        tail, tail_think = think_filter.flush()
        if tail_think:
            yield ("think", tail_think)
        if tail:
            content_parts.append(tail)
            yield ("delta", tail)

        tool_calls = [tool_acc[i] for i in sorted(tool_acc)]
        yield (
            "final",
            {
                "content": "".join(content_parts).strip(),
                "tool_calls": tool_calls,
                "reasoning_content": "".join(reasoning_parts) or None,
            },
        )
    finally:
        response.close()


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
