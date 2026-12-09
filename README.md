# Piyon Log

Tek bir Windows makinesinde **tamamen lokal (offline)** çalışan kişisel aktivite
günlüğü aracı. Gün içinde bilgisayarda ne yaptığınızı sessizce kaydeder, akşam
okunabilir bir markdown rapor sunar. Bir "ikinci beyin" / quantified-self
aracıdır — ActivityWatch, ManicTime, RescueTime mantığında ama tamamen
kişisel ve kapalı devre.

**Temel ilke:** Tüm kayıt ve işleme bu makinede kalır. İki istisna da
yalnızca sizin açıkça ayarlamanızla devreye girer: **yapay zekâ** (özet,
plan, sohbet — yerel Ollama seçerseniz yine hiçbir şey dışarı çıkmaz) ve
**Piyon Planner** bağlantısı (görevleriniz). Bkz. "Yapay zekâ" ve
"Piyon Planner".

Kaydı tutmanın amacı geleceği kurmaktır: Piyon Log geçmişi özetler, sizi
tanır (hafıza), bugünü gösterir ve önümüzdeki günleri planlamanıza yardım
eder.

## Kurulum

```powershell
python -m pip install -r requirements.txt
```

Python 3.11+ gereklidir.

## Kullanım

### 1. Uygulamayı başlatma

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

### 3. Canlı panel (web arayüzü)

Sunucu logu tarzında ama temiz, minimal ve **kart tabanlı** bir panel;
`python piyon_log.py` ile birlikte otomatik açılır (bağımsız çalıştırmak
isterseniz `python ui_server.py`).

Panel üstte günün özet kartlarını (toplam süre, oturum sayısı, en çok
zaman ayrılan proje/uygulama) gösterir. Altta ise her oturum ayrı bir
kart olarak akar: saat, uygulama rozeti, proje etiketi, süre — ve varsa
**o oturumda yazdığınız metin de kartın içinde görünür** (parola
yöneticileri ve dışlanan pencereler hariç, bkz. "Nasıl çalışır?"). Kartlar
her ~2.5 saniyede bir güncellenir. Ek bir bağımlılık gerektirmez (yalnızca
Python standart kütüphanesi), veri dışarı çıkmaz.

"AKIŞ" başlığının yanındaki **‹ ›** okları ile geçmiş günlere gidip
gelebilirsiniz; geleceğe gidilemez. "Bugün"ü izlerken gece yarısı geçilirse
panel kendini otomatik olarak yeni güne günceller (panel açık unutulsa
bile).

Proje dağılımı bir **çubuk grafik** ile de gösterilir, üstte bir de
**odak skoru** kartı vardır (`config.FOCUS_MIN_SESSION_S`'den — varsayılan
3 dakika — uzun süren kesintisiz oturumların toplam süreye oranı). "AKIŞ"
satırındaki **".md indir"** butonu o günün raporunu markdown dosyası
olarak indirir; **"PDF"** butonu ise yazdırmaya hazır, temiz bir belge
açar — tarayıcının "Yazıcı" menüsünden "PDF olarak kaydet" seçeneğiyle PDF
alabilirsiniz (ek bir kütüphane kurulmaz, Windows'un kendi PDF yazıcısı
kullanılır).

Üst çubuktaki arama kutusuyla **tüm geçmiş günlerde** başlık/metin
içinde tam metin arama yapabilirsiniz. Her kartın proje etiketine
tıklayarak (veya etiket yoksa "+ proje" yazısına) o oturumun projesini
elle değiştirebilirsiniz — otomatik eşleşme yanlış olduğunda düzeltmek
içindir.

**"AKIŞ" / "PROJELER" / "UYGULAMALAR" sekmeleri:** Projeler ve Uygulamalar
sekmeleri, her projeye/uygulamaya şimdiye kadar ayrılan toplam süreyi,
oturum sayısını ve ilk/son görülme tarihini gösterir. Birine tıklayınca
**tüm zamanlardaki** kayıtları listeler.

**Proje yönetimi:** "Projeler" sekmesinde, üstte bir "anahtar kelime →
proje adı" ekleme formu ve mevcut kuralların listesi (her birinin yanında
silme (✕) düğmesi) bulunur. Artık projeler kod düzenlemeden, doğrudan
panelden eklenip çıkarılabilir; kurallar veritabanında tutulur
(`project_keywords` tablosu).

Sayfanın üstünde, son 30 günün toplam sürelerini gösteren küçük bir
**ısı haritası** (koyu → daha yoğun gün) da vardır.

**Nasıl açılır?** İki yol var:

- **Tarayıcıda adres olarak:** sunucu `http://127.0.0.1:8420` adresinde
  çalışır, herhangi bir tarayıcıda bu adresi ziyaret edebilirsiniz.
- **Program gibi (önerilen):** aşağıdaki "Masaüstü kısayolları" adımını
  kurarsanız, panel Edge'in "uygulama modunda" (adres çubuğu, sekmeler
  yok — sıradan bir program penceresi gibi) açılır; IP/adres yazmanıza
  gerek kalmaz. Panel zaten açıksa, tekrar başlatmak ikinci bir sunucu
  açmaz, sadece pencereyi öne getirir.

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

## GitHub'da açık kaynak olarak yayınlama

Depo zaten hazır: `git init` yapıldı, ilk commit atıldı, `.gitignore`
kişisel verinizi (`data/`, `reports/`) asla commit'e dahil etmeyecek
şekilde ayarlandı, `LICENSE` (MIT) eklendi. Kalan adımlar:

1. [github.com/new](https://github.com/new) adresinden **boş** bir
   repo oluşturun (README/license eklemeden — zaten var).
2. Terminalde:
   ```powershell
   git remote add origin https://github.com/KULLANICI_ADINIZ/piyon-log.git
   git branch -M main
   git push -u origin main
   ```
3. Derlenmiş `.exe`'yi commit etmeyin (deponun şişmesine yol açar);
   bunun yerine GitHub'ın "Releases" özelliğinden ayrı bir sürüm olarak
   yükleyin, ya da Gumroad/Lemon Squeezy üzerinden "istediğini öde" ($0
   dahil) şeklinde dağıtın.

`git commit` her yaptığınızda `data/` ve `reports/` otomatik hariç
tutulur — yine de göndermeden önce `git status` ile neyin ekleneceğini
kontrol etmek iyi bir alışkanlıktır.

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
  görevleri, gecikmiş görevler), aşağıda sonraki 7 gün (yapay zekâ planı,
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
notları. Hepsi aranabilir. Editör gelişmiştir (görsel / markdown
sekmeleri, başlık, liste, yapılacaklar, tablo, bağlantı, alıntı, kod) ve
yazarken otomatik kaydeder (Ctrl+S ile hemen). Editör
[Toast UI Editor](https://ui.toast.com/tui-editor) (MIT) üzerine kuruludur,
`web/vendor/toastui/` içinde gelir (çevrim dışı; kullanım istatistiği kapalı).

## Sohbet

**Sohbet** sayfasında yapay zekâya kendi verinizle ilgili soru
sorarsınız: "Bu hafta zamanım nereye gitti?", "Yarın için plan öner",
"Gecikmiş görevlerim neler?". Model gerektiğinde kayıtlara kendisi bakar
(gün ayrıntısı, aralık özeti, geçmişte arama, Planner görevleri) ve görev
önerebilir; öneriler kart olarak gelir, "Planner'a ekle" ile eklenir.

## Hafıza

Piyon Log sizi tanımak için kısa bilgiler tutar: kim olduğunuz,
projeleriniz, çalışma biçiminiz ve tercihleriniz, hedefleriniz. Yapay zekâ
bunları özetlerden ve sohbetlerden **kendisi öğrenir**; **Hafıza**
sayfasında hepsini görür, ekler, düzeltir ya da silersiniz. Sizin yazdığınız
veya düzelttiğiniz bilgiyi yapay zekâ değiştirmez. Her özet, plan ve sohbet
bu bilgilerle başlar. Kendiliğinden öğrenme Hafıza sayfasından kapatılabilir.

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
veritabanında durur, panele geri gönderilmez). Log görevleri okur ve yeni
görev ekler; silemez, Planner'daki başka verilerinize erişemez. Ham kayıt,
klavye metni ve günlük yazısı Planner'a gönderilmez. Kendi Planner
sunucunuzu kullanıyorsanız adresleri "Gelişmiş" bölümünden değiştirirsiniz.

Bağlantı iki yönlüdür:

- Planner görevleri Günlük'te günlerine yerleşir; yapay zekâ özetleri o
  günün planıyla yapılanı karşılaştırır.
- Plan ve sohbet önerileri, gün çekmecesindeki "görev ekle" kutusu
  Planner'a görev yazar (panonun ilk sütununa, `piyon-log` etiketiyle).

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

- Tüm veri lokaldir. Ağ istekleri yalnızca sizin ayarladığınız iki yere
  gider: yapay zekâ sağlayıcısı (özet, günlük yazısı, plan, sohbet; Ollama seçiliyse
  yalnızca `localhost`) ve Piyon Planner. İkisi de ayarlanmadıkça hiçbir
  istek yapılmaz.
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
├── chat.py                  # sohbet: araç çağırma, görev önerileri
├── memory.py                # hafıza: seni tanıyan kısa bilgiler
├── planner.py               # Piyon Planner bağlantısı (görev okuma / ekleme)
├── notes.py                 # notlar: serbest + günlük notları tek listede
├── auto_summary.py          # isteğe bağlı otomatik özet ve günlük yazısı
├── journal.py               # günlük: aralık verisi (kayıt + özet + günlük yazısı + not + görev)
├── api.py                   # panelin HTTP uç noktaları (rota tabloları)
├── redact.py                # metin sansürleme / temizleme katmanı
├── crypto_key.py            # DPAPI ile korunan veritabanı şifreleme anahtarı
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
