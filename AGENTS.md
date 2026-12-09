# AGENTS.md — Piyon Log

Bu dosya, projede çalışan yapay zekâ asistanlarının (Claude Code, Codex vb.)
ve yeni geliştiricilerin projeyi hızla kavraması içindir. Kullanıcıya
yönelik anlatım README.md'dedir.

## Ürün

Windows'ta tamamen yerel çalışan kişisel aktivite günlüğü ve planlayıcı.
Ön plandaki pencereyi, tarayıcı sekmesinin adresini ve (redakte edilmiş)
klavye metnini oturumlar hâlinde şifreli bir SQLite (SQLCipher)
veritabanına yazar; panelde gösterir. İsteğe bağlı bir dil modeliyle
gün/hafta/ay özeti, 7 günlük plan ve sohbet üretir; kullanıcıyı tanıyan
düzenlenebilir bir hafıza tutar; Piyon Planner'la iki yönlü bağlanır.
Ürün fikri: geçmişi tutmanın amacı geleceği kurmak (Günlük: Geçmiş |
Bugün | Gelecek). Arayüz ve kod yorumları **Türkçe**dir; öyle kalmalı.

## Çalıştırma

```powershell
python -m pip install -r requirements.txt
python piyon_log.py              # toplayıcı + panel penceresi + tepsi simgesi
python piyon_log.py --background # pencere gizli, sadece tepsi simgesi
python digest.py [YYYY-MM-DD]    # markdown rapor
pyinstaller PiyonLog.spec        # dist/PiyonLog.exe
```

Panel `http://127.0.0.1:8420` üzerinde çalışır. Kurulu `.exe` zaten
çalışıyorsa port doludur: test için `ui_server.PORT` ve `config.DB_PATH`
geçici bir yere yönlendirilerek ayrı bir örnek başlatılabilir (gerçek
veriye dokunmadan).

## Modüller (her birinin tek bir işi var)

| dosya | sorumluluk |
|---|---|
| `piyon_log.py` | giriş noktası; tek örnek kilidi; `DesktopApp`: pencere + tepsi yaşam döngüsü |
| `tray.py` | sistem tepsisi simgesi ve menüsü (pystray); iş mantığı yok, callback alır |
| `collector.py` | oturum mantığı: pencere değişimi, boşta kalma, klavye/fare, oturumu yazma |
| `active_window.py` | ön plandaki pencere (hwnd, exe, başlık) |
| `browser_url.py` | tarayıcı adres çubuğunu UI Automation ile okuyan arka plan iş parçacığı |
| `redact.py` | diske yazmadan önce metin/başlık/URL sansürü |
| `db.py` | TÜM veritabanı erişimi (bağlantı havuzu, şema, geçişler, sorgular) |
| `crypto_key.py` | DPAPI ile korunan veritabanı anahtarı |
| `digest.py` | şablon tabanlı markdown rapor + biçimlendirme yardımcıları |
| `ai_client.py` | modelle konuşma: OpenAI uyumlu `chat()` (araç çağırma, JSON), AI ayarları |
| `ai_context.py` | modele NE gideceği: gün / hafta / ay / plan bağlamı (gizlilik ayarına uyar) |
| `ai.py` | özetler (gün/hafta/ay; ay özeti ayın son gününe kaydedilir) ve 7 günlük plan |
| `chat.py` | sohbet: araçlar (gün, aralık, arama, Planner, görev önerisi), oturumlar |
| `memory.py` | hafıza: kategorili kısa bilgiler; özet/sohbetten öğrenme; `elle` olanlara dokunmaz |
| `planner.py` | Piyon Planner API'si (görev okuma, görev ekleme, 60 sn önbellek) |
| `notes.py` | serbest notlar + günlük notları tek, aranabilir liste |
| `journal.py` | Günlük için bir tarih aralığının gün gün verisi (kayıt + özet + not + görev) |
| `auto_summary.py` | ayarda açıksa saatte bir eksik gün/hafta/ay özetlerini üreten iş parçacığı |
| `api.py` | panelin uç noktaları: `@get` / `@post` ile kayıtlı handler'lar |
| `ui_server.py` | HTTP sunucusu: Host/Origin kontrolü, statik dosyalar, `api` rotalarına yönlendirme |
| `config.py` | tüm sabit ayarlar, frozen (.exe) yol çözümü |

Panel (`web/`, framework'süz düz JS; `index.html`'deki sırayla yüklenir):

| dosya | sorumluluk |
|---|---|
| `app.js` | Bugün, Analitik, Projeler, Ayarlar (sürüm/veri/tema); sayfa gezinme, `PAGE_MODULES` |
| `http.js` | `PiyonHttp` (get/post, hata -> Error) ve `PiyonApi` (bütün uç noktalar tek yerde) |
| `dates.js` | `PiyonDates`: "YYYY-MM-DD" yardımcıları, hafta pazartesi başlar |
| `markdown.js` | `PiyonMarkdown`: HTML kaçışlı küçük çevirici (görüntüleme) + `plain()` |
| `editor.js` | `PiyonEditor.create`: Toast UI tabanlı editör, önizlemeyle başlar, otomatik kayıt |
| `cards.js` | `PiyonCards`: kart tipleri (kayıt, AI özeti, not, görev, öneri, bilgi) |
| `journal*.js` | Günlük: `journal.js` yönetir, `journal-views.js` Sütunlar/Hafta/Ay çizer, `journal-parts.js` ortak parçalar, `journal-day.js` gün çekmecesi |
| `notes.js`, `chat.js`, `memory.js` | Notlar, Sohbet, Hafıza sayfaları |
| `settings.js` | Ayarlar: yapay zekâ sağlayıcısı ve Piyon Planner bağlantısı |
| `vendor/toastui/` | Toast UI Editor 3.2.3 (MIT) paketi; nasıl üretildiği `README.md`'de |

## Kurallar

- **Kayıt asla silinmez.** Hiçbir kod yolu `sessions` kayıtlarını silmez.
  Kullanıcının kendi oluşturduğu şeyler (serbest not, sohbet, hafıza
  bilgisi) yalnızca kullanıcının açık isteğiyle silinir.
  Şema değişikliği yalnızca ekleme ile yapılır: yeni sütun ->
  `db._ADDED_COLUMNS`, yeni tablo -> `SCHEMA` içinde `CREATE TABLE IF NOT EXISTS`.
- **Ağ yok, iki istisna:** `ai_client.chat` (yapay zekâ) ve `planner._request`
  (Piyon Planner). İkisi de yalnızca kullanıcı panelden ayarladığında
  çalışır. Klavye metni ve notlar modele varsayılan olarak gitmez
  (`ai.include_text`). Otomatik özet varsayılan kapalı; hafıza öğrenme
  (`ai.auto_memory`) açık ama yapay zekâ ayarlı değilse hiçbir şey yapmaz.
  Panelde dışarıdan yüklenen hiçbir şey yoktur (CDN yok; editör
  `web/vendor`'da, kullanım istatistiği paketin içinde kapalı).
- **Bağlantı havuzu:** `db.get_connection()` bağlantıyı kapatmaz, havuza
  geri koyar (SQLCipher anahtar türetmesi her açılışta ~0,3 sn). Bloktan
  çıkarken commit edilmemiş iş geri alınır ve `row_factory` sıfırlanır;
  yazan kod `conn.commit()` çağırmalı.
- **Hafıza:** kaynağı `elle` olan bilgiyi yapay zekâ güncellemez/silmez.
  Özet ve sohbetten sonra `memory.learn_async` çağrılır.
- **Gizlilik sırası:** önce dışlama (`config.EXCLUDED_*`, `collector.is_excluded`
  -> metin ve URL hiç toplanmaz), sonra redaksiyon (`redact.py`). URL'lerin
  sorgu/parça kısmı `browser_url.normalize_url`'de her zaman atılır.
- **Klavye kancasında yavaş iş yapılmaz.** `Collector._on_press` içinde UI
  Automation, ağ veya ağır sorgu çağrılmaz; Windows yavaş kancayı sessizce
  kaldırır. Yavaş okumalar `browser_url.UrlWatcher` gibi ayrı iş
  parçacığında yapılıp önbellekten okunur.
- **Yerel sunucu güvenliği:** `ui_server._is_trusted` Host ve Origin
  başlıklarını kontrol eder (DNS rebinding / CSRF). Yeni uç noktalar bu
  kontrolden otomatik geçer; atlatılmamalı.
- **API anahtarı panele geri gönderilmez** (`ai.public_config` sadece
  `has_key` döner).
- Yeni uç nokta = `api.py`'de `@get`/`@post` ile bir fonksiyon (+ `web/http.js`
  içindeki `PiyonApi`'ye bir satır). `if/elif` zinciri yazılmaz. Kullanıcıya
  gösterilecek hata `AiError` / `PlannerError` / `ValueError` fırlatılarak
  verilir (`{"ok": false, "error": ...}` olur).
- Panel çerçevesiz (framework'süz) düz JS'dir; yeni büyük bir özellik kendi
  `web/<özellik>.js` dosyasına gider, `app.js`'e sadece bağlantı noktası
  (`PAGE_TITLES`, `PAGE_MODULES`) eklenir. Sayfa modülü `load()` (ve
  gerekiyorsa `leave()`) verir.
- Derleme çıktıları (`build/`, `dist/`, `installer/`) ve kişisel veri
  (`data/`, `reports/`) asla commit edilmez.

## Sürüm / yayın

Sürüm numarası iki yerde: `config.APP_VERSION` ve `PiyonLogSetup.iss`
(`MyAppVersion`). Yayın: `pyinstaller PiyonLog.spec` -> Inno Setup ile
`installer/PiyonLogSetup.exe` -> GitHub Releases'e yükle (exe repoya girmez).

## Geçmiş (özet)

- 1.0–1.1: toplayıcı, şifreli DB, kart tabanlı panel, proje kuralları,
  geriye dönük sınıflandırma, ısı haritası, Ayarlar sayfası.
- 1.2: sistem tepsisi (pencere kapatılınca gizlenir), tarayıcı sekmesi
  adresleri, Yapay Zekâ sayfası (Ollama / DeepSeek / OpenAI uyumlu),
  yerel sunucuya Host/Origin koruması. Günlük sayfası: ay takvimi, gün
  kartları, markdown not editörü, toplu ve otomatik günlük özet.
  DeepSeek varsayılan modeli `deepseek-flash`.
- 1.3: Günlük yeniden: Sütunlar (Geçmiş | Bugün | Gelecek) / Hafta / Ay
  görünümleri, kart tipleri, gün çekmecesi; hafta ve ay özetleri; 7 günlük
  yapay zekâ planı. Piyon Planner iki yönlü bağlantı. Notlar (tek yerde,
  Toast UI editörü), Sohbet (araç çağıran asistan), Hafıza (kendisi öğrenir,
  kullanıcı düzenler). Yapay zekâ ayarları Ayarlar sayfasına taşındı.
  Veritabanı bağlantı havuzu (panel istekleri ~10 kat hızlandı).
