# Piyon Log

Windows'ta **tamamen yerel** çalışan kişisel aktivite günlüğü ve planlayıcı.
Gün içinde bilgisayarda ne yaptığınızı sessizce kaydeder (ön plandaki
pencere, tarayıcı sekmesinin adresi, sansürlenmiş klavye metni), bunu
şifreli bir veritabanında tutar ve okunur bir güne çevirir: özet, sizin
ağzınızdan günlük yazısı, önümüzdeki günlerin planı. ActivityWatch,
ManicTime, RescueTime mantığında ama kişisel ve kapalı devre.

Kaydı tutmanın amacı geleceği kurmaktır: Piyon Log geçmişi özetler, sizi
tanır (hafıza), bugünü gösterir ve önümüzdeki günleri planlamanıza yardım
eder.

## Neler yapar?

- **Bugün:** günün süresi, odak ve derin çalışma, bağlam değişimi, gün
  şeridi ve oturum oturum akış; canlı "şu an" kartı.
- **Günlük (geçmiş · bugün · gelecek):** defter gibi okunan zaman çizgisi
  (Akış / Hafta / Ay). Her günde kayıt, yapay zekâ özeti, ❦ sizin
  ağzınızdan **günlük yazısı**, not, Planner görevleri, o günün odak süresi,
  alışkanlıkları ve gelir-giderleri. Gelecek günlerde 7 günlük plan.
- **Sohbet:** kendi verinizle konuşun ("bu hafta zamanım nereye gitti?",
  "Nomad Box hakkında ne not almıştım?"). Sizi tanır; kayıtlara, notlara
  ve Planner'a kendisi bakar; söylediklerinizi hafızaya yazar. Planner'da
  yapılacak işleri tek tıkla uygulanan öneriler olarak getirir.
- **Hafıza:** Piyon Log'un sizi tanımak için tuttuğu kısa bilgiler; kendisi
  öğrenir, siz görür, düzeltir, silersiniz, istediğinizde toparlatırsınız.
- **Notlar:** serbest notlar ve gün notları tek, aranabilir listede;
  takvimden bir gün seçip o güne yazma; gelişmiş editör.
- **Piyon Planner ile iki yönlü bağlantı:** görevleri görme, ekleme,
  düzenleme (görsel editörle açıklama), tamamlama, silme; odak (pomodoro),
  alışkanlık ve finans kayıtları.
- **Yedekleme:** parolanızla şifrelenen yedek, günde bir kendiliğinden;
  isterseniz Google Drive'a da (Drive programı gerekmez). Başka bir
  bilgisayara geri yüklenebilir.
- **Analitik ve Projeler:** 365 günlük ısı haritası, uygulama ve proje
  toplamları; pencere başlığından proje eşleştirme kuralları.

**Temel ilke:** Tüm kayıt ve işleme bu bilgisayarda kalır. Dışarıya istek
yalnızca sizin açıkça ayarladığınız üç yere gider: **yapay zekâ** (özet,
günlük yazısı, plan, sohbet; yerel Ollama seçerseniz yine hiçbir şey
dışarı çıkmaz), **Piyon Planner** ve **Google Drive** (yalnızca parolayla
şifrelenmiş yedek dosyası). Bkz. "Yapay zekâ", "Piyon Planner",
"Yedekleme".

## Kurulum

**Hazır kurulum (önerilen):** [Releases](https://github.com/atahangokturk/piyon-log/releases)
sayfasından son `PiyonLogSetup.exe`'yi indirip çalıştırın. Python
gerekmez. Kurulumda "Bilgisayar açılınca otomatik başlat" seçilirse Piyon
Log oturum açılışında saatin yanındaki simgesiyle sessizce başlar. Güncellerken Piyon Log açıksa önce simgesine sağ tıklayıp
**Çıkış** deyin, sonra yeni kurulumu çalıştırın; verileriniz korunur.

**Kaynaktan çalıştırma (geliştiriciler için):** Python 3.11+ gerekir.

```powershell
python -m pip install -r requirements.txt
python piyon_log.py
```

## Kullanım

(Kurulum dosyasıyla kurduysanız bu adımlar gerekmez; aşağıdaki "Panel" ve
sonraki bölümlerden devam edin.)

### 1. Uygulamayı başlatma (kaynaktan)

```powershell
python piyon_log.py
```

Bu, **tek ve önerilen** giriş noktasıdır: toplayıcıyı arka planda başlatır
VE canlı paneli aynı anda açar — tek uygulama, tek pencere. Zaten
çalışıyorsa ikinci bir kopya açmaz, sadece panel penceresini gösterir.

**Sistem tepsisi:** Uygulama çalıştığı sürece saatin yanında Piyon Log
simgesi durur. Pencereyi kapatmak (X) uygulamayı kapatmaz, sadece gizler —
kayıt sürer. Simgeye tıklayınca panel geri açılır; tamamen çıkmak için
simgeye sağ tıklayıp **Çıkış** deyin.

Konsol penceresi olmadan (sessiz, pencere de açmadan, sadece tepsi
simgesiyle — otomatik başlatma için) çalıştırmak istersen:

```powershell
pythonw.exe piyon_log.py --background
```

Toplayıcıyı veya paneli **ayrı ayrı** çalıştırmak isteyenler için
`main.py` (sadece toplayıcı) ve `ui_server.py` (sadece panel) hâlâ
bağımsız olarak kullanılabilir.

### 2. Günlük rapor alma

Akşam, o güne kadar toplanan verilerden bir rapor üretmek için:

```powershell
python digest.py             # bugünün raporu
python digest.py 2026-08-28  # belirli bir günün raporu
```

Rapor hem terminale yazdırılır hem de `reports/GÜN.md` olarak kaydedilir.

### 3. Panel

Panel, `python piyon_log.py` (ya da kurulu `PiyonLog.exe`) ile birlikte
kendi penceresinde açılır; tarayıcıdan da `http://127.0.0.1:8420`
adresinden ulaşılır. Ek bir bağımlılık gerektirmez, veri dışarı çıkmaz.
Soldaki menüde sayfalar:

| sayfa | ne var |
|---|---|
| **Bugün** | toplam süre, odak süresi, derin çalışma, bağlam değişimi, odak skoru (önceki günlere göre trendle); gün şeridi; oturumlar akışı (yazdığınız metin ve sekme adresi kartın içinde). ‹ › ile geçmiş günler; günün raporu **.md** ya da **PDF** olarak alınır. |
| **Günlük** | geçmiş · bugün · gelecek defteri (aşağıda "Günlük") |
| **Notlar** | serbest notlar, gün notları, takvim (aşağıda "Notlar") |
| **Sohbet** | yapay zekâyla kendi verin üzerine konuşma (aşağıda "Sohbet") |
| **Hafıza** | Piyon Log'un seni nasıl tanıdığı (aşağıda "Hafıza") |
| **Analitik** | 365 günlük ısı haritası, uygulama toplamları |
| **Projeler** | "anahtar kelime → proje" kuralları, proje toplamları, geriye dönük sınıflandırma |
| **Ayarlar** | yapay zekâ, günlük yazısı kaynakları, Piyon Planner, yedekleme, tema, veri klasörü |

Üst çubuktaki arama kutusuyla **tüm geçmiş günlerde** başlık, metin ve
adres içinde arama yapılır. Bir oturumun proje etiketine tıklayarak
projesini elle düzeltebilirsiniz. Gece yarısı geçince panel kendiliğinden
yeni güne geçer.

### 4. Masaüstü kısayolları (bir program gibi kullanmak için)

```powershell
python install_desktop_icons.py             # kurar
python install_desktop_icons.py --status    # kurulu mu kontrol eder
python install_desktop_icons.py --uninstall # kaldırır
```

Masaüstüne, `piyon-log.png`'den üretilen özel bir simgeyle (bkz.
`piyon-log.ico`) iki kısayol ekler:

- **"Piyon Log"** — toplayıcıyı VE canlı paneli birlikte başlatır (çift
  tıklamak yeterli). Zaten çalışıyorsa ikinci bir kopya açmaz, sadece
  pencereyi gösterir.
- **"Piyon Log Rapor Al"** — o güne kadar toplanan verilerden anında bir
  rapor üretir, ekranda gösterir ve `reports/GÜN.md` olarak kaydeder.

Artık terminal açmadan, sıradan bir Windows programı gibi simgelere çift
tıklayarak kullanabilirsiniz.

### 5. Bilgisayar açılınca otomatik başlatma

```powershell
python install_startup.py             # kurar (Başlangıç klasörüne kısayol ekler)
python install_startup.py --status    # kurulu mu kontrol eder
python install_startup.py --uninstall # kaldırır
```

Kurulum, Windows "Başlangıç" (`shell:startup`) klasörüne `pythonw.exe`
ile `piyon_log.py --background`'ı konsolsuz VE penceresiz başlatan bir
kısayol ekler. Böylece oturum açılışında toplayıcı + panel sessizce
çalışmaya başlar (panel penceresi açılmaz); görmek isterseniz masaüstündeki
"Piyon Log" simgesine tıklamanız yeterli — uygulama zaten çalıştığı için
anında pencereyi açar.

## `.exe` olarak derleme (Python kurmadan dağıtmak için)

ActivityWatch gibi araçların yaptığının aynısı: [PyInstaller](https://pyinstaller.org)
ile Python'u ve tüm bağımlılıkları tek bir `.exe` içine gömebilirsiniz —
kullanan kişinin Python kurmasına gerek kalmaz.

```powershell
python -m pip install pyinstaller
pyinstaller --onefile --windowed --name PiyonLog --icon piyon-log.ico --add-data "web;web" piyon_log.py
```

Sonuç `dist/PiyonLog.exe` — tek dosya, çift tıklayınca toplayıcıyı ve
paneli birlikte başlatır. Kendi veri/rapor klasörünü `.exe`'nin
bulunduğu dizinin yanında oluşturur (bkz. `config.py`'deki
`sys.frozen` kontrolü). `PiyonLog.spec` dosyası aynı build tarifini
saklar; sadece `pyinstaller PiyonLog.spec` çalıştırarak da
tekrarlayabilirsiniz.

Gerçek bir kurulum dosyası (`PiyonLogSetup.exe` — Program Files'a
kopyalayan, Başlangıç/Masaüstü kısayollarını kendisi oluşturan,
kaldırma seçeneği sunan) için üzerine [Inno Setup](https://jrsoftware.org/isinfo.php)
(ücretsiz) kullanılır; betik depoda hazır: `PiyonLogSetup.iss`.

Kod imzalama için $200-400/yıl ödemeniz şart değil: açık kaynak
projelere ücretsiz sertifika veren [SignPath.io](https://signpath.io)
gibi seçenekler var. İmzalamadan dağıtırsanız Windows SmartScreen bir
uyarı gösterir, kullanıcı "yine de çalıştır" der — küçük açık kaynak
araçların çoğu böyle başlar.

## Sürüm yayınlama

Sürüm numarası iki yerdedir: `config.APP_VERSION` ve `PiyonLogSetup.iss`
(`MyAppVersion`). `pyinstaller PiyonLog.spec` ile `dist/PiyonLog.exe`,
Inno Setup ile `installer/PiyonLogSetup.exe` üretilir ve GitHub
Releases'e yüklenir. Derleme çıktıları ve kişisel veri (`data/`,
`reports/`, `build/`, `dist/`, `installer/`) repoya girmez (`.gitignore`).

## `data/log.db` hakkında

Bu, tüm oturum kayıtlarınızın tutulduğu tek veritabanı dosyasıdır. **Program
hiçbir zaman, hiçbir koşulda kendiliğinden bu dosyadaki kayıtları silmez**
— ne toplayıcıda (`collector.py`), ne panelde (`ui_server.py`), ne de
raporlamada (`digest.py`) böyle bir kod yoktur. Toplayıcı çalıştığı sürece
veriler sadece birikir. Dosyayı silmenin tek yolu, siz kendiniz elle
silmenizdir. (Panelden yalnızca sizin oluşturduğunuz şeyleri — serbest
not, sohbet, hafıza bilgisi — kendi isteğinizle silebilirsiniz; oturum
kayıtları asla silinmez.)

**Şifreleme:** Veritabanı [SQLCipher](https://www.zetetic.net/sqlcipher/)
ile şifrelenir. Anahtar, ilk çalıştırmada rastgele üretilir ve Windows
DPAPI (`crypto_key.py`) ile bu Windows hesabına bağlı olarak `data/key.bin`
içinde saklanır — dosyalar kopyalansa bile başka bir bilgisayarda veya
başka bir Windows hesabında açılamaz. Önceki bir sürümden şifresiz bir
`log.db` geliyorsa, ilk açılışta otomatik olarak şifreli hâle taşınır ve
orijinali `log.db.bak` olarak saklanır.

Anahtar bu bilgisayara bağlı olduğu için bilgisayar bozulursa ya da
değişirse `log.db` başka yerde açılamaz; bunun için **Yedekleme** var
(aşağıda): yedek sizin parolanızla şifrelenir ve her bilgisayarda açılır.

## Windows Defender istisnası

Piyon Log, aktivite takibi için global bir klavye dinleyicisi kullanır.
Bu, teknik olarak bir "keylogger" davranışıdır ve Windows Defender veya
başka bir antivirüs bunu şüpheli olarak işaretleyebilir. **Bu beklenen bir
durumdur** — araç yalnızca kendi makinenizde, kendiniz için çalışır ve
hiçbir veri dışarı gönderilmez.

Uyarı almamak için proje klasörünü Defender istisnalarına ekleyebilirsiniz:

1. Windows Ayarlar → Gizlilik ve Güvenlik → Windows Güvenliği → Virüs ve
   tehdit koruması → Ayarları yönet → Dışlamalar → Dışlama ekle.
2. "Klasör" seçin ve `piyon-log` proje klasörünün tam yolunu gösterin.

## Nasıl çalışır?

- **Oturum (session):** Aynı pencerede kesintisiz geçirilen süre. Aktif
  pencere (uygulama) değiştiğinde veya ~90 saniye hareketsizlik olduğunda
  oturum kapanır ve veritabanına yazılır.
- **Aşırı parçalanmayı önleme:** Bazı uygulamalar pencere başlığına oynak
  bilgi ekler (tarayıcıda sekme sayısı, okunmamış e-posta sayacı gibi).
  Aynı uygulamada başlık `config.MIN_TITLE_CHANGE_S` (varsayılan 5) saniyeden
  daha sık değişirse oturum bölünmez, devam eder. Ayrıca hareketsizlik
  yüzünden bir oturum kapatıldıktan sonra, siz gerçekten bir şey yapana
  kadar aynı pencerede tekrar tekrar boş oturum açılmaz.
- **Fare varlık algılama:** Fare hareketi/tıklaması hiçbir konum veya
  içerik kaydetmez; sadece "kullanıcı burada" sinyali olarak boşta kalma
  sayacını sıfırlar. Böylece sadece mouse ile okuduğunuz bir sayfa,
  klavyeye dokunmadığınız için yanlışlıkla "boşta" sayılmaz.
- **Dışlama listesi (birincil koruma):** `config.py` içindeki
  `EXCLUDED_APPS` ve `EXCLUDED_TITLE_KEYWORDS` listelerine giren
  uygulama/pencerelerde (parola yöneticileri, bankacılık vb.) klavye metni
  **hiç toplanmaz**, sadece süre ve uygulama adı kaydedilir.
- **Redaksiyon (ikincil koruma):** Toplanan metin diske yazılmadan önce
  `redact.py` üzerinden geçer; e-posta, IBAN, kart numarası ve 6+ haneli
  sayı dizileri maskelenir.
- **Sekme adresleri:** Chrome, Edge, Brave, Opera, Vivaldi ve Firefox'ta
  aktif sekmenin adresi Windows UI Automation ile adres çubuğundan okunur
  (eklenti gerekmez) ve oturumla birlikte kaydedilir; panelde kartın
  altında tıklanabilir link olarak görünür, aramada da bulunur. Adresin
  `?` ve `#` sonrası (oturum anahtarları, arama terimleri) her zaman atılır;
  dışlanan pencerelerde adres hiç kaydedilmez. Kapatmak için
  `config.CAPTURE_BROWSER_URLS = False`.
- **Proje eşleştirme:** Pencere başlığı `config.PROJECT_MAP` içindeki
  anahtar kelimelerle eşleşirse oturum ilgili Piyon Co. projesine
  (Nomad Box, Köpek Atık Toplama Aparatı, SpaBook, ...) atanır.

## Ayarları özelleştirme (`config.py`)

- `EXCLUDED_APPS` / `EXCLUDED_TITLE_KEYWORDS`: kendi hassas
  uygulamalarınızı/pencerelerinizi mutlaka buraya ekleyin.
- `PROJECT_MAP`: yalnızca ilk kurulumda veritabanına kopyalanan
  varsayılan proje kuralları. Kalıcı yönetim için panelin "Projeler"
  sekmesini kullanın.
- `POLL_INTERVAL_S` / `IDLE_TIMEOUT_S`: yoklama sıklığı ve boşta kalma
  eşiği.
- `CAPTURE_BROWSER_URLS`: tarayıcı sekme adreslerini kaydet / kaydetme.
- Yapay zekâ ve Piyon Planner ayarları burada değil, paneldeki **Ayarlar** sayfasındadır.

## Günlük: geçmiş, bugün, gelecek

Günlük bir pano değil, bir defterdir: günler dikey bir zaman çizgisine
dizilir, açık gün bir kâğıt sayfası gibi durur, günlük yazısı kitap
harfiyle okunur. Soldaki **Günlük** sayfasının üç görünümü vardır (üstteki
düğmelerle):

- **Akış — geçmiş · bugün · gelecek:** Yukarıda önceki 7 gün (her günün
  kaydı, günlük yazısından ya da özetinden birkaç satır, o güne tarihli
  görevler — plan ile gerçekleşen yan yana), ortada seçili günün açık
  sayfası (kayıt, günlük yazısı, yapay zekâ özeti, not editörü, Planner
  görevleri, gecikmiş görevler; Planner bağlıysa o günün odak süresi,
  alışkanlıkları ve gelir-giderleri), aşağıda sonraki 7 gün (yapay zekâ planı,
  tarihli görevler, plan notları, tarihsiz görevler). Sayfa bugünde açılır;
  yukarı kaydırınca geçmiş, aşağı kaydırınca gelecek. ‹ › ile gün gün
  ilerlenir. Kısa günlerdeki "❦ günlüğünü yaz" / "✦ özetle" eksik metni
  yerinde yazdırır.
- **Hafta:** Üstte **hafta özeti** (bölüm başı gibi), altında pazartesi–pazar
  zaman çizgisi; hafta bitmediyse gelecek günlerin başında **plan**.
- **Ay:** Çizgili defter takvimi; her günün altındaki mürekkep çizgisinin
  uzunluğu o gün çalışılan süreyi, rengi en çok uğraşılan projeyi gösterir.
  Üzerinde günlük yazısının (yoksa özetin) ilk satırı ve işaretler
  (❦ günlük yazısı, ✦ özet, ✎ not/plan, ☐ bitmiş/toplam görev, kırmızı ☐
  gecikmiş). Üstte **ay özeti**, satır sonundaki ›/✦ ile o haftaya geçilir.

**İşaretler:** ❦ günlük yazısı · ✦ yapay zekâ özeti · ✎ not / plan ·
☐ Planner görevi (bitti / gecikti / açık) · ◆ yapay zekâ önerisi ("Planner'a ekle").

Herhangi bir güne tıklayınca sağdan **gün çekmecesi** açılır: o günün
sayfası, günlük yazısını ve özeti düzenleme / yeniden oluşturma (elle
düzelttiğiniz bir metin, onayınız olmadan yeniden yazılmaz), not editörü ve o güne görev
ekleme. Gelecek günler de açılır: plan notu yazılır, görev eklenir.

**Plan:** "◆ Bu 7 günü planla", son özetlerden, notlardan, hafızadan,
gecikmiş ve planlı görevlerden yola çıkarak önümüzdeki 7 gün için görev
önerir; her öneri tek tıkla Piyon Planner'a eklenir.

**Toplu özet:** "Eksik N günü özetle" görünen aralıktaki özetlenmemiş
günleri sırayla özetler. Ayarlardan "Biten günleri, haftaları ve ayları
arka planda kendiliğinden özetle" açılırsa bu iş saatte bir kendiliğinden
yapılır.

Notlar ve özetler o günün `.md` / PDF raporuna da eklenir.

## Günlük yazısı

Piyon Log her gün için **sizin ağzınızdan** kısa bir günlük yazısı
çıkarır (❦): gün nasıl geçti, ne düşündünüz, ne hissettiniz, aklınızda ne
kaldı. Günün kaydını ve sizin **kendi yazdıklarınızı** okur; yazdıklarınız
yalnızca **Ayarlar → Günlük yazısı ve mesajlar** bölümünde seçtiğiniz
yerlerden gelir: WhatsApp, Telegram, Discord gibi mesajlaşma uygulamaları,
herhangi bir uygulama ya da site, Günlük'e yazdığınız notlar. Liste son 30
günde nerede ne kadar yazdığınızı gösterir; seçim hemen kaydedilir.

- Kayıtta yalnızca sizin klavyeyle yazdıklarınız vardır; size gelen
  mesajlar hiç kaydedilmez.
- Hiçbir yer seçilmezse günlük yazısı yalnızca günün kaydından yazılır.
- Yazıyı gün çekmecesinden "❦ Bu günün günlüğünü yaz" ile alır, düzeltip
  saklarsınız. "Biten günlerin günlük yazısını kendiliğinden yaz" açılırsa
  her gün ertesi gün hazır olur.
- Hafıza günlük yazılarından da öğrenir; sohbet bir günü incelerken o
  günün yazısını da okur.

## Notlar

**Notlar** sayfası bütün notları tek yerde toplar: güne bağlı olmayan
serbest notlar (başlık, sabitleme, silme) ve Günlük'e yazdığınız gün
notları. Hepsi aranabilir. Soldaki küçük takvimde notu olan günler
noktayla işaretlidir; bir güne tıklayıp o güne doğrudan not yazarsınız
(Günlük'teki gün notuyla aynıdır). Editör gelişmiştir (görsel / markdown
sekmeleri, başlık, liste, yapılacaklar, tablo, bağlantı, alıntı, kod) ve
yazarken otomatik kaydeder (Ctrl+S ile hemen). Editör
[Toast UI Editor](https://ui.toast.com/tui-editor) (MIT) üzerine kuruludur,
`web/vendor/toastui/` içinde gelir (çevrim dışı; kullanım istatistiği kapalı).

## Sohbet

**Sohbet** sayfasında yapay zekâya kendi verinizle ilgili soru
sorarsınız: "Bu hafta zamanım nereye gitti?", "Yarın için plan öner",
"Nomad Box hakkında ne not almıştım?". Model sizi Hafıza'dan tanır ve
gerektiğinde kendisi bakar: gün ayrıntısı, aralık özeti, geçmişte arama,
notlarınız, Planner görevleri (açıklamalarıyla), odak, alışkanlık ve
finans kayıtları. Kendiniz hakkında bir şey söylediğinizde ya da bir
bilgiyi düzelttiğinizde onu hemen Hafıza'ya yazar.

Planner'da değişiklik (görev ekle / düzenle / tamamla / sil, alışkanlık
işaretle, gelir-gider kaydet) önce kart olarak gelir; **Uygula** derseniz
yapılır, birden fazlaysa "Hepsini uygula". Silme her zaman ayrıca onay ister.
Notlar, görev açıklamaları ve finans yalnızca "metinleri modele gönder"
ayarı açıkken modele gider.

## Hafıza

Piyon Log sizi tanımak için kısa bilgiler tutar: kim olduğunuz,
projeleriniz, çalışma biçiminiz ve tercihleriniz, hedefleriniz. Yapay zekâ
bunları özetlerden ve sohbetlerden **kendisi öğrenir**; **Hafıza**
sayfasında hepsini görür, ekler, düzeltir ya da silersiniz. Sizin yazdığınız
veya düzelttiğiniz bilgiyi yapay zekâ değiştirmez. Her özet, plan ve sohbet
bu bilgilerle başlar. Kendiliğinden öğrenme Hafıza sayfasından kapatılabilir.
Zamanla tekrar eden maddeler birikirse **Hafızayı toparla** yapay zekânın
öğrendiklerini tekrarsız, çelişkisiz bir listeye indirir (sizin yazdıklarınız
aynen kalır; çok fazla bilgi atılacaksa hiçbir şey değişmez).

## Piyon Planner

**Bağlanmak:** Ayarlar → Piyon Planner → **Planner'a bağlan**. Tarayıcıda
Piyon Planner açılır; giriş yapıp **İzin ver**'e basarsınız, tarayıcı bu
bilgisayara döner ve bağlantı kendiliğinden kurulur. Anahtar, kullanıcı
kimliği ya da adres yazmanız gerekmez. Bağlandıktan sonra hangi panonun
kullanılacağını seçersiniz (varsayılan: kişisel pano). Bağlantıyı Log'dan
("Bağlantıyı kes") ya da Planner'dan (Profil → Bağlı uygulamalar) istediğiniz
an kesebilirsiniz.

Arka planda: Log, Planner'dan yalnızca sizin panolarınıza erişen, size
özel bir anahtar alır (tek kullanımlık kod + PKCE; anahtar Log'un şifreli
veritabanında durur, panele geri gönderilmez). Bu anahtarla görevleri okur,
ekler, düzenler, tamamlar ve siler; odak (pomodoro), alışkanlık ve finans
kayıtlarını okur, alışkanlık işaretler, gelir-gider ekler. Hesabınıza, ekip
üyelerine ve Planner ayarlarına dokunamaz. 1.4'te kurulan bağlantılar yalnızca
görev okuyup ekleyebilir; Ayarlar'daki "Yeni izinlerle bağlan" ile
yükseltilir. Ham kayıt, klavye metni ve günlük yazısı Planner'a gönderilmez. Kendi Planner
sunucunuzu kullanıyorsanız adresleri "Gelişmiş" bölümünden değiştirirsiniz.

Bağlantı iki yönlüdür:

- Planner görevleri Günlük'te günlerine yerleşir; yapay zekâ özetleri o
  günün planıyla yapılanı karşılaştırır.
- Bir göreve tıklayınca görev penceresi açılır: başlık, sütun, tarih,
  öncelik ve açıklama (görsel editörle) buradan düzenlenir, görev
  tamamlanır ya da silinir; değişiklik Planner'a anında yazılır.
- Gün sayfasında o günün odak süresi, alışkanlıkları (tıklayıp işaretlenir)
  ve gelir-giderleri (eklenir / silinir) görünür.
- Plan ve sohbet önerileri, gün çekmecesindeki "görev ekle" kutusu
  Planner'a görev yazar (panonun ilk sütununa, `piyon-log` etiketiyle).

## Yedekleme

Ayarlar → **Yedekleme**. Bir yedek parolası belirlersiniz (en az 8
karakter); yedek bu parolayla şifrelenir (SQLCipher). Parolayı bilen her
bilgisayarda geri yüklenir; bilmeyen, Google dahil, açamaz. **Parolayı
unutursanız yedek açılamaz.** Parola bu bilgisayarda DPAPI ile korunarak
saklanır (otomatik yedek için) ve panele hiç gönderilmez.

- **Şimdi yedekle** ya da "her gün kendiliğinden yedekle" (varsayılan açık;
  parola belirlenmeden hiçbir şey yapmaz). Yedekler `data/backups/`
  klasöründedir; son 10 tanesi tutulur.
- **Google Drive:** "Google Drive'a bağlan" deyince tarayıcıda Google'ın
  izin sayfası açılır; izin verince yedekler Drive'ınızdaki "Piyon Log
  Yedekleri" klasörüne de gider (son 30 tanesi kalır, eskiler çöp kutusuna
  taşınır). Bilgisayarda Google Drive programının kurulu olması gerekmez.
  Piyon Log yalnızca `drive.file` izni ister: Drive'da sadece kendi açtığı
  dosyaları görür, başka hiçbir dosyanıza erişemez.
- **Geri yükleme:** listeden (bu bilgisayardaki ya da Drive'daki) bir yedek
  seçip parolasını yazarsınız. Yedek, Piyon Log yeniden başlayınca şimdiki
  veritabanının yerine geçer; şimdiki veritabanı silinmez,
  `data/restore/` klasörüne taşınır. Bu bilgisayarın yedekleme ve Google
  ayarları korunur.

Google bağlantısı için bir kerelik bir OAuth istemcisi gerekir (Google
bunu her uygulamadan ister; kendi hesabınızda, ücretsiz):

1. [console.cloud.google.com](https://console.cloud.google.com)'da yeni bir proje açın.
2. API'ler ve Hizmetler → Kitaplık: **Google Drive API**'yi etkinleştirin.
3. OAuth izin ekranı: kullanıcı türü **Harici**, uygulama adı "Piyon Log".
   Ardından **Uygulamayı yayınlayın** (Üretim). "Test" durumunda kalırsa
   Google izni 7 günde bir düşürür. `drive.file` hassas izin sayılmadığı
   için Google incelemesi gerekmez.
4. Kimlik bilgileri → Kimlik bilgisi oluştur → OAuth istemci kimliği →
   **Masaüstü uygulaması**.
5. İstemci kimliğini ve gizli anahtarı Ayarlar → Yedekleme → "Google
   istemcisi" bölümüne yapıştırıp kaydedin; sonra "Google Drive'a bağlan".

## Yapay zekâ

Özetler (gün / hafta / ay), günlük yazısı, plan, sohbet ve hafıza aynı sağlayıcıyı
kullanır; **Ayarlar** sayfasından seçilir. Hepsi OpenAI uyumlu tek bir
istemciyle konuşur:

| sağlayıcı | artı | eksi |
|---|---|---|
| **Ollama** (yerel) | ücretsiz, veri bilgisayardan çıkmaz | ~5 GB disk + RAM, Türkçe yorum kalitesi orta |
| **DeepSeek** (çevrim içi, `deepseek-flash`) | çok ucuz, Türkçe kalitesi iyi, kurulum yok | veri sağlayıcının sunucusuna gider, API anahtarı gerekir |
| **Özel** | OpenRouter, LM Studio vb. her OpenAI uyumlu servis | — |

Ollama için: [ollama.com](https://ollama.com)'dan kurun, `ollama pull
qwen2.5:7b` çalıştırın, Ayarlar'da "Ollama"yı seçip **Kaydet** ve
**Bağlantıyı test et** deyin. DeepSeek için: platform.deepseek.com'dan bir
API anahtarı alıp Ayarlar'a yapıştırın.

Modele giden veri: pencere başlıkları, sekme adresleri (sorgusuz),
uygulama/proje adları, süreler, hafıza ve (bağlıysa) Planner görevleri.
**Klavyeyle yazdığınız metinler ve notlarınız varsayılan olarak
gönderilmez**; ayarlardaki kutucukla açıkça izin verirseniz özetlerde ve
sohbette gönderilir. Günlük yazısı ise yalnızca sizin seçtiğiniz yerlerde
(ör. WhatsApp) yazdıklarınızı, sansürden geçmiş hâliyle ve yalnızca o yazı
için gönderir; mesajlarınızda geçen kişilerin adları da bu metnin
içindedir.
API anahtarları şifreli veritabanında saklanır ve panele bile geri
gösterilmez.

## Güvenlik ve gizlilik notları

- Tüm veri lokaldir. Ağ istekleri yalnızca sizin ayarladığınız üç yere
  gider: yapay zekâ sağlayıcısı (özet, günlük yazısı, plan, sohbet; Ollama seçiliyse
  yalnızca `localhost`), Piyon Planner ve Google Drive (yalnızca parolayla
  şifrelenmiş yedek dosyası). Hiçbiri ayarlanmadıkça hiçbir istek yapılmaz.
- Panel sunucusu yalnızca kendi adresinden (`127.0.0.1:8420`) gelen
  isteklere yanıt verir; başka bir web sitesi tarayıcınız üzerinden ona
  istek atamaz (Host/Origin kontrolü).
- `data/log.db` SQLCipher ile şifrelenir, anahtar bu Windows hesabına DPAPI
  ile bağlıdır (bkz. yukarıdaki "`data/log.db` hakkında").
- Dışlama listesi birincil korumadır; redaksiyon kusursuz değildir. Hassas
  metin girdiğiniz uygulamaları `config.py`'ye eklemek, redaksiyona
  güvenmekten daha güvenlidir.
- Piyon Log kendi penceresini (`PiyonLog.exe`) hiç kaydetmez —
  `config.SELF_APP_NAMES` ile hariç tutulur.

## Proje yapısı

```
piyon-log/
├── piyon_log.py             # BİRLEŞİK giriş noktası (toplayıcı + panel, .exe hedefi)
├── main.py                  # sadece toplayıcı (bağımsız kullanım için)
├── tray.py                  # sistem tepsisi simgesi ve menüsü
├── collector.py             # aktif pencere + klavye/fare izleme, oturum mantığı
├── active_window.py         # ön plandaki pencereyi okuma
├── browser_url.py           # tarayıcı sekme adresini okuma (UI Automation)
├── ai_client.py             # OpenAI uyumlu model istemcisi + yapay zekâ ayarları
├── ai_context.py            # modele giden bağlam (gün / hafta / ay / plan / günlük yazısı)
├── message_sources.py       # günlük yazısına yazdıkları katılan uygulama / siteler
├── ai.py                    # özetler (gün / hafta / ay), günlük yazısı ve 7 günlük plan
├── chat.py                  # sohbet: araç çağırma, hafızaya yazma, uygulanabilir öneriler
├── memory.py                # hafıza: seni tanıyan kısa bilgiler (öğrenme, toparlama)
├── planner.py               # Piyon Planner bağlantısı ve görevler (oku / ekle / düzenle / sil)
├── planner_life.py          # Planner'daki odak, alışkanlık ve finans
├── backup.py                # parolalı yedek, otomatik yedek, geri yükleme
├── gdrive.py                # yedekleri Google Drive'a gönderme (OAuth, drive.file)
├── notes.py                 # notlar: serbest + günlük notları tek listede
├── auto_summary.py          # isteğe bağlı otomatik özet ve günlük yazısı
├── journal.py               # günlük: aralık verisi (kayıt + özet + günlük yazısı + not + görev)
├── api.py                   # panelin HTTP uç noktaları (rota tabloları)
├── redact.py                # metin sansürleme / temizleme katmanı
├── crypto_key.py            # DPAPI ile korunan veritabanı anahtarı ve küçük sırlar
├── db.py                    # SQLite şema, yazma/okuma, proje kuralları
├── digest.py                # akşam raporu üretici (şablon tabanlı)
├── ui_server.py             # panel sunucusu (güvenlik, statik dosya, yönlendirme)
├── web/                     # panel (düz JS; sayfa başına bir dosya, vendor/toastui editör)
├── config.py                # tüm ayarlar (frozen/.exe yol çözümü dahil)
├── install_startup.py       # bilgisayar açılışında otomatik başlatma kurulumu
├── install_desktop_icons.py # masaüstü kısayolları (program gibi kullanım)
├── AGENTS.md                # geliştiriciler / yapay zekâ asistanları için proje rehberi
├── piyon-log.png / .ico     # uygulama simgesi
├── PiyonLog.spec            # PyInstaller build tarifi
├── LICENSE                  # MIT
├── .gitignore                # data/ ve reports/ asla commit edilmez
├── requirements.txt
├── data/
│   └── log.db               # SQLite veritabanı (çalışınca oluşur, git'e girmez)
└── reports/
    └── GÜN.md                # günlük raporlar (git'e girmez)
```
