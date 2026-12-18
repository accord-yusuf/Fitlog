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
- Çıktı: `models/fitlog-body.glb` 1,6 MB (10.697 köşe, tek malzeme, 2048 piksellik renk ve normal haritası) ve `models/fitlog-kas-grup.png`. Tam üretim 4 çekirdekte yaklaşık 60 saniye. Gerekenler: `pip install bpy pillow scipy`.

## Dosya düzeni (planlanan)

```
3d/
  build.py              Blender'da ekransız çalışan genel komut dosyası
  kas-bolgeleri.json    24 kas grubunun modeldeki sınırları ve elle düzeltmeler
  tarifler/
    dumbbell-lateral-raise.json
    ...
.github/workflows/3d.yml  tarif ya da build.py değişince modeli üretir
models/
  fitlog-body.glb       model + kas bölgeleri + tüm hareket animasyonları
3d-kontrol/
  index.html            kullanıcının telefondan bakacağı kontrol sayfası
  <hareket>.jpg         başlangıç / orta / tepe pozları tek resimde
vendor/three/           three.js ve GLB yükleyici (lisans dosyasıyla)
```

## Tarif biçimi (taslak)

```json
{
  "ad": "Dumbbell Lateral Raise",
  "ekipman": ["dumbbell_sag", "dumbbell_sol"],
  "baslangic": { "omuz_yana": 5, "dirsek": 15 },
  "pozlar": [
    { "sure": 2.0, "omuz_yana": 85, "dirsek": 15 },
    { "sure": 2.0, "omuz_yana": 5, "dirsek": 15 }
  ],
  "kamera": "on_capraz"
}
```

Eklem adları ve açı yönleri Aşama 2'de kesinleşir. Ekipman (dambıl, bar, kablo makinesi, sehpa) basit geometrik şekillerle temsil edilir.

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
- [ ] Aşama 2: Tarif sistemi ve ilk hareket. Aşama 1'in çalışması `claude/youthful-hawking-foukfi` dalında; main'e alınmadıysa Aşama 2 bu daldan başlamalı.
- [ ] Aşama 3: GitHub otomasyonu
- [ ] Aşama 4: Fitlog'da görüntüleyici
- [ ] Aşama 5: Programdaki 13 hareket
