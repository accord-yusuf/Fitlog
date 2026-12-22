# Fitlog 3D hareket planı

Amaç: Hareket ayrıntısında, hareketi döngü halinde yapan, döndürülebilen bir 3D figür göstermek. Çalışan kaslar Fitlog'daki kas oranlarına göre parlar: ana kas güçlü, yardımcı kas soluk.

Bu dosya kararları ve sırayı tutar. Yeni bir oturum bu dosyayı okuyup kaldığı aşamadan devam eder.

## Kararlar (2026-12-18)

- **Video kopyalanmaz.** Instagram ya da başka hesapların videoları ve görselleri Fitlog'a konmaz. Video bağlantısı özelliği de istenmedi.
- **Görünüm:** Sade, tek renk bir insan figürü (gri ya da ten rengi, aşağıdaki revizyonlara bakın). Çalışan kas, uygulamanın vurgu rengiyle parlar.
- **İnsan modeli:** MakeHuman. Varlıkları CC0, yani serbestçe kullanılabilir. Model, Blender içinde MPFB eklentisiyle üretilir ve kemik iskeleti hazır gelir.
- **Kas bölgeleri:** Modelde kaslar ayrı parça değil. Fitlog'daki 24 kas grubu (`MG`) modelin yüzeyine bölge olarak boyanır. Her bölge ayrı malzeme olur, böylece uygulama her kası ayrı parlatabilir.
- **Animasyon:** Hazır animasyon kullanılmaz, çünkü salon hareketleri yok. Her hareket kısa bir tarif dosyasıyla tanımlanır: eklem, açı, süre. Genel bir komut dosyası tarifleri animasyona çevirir.
- **Otomasyon:** Üretimi GitHub Actions yapar. Depo herkese açık olduğu için ücretsiz. Tarif değişince model yeniden üretilir ve siteye konur. Kullanıcının bilgisayarı gerekmez.
- **Uygulamadaki görüntüleyici:** three.js (MIT lisanslı), `vendor/` altında, internetten yüklenmez. Yalnızca hareket ayrıntısı açılınca yüklenir. Service worker ile önbelleğe alınır, internetsiz çalışır.
- **Kapsam:** Önce tek hareket uçtan uca (Dumbbell Lateral Raise). Kalite yeterliyse kullanıcının programındaki 13 hareket. 900 hareketin hepsi hedef değil.
- **Kredi tasarrufu:** Kısa, aşama başına bir oturum. Rutin tarif işlerinde daha hafif model (Sonnet). Kontrol, resim gidip gelmesiyle değil, sitedeki kontrol sayfasından yapılır.

## Revizyon (2026-12-18)

- **Tek renk figür.** Bütün vücut aynı gri. Kaslar yalnızca vücut şekliyle belli olur (MakeHuman kas değeri yüksek tutuldu). Hareket sırasında yalnızca çalışan bölge renk değiştirir. Çok renkli görünüm yalnızca geliştirirken sınır kontrolü içindir (`build.py --genel`), sitede yer almaz.

## Revizyon 2 (2026-12-18)

- **Vücut geliştirici beden.** Kullanıcı referans görsel verdi (183 cm, 90 kg, yaklaşık %7 yağ) ve iri, vücut geliştirici görünümünü istedi: tam kas, güçlü V gövde, geniş omuz, dolgun göğüs ve kanat, ince bel, kalın boyun. Ayarlar `3d/build.py` içinde `BEDEN` ve `EK_HEDEF`.
- **Yüzsüz manken başı.** Göz, kulak, burun ve ağız yok. Baş, orijinal başın yumuşatılmış biçimidir (kafatası ve çene hattı kalır) ve boyuna ek yeri olmadan bağlanır (`manken_basi`).
- **İki ten seçeneği:** gri (`#aaaaaa`) ve ten rengi (`#c99a78`). Model tek; renk uygulamada malzeme rengiyle değişir. Hangisinin varsayılan olacağı ve seçimin nerede yapılacağı Aşama 4'te belirlenir.
- **Kas sınırları onaylandı** (kullanıcı: "bölgeler tamamen doğru"). Revizyon 3'te sınırlar anatomik dokudaki kaslardan gelir; kontrol sayfasında yeniden gösterildi.
- Referans görseldeki şort eklenmedi.

## Revizyon 3 (2026-12-18): anatomik doku

- **Écorché tarzı doku.** Kullanıcı, kasları lifleri ve kirişleriyle çizilmiş bir anatomi resmini örnek verdi ("bu kalitede"). Örneğin kendisi kullanılmadı (başkasının çizimi); aynı tarzda kendi dokumuz üretildi.
- Kaslar tek tek tanımlanır (`3d/kaslar.py`): her kas yüzeyde dört kenarlı bir yamadır (köken, yapışma, iki yan). Kontrol noktaları gövde, kol ve bacak eksenlerine göre verilir.
- Çizim motoru `3d/anatomi.py`: her kasın çevresi düzleme açılır (LSCM), Coons yamasıyla lif yönü (kökten yapışmaya) bulunur. Lifler, V biçimli kiriş geçişleri, iğ biçimli kas karınları, ince kenar çizgileri ve kubbe biçimli kabarma (normal haritası) üretilir. Kaslar arası boşluklar derin kas katmanıyla dolar.
- Altyapı `3d/doku.py`: UV düzeni (yeni başa küresel UV, gövdeye daha çok alan), doku pikseli geometrisi, normal haritası.
- Kullanıcının "zırh gibi" geri bildirimiyle (keskin köşeli levhalar) görünüm yumuşatıldı: yuvarlak kas uçları, ince kenar çizgileri, kas genişliğine göre sık ve ince lifler.
- **Parlatma artık dokudan:** `models/fitlog-kas-grup.png` her doku pikseli için Fitlog kas grubunu tutar (değer = grup numarası x 10, MG sırası, 0 = yok). Uygulama bu haritaya göre yalnızca çalışan kası boyar; parlayan alan çizilen kasın sınırını birebir izler. Eski yüz tabanlı bölgeler (`kas-bolgeleri.json`, 25 malzeme) kaldırıldı.
- GLB tek malzemeli: renk ve normal haritası (2048 piksel, JPEG). Ten seçeneği malzeme rengiyle (dokuyla çarpılır).

## Aşama 1 bulguları (2026-12-18)

- Blender ayrıca kurulmaz: PyPI'daki `bpy` paketi (5.3.1, Python 3.13) ekransız çalışıyor. Hem oturum ortamında hem Actions'ta `pip install bpy pillow` yeter.
- MPFB, Blender eklentisi olarak kullanıcı eklenti klasörüne kopyalanıp `addon_utils.enable("bl_ext.user_default.mpfb")` ile açılıyor. Sürüm `.github/workflows/3d.yml` içinde sabit (`MPFB_COMMIT`).
- İskelet: MPFB'nin `game_engine` iskeleti, 53 kemik. Kemik adları: `pelvis`, `spine_01..03`, `neck_01`, `head`, `clavicle_l/r`, `upperarm_l/r`, `lowerarm_l/r`, `hand_l/r`, parmaklar, `thigh_l/r`, `calf_l/r`, `foot_l/r`, `ball_l/r`. Aşama 2'deki tarifler bu adlara bağlanır.
- Figür önü −Y, sol taraf +X, boy 1,73 m, kollar A duruşunda.
- Çıktı (Aşama 1 sonu): `models/fitlog-body.glb` 1,6 MB (10.697 köşe, tek malzeme, 2048 piksellik renk ve normal haritası) ve `models/fitlog-kas-grup.png`. Tam üretim 4 çekirdekte yaklaşık 60 saniye. Gerekenler: `pip install bpy pillow scipy`.

## Aşama 2 bulguları (2026-12-19)

- Animasyon kurucu `3d/hareket.py`. Dinlenme duruşu (A duruşu, dirsekler öne 46° bükük) önce nötr duruşa çevrilir; nötr çerçeve kemiklerin kendi eksenlerinden değil, eklem konumlarından hesaplanır (dirsek ekseni, başparmak yönü). Anatomik açılar bu çerçevede dünya eksenleriyle tanımlı dönmelerdir ve zincir boyunca çarpılır, sonra kemik poz dönmesine çevrilir. Kemik eksenlerinin (roll) kafa karışıklığı tariflere sızmaz.
- Omuz: kaldırma düzleminde en kısa yoldan salınım. Yana açışın tepesinde avuç kendiliğinden aşağı bakar. Kol açısı gövdeye göredir; kürek kemiği (köprücük) ayrı eklemdir.
- Ön kol dönmesinin yarısı ön kola, yarısı ele verilir (bilekte ve dirsekte deri burulması azalır).
- Kol yere paralelken omuz tepesinde çöküntü oluşuyor (iskelet ağırlıkları). Köprücüğü 12° kaldırmak (`kurek_kaldir`) bunu büyük ölçüde gideriyor; gerçek omuz ritmine de uygun. Daha yüksek kollu hareketlerde (shoulder press) bu tekrar kontrol edilmeli.
- Animasyon kare kare hesaplanıp anahtarlanır (30 kare/sn), açı uzayında ara değerlenir. GLB'ye "ACTIONS" kipinde yazılır, her tarif bir animasyon. GLB yeniden açılarak doğrulandı.
- Dambıl: altıgen başlı (yaklaşık 10 kg ölçüsü), el kemiğine bağlı ayrı düğüm. Parmaklar `kavrama` ile sapı sarar.
- Kontrol: `3d-kontrol/hareket/<id>.jpg` (6 poz) ve `<id>.webp` (döngü, saniyede 15 kare). Kas parlaması `index.html`'deki oranlardan.
- GLB 1,64 MB (bir hareket ve iki dambılla). Tam üretim 4 çekirdekte yaklaşık 2 dakika.

## Aşama 4 bulguları (2026-12-19)

- **Kullanıcı kararı (2026-12-19): 3D şimdilik uygulamaya eklenmez, yalnızca videolar üretilir.** Uygulamaya ekleme zamanını kullanıcı söyleyecek. Görüntüleyici yazıldı ve denendi, sonra `index.html` ve `sw.js` değişiklikleri geri alındı. Görüntüleyici dosyaları (`3d/uygulama/`, `vendor/three/`) depoda duruyor, uygulama onları yüklemiyor. Uygulamaya bağlamak için gereken kod 4faf500 numaralı işlemde (`index.html`: `X3D`, `x3dHTML`, `mount3d`, `x3d-play`, `x3d-skin`).
- Diğer hareketlere (Aşama 5) kullanıcı söylemeden geçilmez. Şimdilik yalnızca Dumbbell Lateral Raise.
- Videolar: `3d-kontrol/hareket/<id>-<açı>.mp4`, dört sabit açı: `capraz` (45°), `on` (karşıdan), `yan`, `arka`. Kullanıcı isteği (2026-12-19): 60 kare/sn, kamera dönmez, her açı ayrı video. Üç tekrar, 720 x 720, H.264, perspektif kamera (50 mm). Çalışan kas parlar. Tek tekrar çizilir, ffmpeg üç kez döngüye sokar. `build.py` her üretimde yazar (`--video-yok` ile kapanır; ffmpeg gerekir). İlk denemedeki dönen kameralı tek video kaldırıldı.
- Kullanıcı Aşama 2'yi onayladıktan sonra sonucu görmek istedi. Bu yüzden Aşama 4'ün görüntüleyici kısmı Aşama 3'ten önce yapıldı.
- Görüntüleyici kaynağı `3d/uygulama/fitlog3d.js`. three.js r187 ile birlikte esbuild'le tek dosyaya paketlenir: `vendor/three/fitlog3d.min.js` (647 KB, sıkıştırılmış 167 KB; paketleme komutu dosyanın başında). Lisans `vendor/three/three.LICENSE.txt`.
- Uygulama açılışta yalnızca `models/hareketler.json` dosyasını okur. Görüntüleyici ve model, tarifi olan bir hareketin ayrıntısı açılınca yüklenir ve bellekte kalır. Ayrıntıyı yeniden açmak anlıktır.
- Hareket adı katalogdaki (CAT) takma adlarla da eşleşir ("Lateral Raise" gibi).
- Kas parlaması kullanıcının kendi oranlarını da izler (`musclesFor`). Yöntem: kas grubu haritası en yakın pikselle okunur, 32 x 1 piksellik bir ağırlık dokusundan grubun gücü alınır, renk Fitlog kırmızısına karıştırılır ve hafif ışıma eklenir.
- Ten seçimi kutunun altında (Gri / Ten), cihazda saklanır (`localStorage: fitlog3dTen`). Varsayılan gri.
- Service worker 3D dosyalarını ilk kullanımda önbelleğe alır (stale-while-revalidate). Bir kez açıldıktan sonra internetsiz çalışır.
- iPhone'da akıcılık henüz ölçülmedi. Masaüstü Chromium'da yazılım WebGL'iyle bile sorunsuz.

## Revizyon 4 (2026-12-22): stüdyo görünümü ve insan gibi hareket

- Kullanıcı bir Instagram ekran kaydını **yalnızca görünüm ve hareket referansı** olarak verdi: pürüzsüz mat manken, siyah şort, koyu stüdyo, yuvarlak plakalı dambıl, turuncu-kırmızı ışıyan kas. Videonun kendisi, markası ya da kareleri kullanılmadı.
- **Hareket artık eklem eklem eğrilerle yazılır** (`egriler`). Eski biçimde bütün eklemler aynı anda başlayıp duruyordu, bu yüzden katıydı. Şimdi dirsek önde gider, bilek geriden izler, kürek kemiği geç katılır, leğen ve dizler ağırlığı karşılar, göğüs nefes alır, sağ kol 35 ms geriden gelir. İniş çıkıştan yavaştır. Ayaklar ters kinematikle yerde sabittir.
- **Videolar three.js'ten çekilir** (kullanıcı kararı: Blender Cycles ile dört video saatler sürüyordu). Blender yalnızca figürü ve hareketi üretir.
  1. `python 3d/web_aktar.py --mpfb <yol> --hareket <id>`: `models/studyo-<id>.glb` ve `models/studyo-<id>.json` (yaklaşık 45 sn)
  2. `node 3d/web/paketle.mjs <id> <sayfa.html>`: tek dosyalık canlı sayfa (döndürme, dört açı, hız)
  3. `node 3d/web/video.mjs <id> <sayfa.html> 3d-kontrol/hareket [--aci yan,triceps]`: açı başına bir MP4, 1080 piksel, 60 kare/sn, üç tekrar
  Gerekenler: `npm i --no-save three@0.187.0 esbuild playwright`, ffmpeg.
- three.js yalnızca doğrusal deri bağlamayı bilir. Blender'daki omuz düzeltmeleri, beş kol açısında ölçülüp düzeltici biçim olarak GLB'ye yazılır.
- Işıma maskesi köşe verisidir (`_MASKE`: iç, ham ana kas, hale, oluk); kenar çizgisi gölgelendiricide hesaplanır.
- Form, 8 YouTube anlatımının kapak kareleriyle karşılaştırıldı (kopyalanmadı): tepede kol yere paralel, el omuzdan biraz alçak ve gövdenin önünde (kürek düzlemi), dirsek hafif bükük. YouTube video sayfaları bulut oturumunda robot doğrulamasına takılıyor; yalnızca `i.ytimg.com` kapak kareleri açılıyor. Asıl yol: kullanıcının ekran kaydı.
- İkinci deneme (2026-12-22, kullanıcı istedi): EZ Bar Skull Crusher, düz sehpada. Dört değil iki sabit açı: `yan` ve `triceps` (kullanıcının ekran görüntüsündeki yer: ayak tarafı, sol çapraz, yukarıdan). Form: üst kol dikeyden başa doğru 7-15°, yalnızca dirsek çalışır, bar başın arkasına iner; tekrar 4 sn (iniş 2, kalkış 1,3). Tarif alanları: `bar` (iki el bara ters kinematikle kilitlenir), `sahne` (hedef, uzaklık, açılar, `kabarma`), `surucu`, `kaslar` (egzersiz uygulama listesinde yoksa). Kas gerilirken incelip söner, kasılırken kabarıp parlar.
- `build.py` içindeki Cycles videosu (`studyo.py`) duruyor ama yavaş; Actions `--video-yok` ile çalışır.
- Aşama 1'in lifli dokusu `fitlog-body.glb` ve kas kartlarında aynen duruyor. Uygulamaya bağlama kararı değişmedi: kullanıcı söyleyene kadar yok.

## Dosya düzeni

```
3d/
  build.py              Blender'da ekransız çalışan genel komut dosyası
  hareket.py            tarifleri iskelet animasyonuna çevirir, ekipman
  kaslar.py, anatomi.py, doku.py   anatomik doku
  tarifler/
    dumbbell-lateral-raise.json
    ...
.github/workflows/3d.yml  tarif ya da build.py değişince modeli üretir
models/
  fitlog-body.glb       model + doku + tüm hareket animasyonları + ekipman
  fitlog-kas-grup.png   kas grubu haritası (parlatma için)
  hareketler.json       animasyon listesi: ad, süre, ekipman, kamera
3d-kontrol/
  index.html            kullanıcının telefondan bakacağı kontrol sayfası
  hareket/<id>.jpg      başlangıç / orta / tepe pozları tek resimde
  hareket/<id>.webp     döngü halinde hareket
vendor/three/           fitlog3d.min.js (görüntüleyici + three.js, paketli) ve lisans
3d/uygulama/fitlog3d.js görüntüleyicinin kaynağı
```

## Tarif biçimi (Aşama 2'de kesinleşti)

Dosya: `3d/tarifler/<id>.json`. `id` dosya adıdır ve animasyonun GLB'deki adı olur. `ad`, `index.html`'deki hareket kataloğundaki (CAT) adla aynı olmalı: kontrol görselindeki kas parlaması oradaki oranlardan gelir.

```json
{
  "ad": "Dumbbell Lateral Raise",
  "ekipman": ["dumbbell_sol", "dumbbell_sag"],
  "kamera": "on_capraz",
  "baslangic": { "kavrama": 1, "govde_one": 6, "omuz_kaldir": 14, "omuz_duzlem": 30, "dirsek": 18 },
  "pozlar": [
    { "sure": 1.3, "omuz_kaldir": 88, "omuz_duzlem": 25, "dirsek": 22, "kurek_kaldir": 12 },
    { "sure": 0.4 },
    { "sure": 1.8, "omuz_kaldir": 14, "omuz_duzlem": 30, "dirsek": 18, "kurek_kaldir": 0 },
    { "sure": 0.4 }
  ]
}
```

- Açılar derece. Sıfır = nötr duruş: dik, kollar iki yanda sarkık, dirsek düz, avuç bacağa bakar.
- Bir poz yalnızca değişen eklemleri yazar; yazılmayanlar önceki pozdan kalır. Boş poz (`{ "sure": 0.4 }`) bekleme demektir.
- Pozlar arası geçiş yumuşaktır (her pozda hız sıfır). Son poz başlangıçla aynı olmalı, yoksa üretim durur (döngü kapanmaz).
- Kol ve bacak eklemleri iki tarafa birden uygulanır; tek taraf için `_sol` / `_sag` eki (`dirsek_sol`).
- Eklemler: `govde_one`, `govde_yana`, `govde_dondur`, `bas_one`, `kurek_kaldir`, `kurek_one`, `omuz_kaldir` (0 aşağı, 90 yere paralel), `omuz_duzlem` (0 tam yandan, 90 tam önden), `omuz_dondur` (içe +), `dirsek`, `onkol_dondur` (avuç aşağı/arkaya +), `bilek`, `kavrama` (0 açık el, 1 yumruk), `kalca`, `kalca_yana`, `diz`, `ayak_bilegi`. Yönlerin tam tanımı `3d/hareket.py` başında.
- Kamera: `on_capraz`, `arka_capraz`, `on`, `yan`. Kontrol görselinin ve uygulamadaki ilk görünümün yönü.
- Ekipman: `<tür>_<taraf>`. Şimdilik `dumbbell`. GLB'de `ekipman_dumbbell_sol` adıyla el kemiğine bağlı düğüm olarak durur; uygulama hareketin listesindeki ekipmanı gösterir, gerisini gizler (`models/hareketler.json`).
- Eğrili biçim (Revizyon 4, yeni hareketlerde bu kullanılmalı): `pozlar` yerine `sure`, `tepe` (saniye) ve `egriler`: `{ "omuz_kaldir": [[0.0, 15], [1.5, 88], ...] }`. Ek alanlar: `ayak_sabit`, `yumusaklik`, `sag_gecikme`, `sag_olcek`. Yeni eklemler: `kok_x/y/z` (cm), `legen_*`, `bas_yana`, `bas_dondur`, `durus_genislik`, `ayak_ac`, `nefes`, `kasilma`.
- Henüz yok: oturma, yatma, gövdeyi öne yatırma gibi kök (leğen) hareketleri ve kablo, bar, sehpa, makine. Aşama 5'teki makineli ve oturarak yapılan hareketler için eklenecek.

## Aşamalar

### Aşama 1: Model ve kas bölgeleri (bir oturum)
1. Blender'ı ve MPFB'yi ekransız çalıştırmayı oturum ortamında ve GitHub Actions'ta dene. Bu planın en büyük belirsizliği bu. Çalışmazsa yedek yol: MakeHuman'ın CC0 temel modelini doğrudan kullanıp iskeleti Blender'da eklemek.
2. Ortalama yapılı, gri bir erkek figürü üret.
3. 24 kas grubunu bölge olarak boya ve her bölgeyi ayrı malzeme yap.
4. Ön, arka ve yan kontrol görsellerini üret.
5. Kullanıcı kas sınırlarını kontrol eder.

### Aşama 2: Tarif sistemi ve ilk hareket (bir oturum)
1. Tarif biçimini kesinleştir ve `build.py` içine animasyon kurucuyu yaz.
2. Dambıl modelini ekle.
3. Dumbbell Lateral Raise tarifini yaz ve kontrol görselini üret.
4. Kullanıcı hareket formunu kontrol eder.

### Aşama 3: GitHub otomasyonu (Aşama 2 ile aynı oturum olabilir)
1. `.github/workflows/3d.yml`: Blender'ı kurar, `build.py`'yi çalıştırır, `models/` ve `3d-kontrol/` klasörlerini depoya geri yazar. Bu yazma Pages'i günceller.
2. `3d-kontrol/index.html`: bütün hareketlerin kontrol görselleri tek sayfada.

### Aşama 4: Fitlog'da görüntüleyici (bir oturum)
1. three.js'i `vendor/three/` altına koy.
2. Hareket ayrıntısında 3D kutu: döndürme, oynat/durdur, kas parlaması (`musclesFor` oranlarından).
3. Tarifi olmayan harekette 3D kutusu görünmez.
4. Service worker'ı güncelle. iPhone'da akıcılığı ve dosya boyutunu kontrol et (hedef: 5 MB altı).

### Aşama 5: Programdaki hareketler (bir oturum, daha hafif modelle)
Pazartesi (Sırt / Göğüs): Lat Pulldown Wide Grip, Dumbbell Incline Chest Press, Chest Supported Machine Row, Pecdeck Fly, Cable Shrug, Dumbbell Hammer Curl, Triceps Pushdown.
Salı (Omuz / Kol): Cable Lateral Raise, Dumbbell Lateral Raise, Reverse Fly Machine, Dumbbell Incline Curl, Single Arm Dumbbell Preacher Curl, Dumbbell Skull Crusher.

Tarifler tek seferde yazılır. Kullanıcı kontrol sayfasına toplu bakar, düzeltmeleri tek mesajda iletir.

## Bilinen riskler

- MPFB'nin ekransız çalışması doğrulanmadı (Aşama 1'in ilk işi).
- Elle tanımlanan animasyonlar profesyonel hareket yakalama kadar doğal olmaz. Hedef, formun doğru ve anlaşılır olması.
- Makineli hareketlerde (kablo, pec deck, makine row) makine basitleştirilmiş şekillerle gösterilir.
- iPhone'da 3D performansı Aşama 4'te ölçülecek.

## Kullanıcının yapacakları

Ayrıntılı liste bu dosyanın sonunda değil, sohbette verildi. Özet:
- Her aşamanın sonunda kontrol sayfasına telefondan bakıp onay ya da kısa düzeltme yazmak.
- Yeni oturumu Fitlog deposu seçili olarak başlatıp "docs/3d-plan.md, Aşama N" demek.
- GitHub otomasyonu yazma izni isterse depo ayarlarından bir izni açmak (gerekirse oturumda adım adım anlatılır).

## Durum

- [x] Aşama 1: Model ve kas bölgeleri (2026-12-18; anatomik doku kullanıcı tarafından onaylandı)
- [x] Aşama 2: Tarif sistemi ve ilk hareket (2026-12-19; Dumbbell Lateral Raise formu kullanıcı tarafından onaylandı)
- [ ] Aşama 3: GitHub otomasyonu
- [ ] Aşama 4: Fitlog'da görüntüleyici. Görüntüleyici yazıldı ve denendi, ama kullanıcının kararıyla uygulamaya bağlanmadı (2026-12-19). Şimdilik yalnızca video üretiliyor. Kalanlar (kullanıcı isteyince): uygulamaya bağlamak ve iPhone'da akıcılık kontrolü.
- [ ] Aşama 5: Programdaki 13 hareket
