# AGENTS.md — Piyon Log

Bu dosya, projede çalışan yapay zekâ asistanlarının (Claude Code, Codex vb.)
ve yeni geliştiricilerin projeyi hızla kavraması içindir. Kullanıcıya
yönelik anlatım README.md'dedir.

## Ürün

Windows'ta tamamen yerel çalışan kişisel aktivite günlüğü ve planlayıcı.
Ön plandaki pencereyi, tarayıcı sekmesinin adresini ve (redakte edilmiş)
klavye metnini oturumlar hâlinde şifreli bir SQLite (SQLCipher)
veritabanına yazar; panelde gösterir. İsteğe bağlı bir dil modeliyle
gün/hafta/ay özeti, kullanıcının ağzından günlük yazısı, 7 günlük plan ve
sohbet üretir; kullanıcıyı tanıyan düzenlenebilir bir hafıza tutar; Piyon
Planner'la iki yönlü bağlanır. Ürün fikri: geçmişi tutmanın amacı geleceği
kurmak (Günlük: Geçmiş | Bugün | Gelecek). Arayüz ve kod yorumları
**Türkçe**dir; öyle kalmalı.

**Piyon Planner ile ilişki (karar, 2026-12):** iki ayrı proje, birbiriyle
konuşur. Planner satılan, çok kullanıcılı bulut ürünüdür ve görevlerin tek
evidir (kanban, takvim, pomodoro, odak, telefon, bildirim). Log kişisel,
yerel araçtır: gerçekte ne olduğunun kaydı, günlük, plan ile gerçekleşenin
karşılaştırması. Log'a kanban / takvim / pomodoro eklenmez; görevler
Planner'dan okunur ve oraya yazılır. Ham kayıt, klavye metni ve günlük
Planner'a (buluta) gönderilmez.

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
| `crypto_key.py` | DPAPI ile korunan veritabanı anahtarı; ayarlarda saklanan küçük sırlar (`protect_text`) |
| `digest.py` | şablon tabanlı markdown rapor + biçimlendirme yardımcıları |
| `ai_client.py` | modelle konuşma: OpenAI uyumlu `chat()` (araç çağırma, JSON), AI ayarları |
| `ai_context.py` | modele NE gideceği: gün / hafta / ay / plan / günlük yazısı bağlamı (gizlilik ayarına uyar) |
| `ai.py` | özetler (gün/hafta/ay; ay özeti ayın son gününe kaydedilir), günlük yazısı (`diary`, kullanıcının ağzından) ve 7 günlük plan |
| `message_sources.py` | günlük yazısına kullanıcının kendi yazdıkları hangi uygulama / siteden katılsın (`ai.message_sources`) |
| `chat.py` | sohbet: araçlar (gün, aralık, arama, notlar, Planner görev / odak / alışkanlık / finans, `hafiza_kaydet`), uygulanabilir öneriler (`apply_proposal`), oturumlar; hangi aracın verileceği ayarlara bağlı (`_available_tools`) |
| `memory.py` | hafıza: kategorili kısa bilgiler; özet/sohbetten öğrenme, sohbetten anında yazma (`remember`), toparlama (`tidy`); `elle` olanlara dokunmaz |
| `planner.py` | Piyon Planner: tek tıkla bağlanma (tarayıcıda onay, PKCE, `basic`/`full` izin), görev okuma / ekleme / düzenleme / silme, açıklama HTML <-> düz metin, 60 sn önbellek |
| `planner_life.py` | Planner'daki odak (pomodoro başlat/duraklat/bitir), alışkanlık ve finans: okuma, günlük için gün gün özet (`day_extras`), alışkanlık işaretleme, gelir-gider; yalnızca `full` izinle |
| `planner_bridge.py` | Log × Planner köprüsü: Bugün canlı pusulası (görev başına gerçek çalışma süresi), "Günü Kapat" akıllı senkron önerileri ve Analitik "Plan ↔ Gerçekleşen" / alışkanlık–odak korelasyonu |
| `backup.py` | parolalı yedek (SQLCipher export), yerelde son 10, otomatik günlük yedek (`AutoBackup`), iki adımlı geri yükleme (hazırla -> açılışta uygula, eski DB `data/restore`'a taşınır) |
| `gdrive.py` | Google Drive: OAuth masaüstü + PKCE (rastgele portta tek kullanımlık geri dönüş), `drive.file` izni, yükleme / liste / indirme / eskileri çöpe |
| `notes.py` | serbest notlar + günlük notları tek, aranabilir liste |
| `journal.py` | Günlük için bir tarih aralığının gün gün verisi (kayıt + özet + not + görev) |
| `auto_summary.py` | ayarda açıksa saatte bir eksik gün/hafta/ay özetlerini ve günlük yazılarını üreten iş parçacığı |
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
| `journal*.js` | Günlük: `journal.js` yönetir, `journal-views.js` Akış/Hafta/Ay çizer (zaman çizgisi, defter takvimi), `journal-parts.js` ortak parçalar (gün sayfası, kartlar), `journal-day.js` gün çekmecesi |
| `notes.js`, `notes-calendar.js` | Notlar sayfası; küçük ay takvimi (bir güne not yazmak) |
| `chat.js`, `memory.js` | Sohbet (öneri kartları, "Hepsini uygula"), Hafıza ("Hafızayı toparla") |
| `html-safe.js` | `PiyonHtml.sanitize`: Planner açıklamalarındaki HTML'i beyaz listeyle gösterme (uzak görsel yok) |
| `task-editor.js` | `PiyonTaskEditor`: görev penceresi (başlık, sütun, tarih, öncelik, WYSIWYG açıklama, sil) |
| `settings.js` | Ayarlar: yapay zekâ sağlayıcısı, günlük yazısı kaynakları, Piyon Planner bağlantısı |
| `backup.js` | Ayarlar → Yedekleme: parola, şimdi yedekle, Google Drive bağlantısı, geri yükleme |
| `find.js` | Sayfa içi arama (`Ctrl+F`): tüm sayfalarda ve gün çekmecesinde Türkçe duyarlı anlık vurgulama |
| `focus.js` | Özel Odak (Pomodoro) sayfası, ortak zamanlayıcı motoru, üst çubuk canlı hapı, çevrimdışı su damlası + ortam sesi ve masaüstü bildirimi |
| `home-planner.js` | Bugün sayfası canlı Planner pusulası, görev başına gerçekleşen süre ve iki yönlü Pomodoro sayacı |
| `day-close.js` | "Günü Kapat" penceresi: günün kayıtlarıyla Planner görev/alışkanlıklarını karşılaştıran tek tıkla "Uygula" kartları |
| `analytics-planner.js` | Analitik'te "Plan ↔ Gerçekleşen" (14 gün), kör noktalar ve alışkanlık–odak korelasyonu (30 gün) |
| `vendor/toastui/` | Toast UI Editor 3.2.3 (MIT) paketi; nasıl üretildiği `README.md`'de |

## Kurallar

- **Kayıt asla silinmez.** Hiçbir kod yolu `sessions` kayıtlarını silmez.
  Kullanıcının kendi oluşturduğu şeyler (serbest not, sohbet, hafıza
  bilgisi) yalnızca kullanıcının açık isteğiyle silinir. Kullanıcının elle
  düzelttiği yapay zekâ metni (`ai_reports.edited_at` dolu) panelde onay
  alınmadan yeniden üretilmez; otomatik iş yalnızca eksik olanı yazar.
  Şema değişikliği yalnızca ekleme ile yapılır: yeni sütun ->
  `db._ADDED_COLUMNS`, yeni tablo -> `SCHEMA` içinde `CREATE TABLE IF NOT EXISTS`.
- **Ağ yok, üç istisna:** `ai_client.chat` (yapay zekâ), `planner._request`
  (Piyon Planner) ve `gdrive` (Google Drive; yalnızca parolayla şifrelenmiş
  yedek dosyası gider). Üçü de yalnızca kullanıcı panelden ayarladığında
  çalışır. Sohbette notlar, görev açıklamaları ve finans da `ai.include_text`
  kapalıyken modele verilmez (araç hiç sunulmaz). Klavye metni ve notlar modele varsayılan olarak gitmez
  (`ai.include_text`). Günlük yazısı include_text'e bakmaz; yalnızca
  kullanıcının Ayarlar'da seçtiği kaynakların metnini gönderir
  (`ai.message_sources`, varsayılan boş; bkz. `message_sources.py`).
  Otomatik özet ve otomatik günlük yazısı varsayılan kapalı; hafıza öğrenme
  (`ai.auto_memory`) açık ama yapay zekâ ayarlı değilse hiçbir şey yapmaz.
- **Planner bağlantısı kullanıcıya özeldir.** Log, Planner'ın paylaşılan
  `x-api-key`'ini bilmez ve kullanmaz; piyon-api'nin `/app/*` uçlarına
  kullanıcının onayıyla alınmış kendi anahtarıyla (`planner.token`) gider.
  Anahtar yalnızca onu veren API adresine gönderilir (adres değişirse
  silinir), panele hiç gönderilmez. Bağlanma: `planner.start_connect` ->
  Planner'da "İzin ver" -> `/api/planner/callback` -> `planner.finish_connect`.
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
  `has_key` döner). Aynısı yedek parolası ve Google anahtarları için de
  geçerlidir; bunlar ayarlarda DPAPI ile korunarak durur
  (`crypto_key.protect_text`), başka bilgisayarda çözülemez.
- **Yapay zekâ Planner'da kendiliğinden değişiklik yapmaz.** Sohbet `*_oner`
  araçlarıyla öneri bırakır; kullanıcı "Uygula" deyince `chat.apply_proposal`
  yapar. Silme önerisi panelde ayrıca onay ister.
- **Yedek ve geri yükleme:** geri yükleme şimdiki veritabanını silmez,
  `data/restore/log-onceki-*.db` olarak taşır. Çalışan uygulamada veritabanı
  dosyası değiştirilmez; `backup.apply_pending_restore` açılışta,
  `db.init_db`'den önce çalışır.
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

Kurulu sürüm çalışırken yenisi kurulamaz (dosyalar kilitli). 1.4'ten itibaren
çalışan kopya `POST /api/app/quit` ile düzgünce kapatılır (açık oturum
yazılır); daha eskisi tepsiden "Çık" ile kapatılmalıdır.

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
- 1.4: Günlük yazısı (kullanıcının ağzından; seçilen uygulama / sitelerde
  yazdıklarından, `message_sources.py`), elle düzeltilen metin korunur.
  Günlük pano görünümünden defter görünümüne: Akış zaman çizgisi, kâğıt
  sayfası, çizgili ay takvimi. Piyon Planner'a tek tıkla bağlanma
  (kullanıcıya özel anahtar; Planner'da "Bağlı uygulamalar").
- 1.5: Planner ile tam iki yönlü bağlantı (`full` izin; görev düzenle /
  tamamla / sil, görev penceresi ve WYSIWYG açıklama; günde odak,
  alışkanlık, gelir-gider). Daha akıllı sohbet: hafızanın tamamı (16 bin
  karaktere kadar, kullanıcının yazdıkları önce), anında hafızaya yazma,
  notlar ve Planner araçları, "Uygula"lı öneriler, yeni sistem istemi;
  "Hafızayı toparla". Notlar'da takvimden güne not. Parolalı yedek,
  Google Drive'a gönderme, geri yükleme; uygulamanın kendini yeniden
  başlatması (`--restart-after`).
- 1.6: Günlük/özet ve sohbette canlı akış (SSE streaming), araç durumu ve
  düşünce süreci görünümü; yerel model bağlam/timeout iyileştirmeleri.
  Hafıza kaydetme yenilendi: tek işlemde toplu kayıt (`maddeler`), 300
  karakteri aşan uzun metinleri otomatik bölerek eksiksiz kaydetme, ağ
  çağrısı sırasında kilidi bloke etmeme, açık istekte her zaman kaydetme.
  Masaüstü penceresinde metin seçimi (`text_select=True`) ve tüm
  sayfalarda Türkçe uyumlu `Ctrl+F` sayfa içi arama (`web/find.js`).
- 1.7: Piyon Log × Piyon Planner tam entegrasyonu: iki yönlü canlı Pomodoro
  kontrolü (Piyon Log'dan görev seçip başlatma, duraklat/devam, bitir/iptal;
  Planner web/mobil ve bildirimle senkron + sohbette `pomodoro_oner`), Bugün
  sayfasında canlı Planner pusulası ve görev başına otomatik eşleşen çalışma
  süresi, "Günü Kapat" akıllı Plan ↔ Gerçekleşen senkronu ("Uygula" /
  "Hepsini uygula") ve Analitik'te Plan ↔ Gerçekleşen + kör noktalar +
  alışkanlık–odak korelasyonu.
- 1.8: Özel tasarım Odak (Pomodoro) ekranı (`web/focus.js`): 60 çizgili
  canlı kadran, mod sekmeleri, 4'lü döngü göstergesi, Planner görev hedefi
  ve hızlı görev ekleme, üst çubukta her sayfada görünen canlı Odak hapı,
  süre bitince rahatsız etmeyen sentetik su damlası sesi + isteğe bağlı
  çevrimdışı yağmur/sıcak gürültü ve Windows tepsi bildirimi (`/api/notify`).
  Arşivlenmiş ve tamamlanmış (`completed=1`) Planner görevlerinin gecikmiş
  görünmesi düzeltildi; Bugün sayfası 7–5 dengeli sütun düzenine alındı;
  Günlük → Akış'ta doğrudan tek tıkla görev tamamlama, hızlı `🍅` Pomodoro,
  `→ yarın` erteleme ve görev başına `⏱` çalışma süresi rozeti eklendi.
