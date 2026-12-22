"""Fitlog 3D hareket: tarif dosyalarını (3d/tarifler/*.json) iskelet animasyonuna çevirir.

Açılar anatomik ve dereceyle verilir; sıfır noktası "nötr duruş"tur:
dik durur, kollar iki yanda aşağı sarkık, dirsek düz, avuç içi bacağa bakar (başparmak önde),
bacaklar modeldeki gibi hafif açık. Pozitif yönler:

  Gövde ve baş
    govde_one       gövdeyi öne eğer (bel ve sırt omurlarına üçe bölünür)
    govde_yana      gövdeyi sola eğer (eksi: sağa)
    govde_dondur    gövdeyi sola döndürür (eksi: sağa)
    bas_one         başı öne eğer (boyun ve başa ikiye bölünür)
  Kol (her biri iki kola birden; tek kol için _sol / _sag eki: dirsek_sol)
    kurek_kaldir    omuz başını yukarı kaldırır (köprücük kemiği)
    kurek_one       omuz başını öne alır
    omuz_kaldir     kolu gövdeden uzaklaştırır: 0 = aşağı sarkık, 90 = yere paralel, 180 = yukarıda
    omuz_duzlem     kaldırmanın yönü: 0 = tam yandan, 90 = tam önden, eksi = arkaya doğru
    omuz_dondur     kolu kendi ekseninde içe döndürür (eksi: dışa)
    dirsek          dirseği büker: 0 = düz
    onkol_dondur    avucu aşağı/arkaya çevirir (pronasyon); 0 = avuç içe, eksi = avuç öne/yukarı
    bilek           bileği avuç tarafına büker (eksi: geriye)
  Bacak
    kalca           uyluğu öne kaldırır (eksi: geriye)
    kalca_yana      uyluğu yana açar
    diz             dizi büker
    ayak_bilegi     ayak ucunu yukarı kaldırır (eksi: aşağı)
  Leğen ve duruş ("ayak_sabit": true olan tariflerde bacaklar ters kinematikle çözülür, ayaklar yerden kaymaz)
    kok_x, kok_y, kok_z     leğeni kaydırır (santimetre): sola, arkaya, yukarı. kok_z eksi = dizler yumuşar
    legen_one, legen_yana, legen_dondur   leğeni öne / sola eğer, sola döndürür
    durus_genislik  her ayağı dışa alır (cm); ayak_ac: ayak uçlarını dışa çevirir
    ayak_one        ayakları öne alır (cm)
    Yatış: legen_one = -90 sırtüstü yatırır (baş arkaya, +Y yönüne gelir).
  Çift elle bar (tarifte "bar": {"tutus": m, "aci": derece} varsa kollar bara ters kinematikle kilitlenir)
    ust_kol         üst kolun dikeyden başa doğru açısı (0 = tavana dik); dirsek yine bükülmedir
    bar_bilek       bileğin geriye yatması; bar_egik: barın sola/sağa eğimi; dirsek_acik: dirseğin dışa açılması (cm)
  Yüzey (yalnızca videolarda, studyo.py)
    kasilma         çalışan kasın kasılması 0..1: ışıma ve kabarma
    nefes           göğüs kafesinin genişlemesi 0..1

Eksenler (iskelet uzayı, Blender): ön = -Y, sol = +X, yukarı = +Z.
"""
import json
import math
import os

import bpy
from mathutils import Matrix, Quaternion, Vector

FPS = 30
TARAF = {"sol": "_l", "sag": "_r"}
PARMAK = ("index", "middle", "ring", "pinky")
EKLEMLER = {
    "govde_one", "govde_yana", "govde_dondur", "bas_one",
    "kurek_kaldir", "kurek_one", "omuz_kaldir", "omuz_duzlem", "omuz_dondur",
    "dirsek", "onkol_dondur", "bilek", "kavrama",
    "kalca", "kalca_yana", "diz", "ayak_bilegi",
    "bas_yana", "bas_dondur", "kok_x", "kok_y", "kok_z", "legen_one", "legen_yana", "legen_dondur",
    "durus_genislik", "ayak_ac", "ayak_one", "kasilma", "nefes", "ust_kol", "bar_bilek", "bar_egik", "dirsek_acik",
}
TEK_TARAFLI = {"govde_one", "govde_yana", "govde_dondur", "bas_one", "bas_yana", "bas_dondur",
               "kok_x", "kok_y", "kok_z", "legen_one", "legen_yana", "legen_dondur", "durus_genislik", "ayak_ac",
               "ayak_one", "kasilma", "nefes", "ust_kol", "bar_bilek", "bar_egik", "dirsek_acik"}
YAN_EK = ("_sol", "_sag")
# Sapı saran el (kavrama = 1). Açılar, her boğumun etini sap yüzeyine (yarıçap 16 mm) oturtan çözümden gelir.
KAVRAMA = {"index": (20, 74, 17), "middle": (26, 83, 23), "ring": (20, 53, 60), "pinky": (18, 55, 60)}
BASPARMAK_KOK = (5.87, 5.96, -12.29)  # dönme vektörü, derece (sol el)
BASPARMAK_EKSEN = (0.40, -0.73, -0.55)

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
ASAGI, ON = Vector((0, 0, -1)), Vector((0, -1, 0))


def rot(eksen, derece):
    return Quaternion(Vector(eksen).normalized(), math.radians(derece))


def cerceve(a, b):
    """a ana eksen, b ikinci eksen (a'ya dik hale getirilir): dik birim matris (sütunlar a, b', a x b')."""
    a = a.normalized()
    b = (b - a * a.dot(b)).normalized()
    return Matrix((a, b, a.cross(b))).transposed()


def esle(a0, b0, a1, b1):
    """(a0, b0) çiftini (a1, b1) çiftine taşıyan dönme."""
    return (cerceve(a1, b1) @ cerceve(a0, b0).transposed()).to_quaternion()


# --------------------------------------------------------------------------- tarif

def tarif_oku(yol):
    with open(yol, encoding="utf-8") as f:
        t = json.load(f)
    t["id"] = os.path.splitext(os.path.basename(yol))[0]
    t.setdefault("pozlar", [])
    for anahtar in ("ad", "baslangic") + (("sure", "tepe") if "egriler" in t else ("pozlar",)):
        if not t.get(anahtar):
            raise SystemExit(f"{yol}: '{anahtar}' eksik")
    for k, e in t.get("egriler", {}).items():
        z = [n[0] for n in e]
        if len(e) < 2 or z != sorted(set(z)) or z[0] < 0 or z[-1] >= t["sure"]:
            raise SystemExit(f"{yol}: '{k}' eğrisinin zamanları artan ve 0 ile {t['sure']} arasında olmalı")
    for poz in [t["baslangic"], t.get("egriler", {})] + t["pozlar"]:
        for k in poz:
            if k == "sure":
                continue
            kok = k[:-4] if k.endswith(YAN_EK) else k
            if kok not in EKLEMLER or (kok in TEK_TARAFLI and kok != k):
                raise SystemExit(f"{yol}: bilinmeyen eklem '{k}'")
    for poz in t["pozlar"]:
        if not poz.get("sure", 0) > 0:
            raise SystemExit(f"{yol}: her pozun 'sure' (saniye) değeri olmalı")
    return t


def _acik(poz):
    """Pozu taraf ekleriyle açar: {'dirsek': 15} -> {'dirsek_sol': 15, 'dirsek_sag': 15}."""
    out = {}
    for k, v in poz.items():
        if k == "sure":
            continue
        if k in TEK_TARAFLI or k.endswith(YAN_EK):
            continue
        for e in YAN_EK:
            out[k + e] = v
    for k, v in poz.items():
        if k in TEK_TARAFLI or k.endswith(YAN_EK):
            out[k] = v
    return out


def _egri_kareleri(tarif, fps):
    """İnsan gibi hareket: her eklemin kendi zaman eğrisi vardır, eklemler aynı anda başlayıp durmaz.

    Eğri noktaları ([saniye, değer]) döngüsel ve taşmasız (PCHIP) birleştirilir, sonra döngüsel Gauss
    süzgecinden geçer ("yumusaklik", saniye). Böylece hız ve ivme hiçbir yerde sıçramaz.
    "sag_gecikme" ve "sag_olcek": sağ kol sol kolu birebir kopyalamaz (küçük, doğal asimetri)."""
    import numpy as np
    from scipy.interpolate import PchipInterpolator
    from scipy.ndimage import gaussian_filter1d
    T, H = tarif["sure"], 480
    m = round(T * H)
    zaman = np.arange(m) / H
    n = max(2, round(T * fps))
    egriler = _acik(tarif["egriler"])
    sabit = _acik(tarif["baslangic"])
    gecikme, olcek = tarif.get("sag_gecikme", 0.0), tarif.get("sag_olcek", 1.0)
    dizi = {}
    for k, e in egriler.items():
        x = np.array([a[0] for a in e], float)
        y = np.array([a[1] for a in e], float)
        f = PchipInterpolator(np.concatenate([x + i * T for i in (-2, -1, 0, 1, 2)]), np.tile(y, 5))
        kay = gecikme if k.endswith("_sag") else 0.0
        v = gaussian_filter1d(f(zaman - kay), tarif.get("yumusaklik", 0.06) * H, mode="wrap")
        if k.endswith("_sag"):
            v = v[0] + (v - v[0]) * olcek
        dizi[k] = v

    def an(t):
        a = dict(sabit)
        a.update({k: float(np.interp(t % T, zaman, v, period=T)) for k, v in dizi.items()})
        return a
    return [an(i * T / n) for i in range(n)], n, [an(0.0), an(tarif["tepe"])]


def kareler(tarif, fps=FPS):
    """Tarifi kare kare açı sözlüklerine çevirir. Pozlar arası yumuşak geçiş (başta ve sonda hız sıfır).
    Hareket döngüyle oynatılır, bu yüzden son poz başlangıçla aynı olmalıdır.
    Dönüş: (kareler, kare sayısı, pozların tam açı sözlükleri)."""
    if "egriler" in tarif:
        return _egri_kareleri(tarif, fps)
    durumlar = [_acik(tarif["baslangic"])]
    for poz in tarif["pozlar"]:
        d = dict(durumlar[-1])
        d.update(_acik(poz))
        durumlar.append(d)
    anahtarlar = sorted(set().union(*durumlar))
    for d in durumlar:  # başlangıçta verilmeyen eklem sıfırdır
        for k in anahtarlar:
            d.setdefault(k, 0.0)
    fark = [k for k in anahtarlar if abs(durumlar[-1][k] - durumlar[0][k]) > 1e-6]
    if fark:
        raise SystemExit(f"{tarif['id']}: son poz başlangıçla aynı değil, döngü kapanmıyor: {fark}")
    sureler = [p["sure"] for p in tarif["pozlar"]]
    toplam = sum(sureler)
    n = max(2, round(toplam * fps))
    sonuc = []
    for i in range(n):  # son kare (= ilk kare) tekrar edilmez; oynatıcı döngüye sokar
        t = i / fps
        j, bas = 0, 0.0
        while j < len(sureler) - 1 and t >= bas + sureler[j]:
            bas += sureler[j]
            j += 1
        u = min(1.0, (t - bas) / sureler[j])
        u = u * u * u * (u * (u * 6 - 15) + 10)  # smootherstep
        a, b = durumlar[j], durumlar[j + 1]
        sonuc.append({k: a[k] + (b[k] - a[k]) * u for k in anahtarlar})
    return sonuc, n, durumlar


# --------------------------------------------------------------------------- iskelet

class Iskelet:
    """Dinlenme duruşundan (MakeHuman A duruşu) nötr duruşa geçişi ve anatomik açıları kemik dönmelerine çevirir."""

    ayak_sabit = False  # tarif belirler
    bar = None

    def ayarla(self, tarif):
        """Tarifin duruş kipini seçer: ayaklar yere sabit mi, eller bir bara kilitli mi."""
        self.ayak_sabit = tarif.get("ayak_sabit", False)
        self.bar = tarif.get("bar")

    def __init__(self, iskelet):
        self.ob = iskelet
        self.kemik = iskelet.data.bones
        self.R = {b.name: b.matrix_local.to_quaternion() for b in self.kemik}
        self.N = {b.name: Quaternion() for b in self.kemik}
        self._notr()

    def bas(self, ad):
        return self.kemik[ad].head_local.copy()

    def _notr(self):
        for t, e in TARAF.items():
            ust, alt, el = "upperarm" + e, "lowerarm" + e, "hand" + e
            u = self.bas(alt) - self.bas(ust)
            f = self.bas(el) - self.bas(alt)
            mafsal = u.cross(f)  # dirsek ekseni (bükme u'yu f'ye doğru döndürür)
            self.N[ust] = esle(u, mafsal, ASAGI, -X)
            self.N[alt] = esle(f, mafsal, ASAGI, -X)
            # El: bilekten orta parmak köküne eksen; başparmak tarafı öne, avuç içe bakar.
            a = self.bas("middle_01" + e) - self.bas(el)
            s = self.bas("index_01" + e) - self.bas("pinky_01" + e)
            self.N[el] = esle(a, s, ASAGI, ON)
            for p in PARMAK + ("thumb",):
                for k in (1, 2, 3):
                    self.N[f"{p}_0{k}{e}"] = self.N[el]

    def avuc(self, t):
        """Nötr duruşta avucun baktığı yön (içe)."""
        return -X if t == "sol" else X

    # Anatomik açıların nötr çerçevedeki dönmeleri. Tümü nötr duruşta, dünya eksenlerinde tanımlıdır;
    # zincir boyunca çarpılarak her kemiğin toplam dönmesi bulunur.
    def poz(self, a):
        G = {}
        sg = lambda t: 1 if t == "sol" else -1  # sol tarafta eksi Y ekseni yana açar
        omur = rot(X, a.get("govde_one", 0) / 3) @ rot(Y, -a.get("govde_yana", 0) / 3) @ rot(Z, a.get("govde_dondur", 0) / 3)
        legen = rot(X, a.get("legen_one", 0)) @ rot(Y, -a.get("legen_yana", 0)) @ rot(Z, a.get("legen_dondur", 0))
        G["pelvis"] = legen
        G["spine_01"] = legen @ omur
        G["spine_02"] = G["spine_01"] @ omur
        G["spine_03"] = G["spine_02"] @ omur
        boyun = rot(X, a.get("bas_one", 0) / 2) @ rot(Y, -a.get("bas_yana", 0) / 2) @ rot(Z, a.get("bas_dondur", 0) / 2)
        G["neck_01"] = G["spine_03"] @ boyun
        G["head"] = G["neck_01"] @ boyun
        for t, e in TARAF.items():
            v = lambda k: a.get(f"{k}_{t}", 0.0)
            s = sg(t)
            G["clavicle" + e] = G["spine_03"] @ rot(Y, -s * v("kurek_kaldir")) @ rot(Z, -s * v("kurek_one"))
            # Omuz: kaldırma düzleminde en kısa yoldan salınım, önce kendi ekseninde dönme.
            el, dz = math.radians(v("omuz_kaldir")), math.radians(v("omuz_duzlem"))
            yatay = Vector((s * math.cos(dz), -math.sin(dz), 0))
            hedef = yatay * math.sin(el) + ASAGI * math.cos(el)
            salinim = ASAGI.rotation_difference(hedef) if el < math.radians(179) else rot(yatay.cross(ASAGI), -el)
            omuz = G["spine_03"] @ salinim @ rot(Z, -s * v("omuz_dondur"))
            G["upperarm" + e] = omuz
            dirsek = omuz @ rot(-X, v("dirsek"))
            pron = rot(Z, -s * v("onkol_dondur"))
            G["lowerarm" + e] = dirsek @ Quaternion().slerp(pron, 0.5)  # dönmenin yarısı ön kola, yarısı ele
            G["hand" + e] = dirsek @ pron @ rot(Y, s * v("bilek"))
            self._parmaklar(G, t, e, v("kavrama"))
            G["thigh" + e] = G["pelvis"] @ rot(-X, v("kalca")) @ rot(Y, -s * v("kalca_yana"))
            G["calf" + e] = G["thigh" + e] @ rot(X, v("diz"))
            G["foot" + e] = G["calf" + e] @ rot(-X, v("ayak_bilegi"))
            if self.ayak_sabit:
                self._bacak_coz(G, a, e, s)
        if self.bar:
            self._kollar_bara(G, a)
        return G

    def _konum(self, G, a, ad):
        """Kemik başının pozdaki yeri (iskelet uzayı)."""
        b = self.kemik[ad]
        if ad == "pelvis" or b.parent is None:
            return b.head_local + (self.kok(a) if ad == "pelvis" else Vector())
        u = b.parent.name
        return self._konum(G, a, u) + (G[u] @ self.N[u] if u in G else Quaternion()) @ (b.head_local - b.parent.head_local)

    def avuc_ortasi(self, t):
        """Bilekten sapın eldeki merkezine vektör, nötr duruşta."""
        e = TARAF[t]
        a = self.N["hand" + e] @ (self.bas("middle_01" + e) - self.bas("hand" + e))
        return a.normalized() * (a.length * 0.93) + self.avuc(t) * 0.028 + Y * 0.006

    def bar_yeri(self, G, a):
        """Barın merkezi ve dönmesi. Bar ekseni yerel X, elin sırtı yerel Y, parmak kökü yönü yerel Z.
        Üst kol ve dirsek açılarından, iki omzun ortasındaki yan düzlemde hesaplanır."""
        S = (self._konum(G, a, "upperarm_l") + self._konum(G, a, "upperarm_r")) / 2
        l1 = (self.bas("lowerarm_l") - self.bas("upperarm_l")).length
        l2 = (self.bas("hand_l") - self.bas("lowerarm_l")).length
        yon = lambda d: Vector((0, math.sin(math.radians(d)), math.cos(math.radians(d))))
        ust = a.get("ust_kol", 0)
        on = ust + a.get("dirsek_sol", 0)
        el = on + a.get("bar_bilek", 0)
        o = self.avuc_ortasi("sol")
        C = S + yon(ust) * l1 + yon(on) * l2 + yon(el) * -o.z + yon(el + 90) * -abs(o.x)
        R = rot(Y, -a.get("bar_egik", 0)) @ rot(X, -el)
        return C, R, yon(ust)

    def _kollar_bara(self, G, a):
        """Her el barın bükümlü tutma yerine oturur; omuz ile bilek arası iki kemikli ters kinematikle çözülür."""
        C, R, ust = self.bar_yeri(G, a)
        al = math.radians(self.bar.get("aci", 0))
        for t, e in TARAF.items():
            s = 1 if t == "sol" else -1
            basparmak = R @ Vector((-s * math.cos(al), math.sin(al), 0))
            H = esle(ASAGI, ON, R @ Z, basparmak)
            bilek = C + R @ Vector((s * self.bar["tutus"], 0, 0)) - H @ self.avuc_ortasi(t)
            S = self._konum(G, a, "upperarm" + e)
            l1 = (self.bas("lowerarm" + e) - self.bas("upperarm" + e)).length
            l2 = (self.bas("hand" + e) - self.bas("lowerarm" + e)).length
            yol = bilek - S
            d = min(yol.length, (l1 + l2) * 0.9998)
            y = yol.normalized()
            kutup = S + ust * l1 + X * (s * a.get("dirsek_acik", 0) / 100) - S
            kutup = (kutup - y * kutup.dot(y)).normalized()
            c = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
            u1 = y * c + kutup * math.sqrt(max(0.0, 1 - c * c))
            f1 = (y * d - u1 * l1).normalized()
            # Dirsek ekseni: üst kol ve ön kol düzlemi (kol neredeyse düzken kutuptan alınır)
            on_yon = -kutup
            G["upperarm" + e] = esle(ASAGI, ON, u1, on_yon)
            on0 = G["upperarm" + e] @ rot(-X, math.degrees(u1.angle(f1)))
            # El ile ön kol arasındaki burulmanın yarısını ön kola ver
            q = on0.inverted() @ H
            burulma = Quaternion((q.w, 0, 0, q.z))
            if burulma.magnitude < 1e-6:
                burulma = Quaternion()
            burulma.normalize()
            if burulma.w < 0:
                burulma.negate()
            G["lowerarm" + e] = on0 @ Quaternion().slerp(burulma, 0.5)
            G["hand" + e] = H
            self._parmaklar(G, t, e, a.get("kavrama_" + t, 1))

    def kok(self, a):
        """Leğenin yer değiştirmesi (metre, iskelet uzayı)."""
        return Vector((a.get("kok_x", 0), a.get("kok_y", 0), a.get("kok_z", 0))) / 100

    def _bacak_coz(self, G, a, e, s):
        """İki kemikli ters kinematik: ayak yerde sabit, leğen nereye giderse diz ona göre bükülür."""
        P, K, D, B = (self.bas(k) for k in ("pelvis", "thigh" + e, "calf" + e, "foot" + e))
        ayak = rot(Z, s * a.get("ayak_ac", 0))
        kalca = P + self.kok(a) + G["pelvis"] @ (K - P)
        hedef = B + X * (s * a.get("durus_genislik", 0) / 100) + ON * (a.get("ayak_one", 0) / 100)
        u, f = D - K, B - D
        l1, l2 = u.length, f.length
        yol = hedef - kalca
        d = min(yol.length, (l1 + l2) * 0.9995)
        y = yol.normalized()
        on = ayak @ ON  # diz, ayak ucunun baktığı yöne bükülür
        on = (on - y * on.dot(y)).normalized()
        c = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
        u1 = y * c + on * math.sqrt(max(0.0, 1 - c * c))
        f1 = y * d - u1 * l1
        G["thigh" + e] = esle(u, ON, u1, on)
        G["calf" + e] = esle(f, ON, f1, on)
        G["foot" + e] = ayak

    def _parmaklar(self, G, t, e, kavrama):
        """kavrama 0..1: 0 = açık el (modeldeki gibi), 1 = sapı tam saran yumruk."""
        n = self.avuc(t)
        for p in PARMAK:
            onceki = G["hand" + e]
            for k in (1, 2, 3):
                ad = f"{p}_0{k}{e}"
                d = self.N[ad] @ (self.kemik[ad].tail_local - self.kemik[ad].head_local)
                G[ad] = onceki @ rot(d.cross(n), KAVRAMA[p][k - 1] * kavrama)
                onceki = G[ad]
        # Başparmak: kökte serbest dönme, sonra iki boğum; sağ el sol elin aynasıdır.
        s = 1 if t == "sol" else -1
        ayna = lambda v: Vector((v[0], s * v[1], s * v[2]))
        kok, eksen = ayna(BASPARMAK_KOK), ayna(BASPARMAK_EKSEN)
        onceki = G["hand" + e]
        for k, donus in enumerate((rot(kok, kok.length * kavrama), rot(eksen, 17.5 * kavrama), rot(eksen, 26.0 * kavrama)), 1):
            G[f"thumb_0{k}{e}"] = onceki = onceki @ donus

    def uygula(self, a):
        """Açıları iskeletin poz dönmelerine yazar (rotation_quaternion)."""
        G = self.poz(a)
        D = {}
        for b in self.kemik:  # ebeveynler önce gelir
            ust = D.get(b.parent.name, Quaternion()) if b.parent else Quaternion()
            D[b.name] = G[b.name] @ self.N[b.name] if b.name in G else ust
            Rc = self.R[b.name]
            pb = self.ob.pose.bones[b.name]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Rc.inverted() @ ust.inverted() @ D[b.name] @ Rc
            pb.location = Rc.inverted() @ self.kok(a) if b.name == "pelvis" else (0, 0, 0)
            pb.scale = (1, 1, 1)
        return G


# --------------------------------------------------------------------------- ekipman

def _malzeme(ad, renk, metal=0.6, puruz=0.45):
    m = bpy.data.materials.get(ad)
    if m:
        return m
    m = bpy.data.materials.new(ad)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = renk
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = puruz
    return m


def dambil(ad):
    """Yuvarlak plakalı, vidalı salon dambılı. Sap ekseni yerel Y, merkez orijin. Ölçüler metre.
    Her parça, (eksen boyu, yarıçap) profilinin sap çevresinde döndürülmesiyle kurulur."""
    import bmesh
    bm = bmesh.new()

    def torna(profil, malzeme, dilim=56, dalga=None):
        halka = []
        for y, r in profil:
            sira = []
            for i in range(dilim):
                t = 2 * math.pi * i / dilim
                q = r * (1 + dalga(t)) if dalga else r
                sira.append(bm.verts.new((q * math.cos(t), y, q * math.sin(t))))
            halka.append(sira)
        yuz = []
        for a, b in zip(halka, halka[1:]):
            for i in range(dilim):
                k = (i + 1) % dilim
                yuz.append(bm.faces.new((a[i], a[k], b[k], b[i])))
        yuz.append(bm.faces.new(halka[0]))
        yuz.append(bm.faces.new(halka[-1]))
        for f in yuz:
            f.material_index = malzeme
            f.smooth = True
        bmesh.ops.recalc_face_normals(bm, faces=yuz)

    torna([(-0.062, 0.0135), (-0.045, 0.0145), (-0.02, 0.0158), (0, 0.0162), (0.02, 0.0158), (0.045, 0.0145), (0.062, 0.0135)], 0, 32)

    def plaka(y0, k, r, isaret):
        """Dış yüzü çukur, kenarı yuvarlatılmış plaka."""
        p = [(0, 0.014), (0, r * 0.93), (k * 0.12, r * 0.985), (k * 0.3, r), (k * 0.7, r), (k * 0.88, r * 0.985),
             (k, r * 0.93), (k, r * 0.80), (k * 0.80, r * 0.76), (k * 0.78, r * 0.44), (k, r * 0.40), (k, 0.014)]
        torna([(isaret * (y0 + y), q) for y, q in p], 1)

    for i in (1, -1):
        torna([(i * 0.060, 0.012), (i * 0.060, 0.021), (i * 0.063, 0.023), (i * 0.068, 0.023), (i * 0.070, 0.021)], 0, 40)
        plaka(0.070, 0.019, 0.074, i)
        plaka(0.0905, 0.016, 0.068, i)
        plaka(0.108, 0.013, 0.058, i)
        # Yıldız somun ve vidalı uç
        torna([(i * 0.121, 0.012), (i * 0.121, 0.020), (i * 0.123, 0.0215), (i * 0.131, 0.0215), (i * 0.133, 0.020), (i * 0.133, 0.012)],
              0, 72, lambda t: 0.13 * max(-1, min(1, 1.6 * math.cos(6 * t))))
        vida = [(i * (0.132 + 0.0011 * j), 0.0118 if j % 2 else 0.0102) for j in range(22)]
        torna(vida + [(i * 0.157, 0.009)], 0, 28)
    me = bpy.data.meshes.new(ad)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(_malzeme("dambil_sap", (0.42, 0.42, 0.44, 1), metal=1.0, puruz=0.28))
    me.materials.append(_malzeme("dambil_bas", (0.012, 0.012, 0.014, 1), metal=0.15, puruz=0.42))
    ob = bpy.data.objects.new(ad, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def ez_bar(ad):
    """W bükümlü EZ bar, iki yanında ikişer plaka. Eksen yerel X; tutma yerlerinin ortası (±0.15, 0)."""
    import bmesh
    bm = bmesh.new()
    kose = [(0, 0.036), (0.062, 0.036), (0.098, 0.0208), (0.202, -0.0208), (0.236, -0.034), (0.292, 0.0), (0.345, 0.0)]
    # Köşeler yuvarlatılır (Chaikin), sonra ayna
    for _ in range(3):
        yeni = [kose[0]]
        for p, q in zip(kose, kose[1:]):
            yeni += [tuple(p[i] * 0.75 + q[i] * 0.25 for i in (0, 1)), tuple(p[i] * 0.25 + q[i] * 0.75 for i in (0, 1))]
        kose = yeni + [kose[-1]]
    yol = [(-x, y) for x, y in reversed(kose[1:])] + kose

    def halka(m, r, t, dilim):
        """m merkezli, t yönüne dik daire (bar düzlemi XY)."""
        n = Vector((-t.y, t.x, 0))
        return [bm.verts.new(m + (n * math.cos(w) + Z * math.sin(w)) * r) for w in (2 * math.pi * i / dilim for i in range(dilim))]

    def kabuk(halkalar, malzeme):
        yuz = [bm.faces.new((a[i], a[(i + 1) % len(a)], b[(i + 1) % len(a)], b[i]))
               for a, b in zip(halkalar, halkalar[1:]) for i in range(len(a))]
        yuz += [bm.faces.new(halkalar[0]), bm.faces.new(halkalar[-1])]
        for f in yuz:
            f.material_index, f.smooth = malzeme, True
        bmesh.ops.recalc_face_normals(bm, faces=yuz)

    P = [Vector((x, y, 0)) for x, y in yol]
    kabuk([halka(p, 0.0145, (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized(), 24) for i, p in enumerate(P)], 0)

    def torna(profil, malzeme, dilim=64):
        kabuk([halka(Vector((x, 0, 0)), r, X, dilim) for x, r in profil], malzeme)

    for i in (1, -1):
        torna([(i * x, r) for x, r in ((0.335, 0.0145), (0.336, 0.026), (0.338, 0.0275), (0.348, 0.0275), (0.350, 0.026))], 0, 40)
        torna([(i * x, r) for x, r in ((0.349, 0.024), (0.555, 0.024), (0.558, 0.022))], 0, 40)
        for x0, k, r in ((0.351, 0.030, 0.128), (0.383, 0.024, 0.098)):
            p = [(0, 0.024), (0, r * 0.95), (k * 0.1, r * 0.988), (k * 0.28, r), (k * 0.72, r), (k * 0.9, r * 0.988), (k, r * 0.95),
                 (k, r * 0.84), (k * 0.78, r * 0.81), (k * 0.76, r * 0.42), (k, r * 0.38), (k, 0.024)]
            torna([(i * (x0 + x), q) for x, q in p], 1)
        torna([(i * x, r) for x, r in ((0.409, 0.024), (0.409, 0.034), (0.411, 0.036), (0.427, 0.036), (0.429, 0.034), (0.429, 0.024))], 0, 40)
    me = bpy.data.meshes.new(ad)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(_malzeme("dambil_sap", (0.42, 0.42, 0.44, 1), metal=1.0, puruz=0.28))
    me.materials.append(_malzeme("dambil_bas", (0.012, 0.012, 0.014, 1), metal=0.15, puruz=0.42))
    ob = bpy.data.objects.new(ad, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


SEHPA_UST = 0.44  # döşemenin üst yüzü (m)


def sehpa(ad):
    """Düz bench sehpası: döşeme +Y yönünde uzanır (sırtüstü yatanın başı o yanda). Yere sabit durur."""
    import bmesh
    bm = bmesh.new()

    def kutu(merkez, boyut, malzeme, pah, parca=3):
        g = bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation(merkez) @ Matrix.Diagonal((*boyut, 1)))
        kenar = list({k for v in g["verts"] for k in v.link_edges})
        y = {f for v in g["verts"] for f in v.link_faces}
        for f in y:
            f.material_index = malzeme
        r = bmesh.ops.bevel(bm, geom=kenar, offset=pah, segments=parca, profile=0.5, affect="EDGES")
        for f in r["faces"]:
            f.material_index, f.smooth = malzeme, True

    kutu((0, 0.40, SEHPA_UST - 0.0325), (0.29, 1.16, 0.065), 0, 0.018, 5)
    kutu((0, 0.40, SEHPA_UST - 0.072), (0.20, 1.06, 0.014), 1, 0.003)
    kutu((0, 0.40, SEHPA_UST - 0.105), (0.055, 0.98, 0.055), 1, 0.006)
    for y in (0.02, 0.80):
        kutu((0, y, 0.19), (0.055, 0.055, 0.34), 1, 0.006)
        kutu((0, y, 0.029), (0.44, 0.06, 0.05), 1, 0.008)
        for x in (-0.205, 0.205):
            kutu((x, y, 0.026), (0.05, 0.068, 0.052), 2, 0.010)
    me = bpy.data.meshes.new(ad)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(_malzeme("sehpa_doseme", (0.014, 0.014, 0.016, 1), metal=0.0, puruz=0.5))
    me.materials.append(_malzeme("sehpa_metal", (0.11, 0.115, 0.13, 1), metal=0.6, puruz=0.42))
    me.materials.append(_malzeme("sehpa_lastik", (0.01, 0.01, 0.01, 1), metal=0.0, puruz=0.8))
    ob = bpy.data.objects.new(ad, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


EKIPMAN = {"dumbbell": dambil}  # ele bağlı, tarafı olan ekipman


def ekipman_ekle(isk, ad, poz0=None):
    """Ekipmanı oluşturur ve ilgili ele bağlar. ad: 'dumbbell_sol' gibi. Nesne adı 'ekipman_<ad>'."""
    if ad in ("sehpa", "ezbar"):
        nesne_adi = "ekipman_" + ad
        if nesne_adi in bpy.data.objects:
            return bpy.data.objects[nesne_adi]
        if ad == "sehpa":
            return sehpa(nesne_adi)
        # Bar sol ele bağlanır. İki el de bara kilitli çözüldüğü için sağ el de yerinde kalır.
        if not poz0:
            raise SystemExit("ezbar için tarifte 'bar' ve başlangıç pozu gerekir")
        ob = ez_bar(nesne_adi)
        G = isk.uygula(poz0)
        C, R, _ = isk.bar_yeri(G, poz0)
        ob.parent, ob.parent_type, ob.parent_bone = isk.ob, "BONE", "hand_l"
        bpy.context.view_layer.update()
        ob.matrix_world = Matrix.Translation(C) @ R.to_matrix().to_4x4()
        bpy.context.view_layer.update()
        dinlenme(isk)
        return ob
    tur, t = ad.rsplit("_", 1)
    if tur not in EKIPMAN or t not in TARAF:
        raise SystemExit(f"bilinmeyen ekipman '{ad}' (bilinenler: {sorted(EKIPMAN)}, taraf: sol/sag)")
    nesne_adi = "ekipman_" + ad
    if nesne_adi in bpy.data.objects:
        return bpy.data.objects[nesne_adi]
    e = TARAF[t]
    ob = EKIPMAN[tur](nesne_adi)
    # Avuç ortası nötr duruşta: bilekten orta parmak köküne doğru, avuç tarafına biraz içeride.
    N = isk.N["hand" + e]
    bilek = isk.bas("hand" + e)
    merkez_notr = isk.avuc_ortasi(t)
    # Dinlenme duruşuna geri taşı: nötrdeki yerleşim N ile döndürülmüştür.
    Ni = N.inverted()
    yer = bilek + Ni @ merkez_notr
    yon = Ni.to_matrix().to_4x4()  # sap ekseni (yerel Y) nötrde başparmak yönünde, yani önde
    ob.matrix_world = Matrix.Translation(yer) @ yon
    ob.parent = isk.ob
    ob.parent_type = "BONE"
    ob.parent_bone = "hand" + e
    bpy.context.view_layer.update()
    ob.matrix_world = Matrix.Translation(yer) @ yon
    return ob


# --------------------------------------------------------------------------- animasyon

def animasyon_kur(isk, tarif):
    """Tarifi iskelet eylemi (Action) olarak kaydeder ve NLA'ya iter. Dönüş: kare sayısı."""
    ob = isk.ob
    isk.ayarla(tarif)
    durumlar, n, _ = kareler(tarif)
    for ad in tarif.get("ekipman", []):
        ekipman_ekle(isk, ad, durumlar[0])
    ob.animation_data_create()
    eylem = bpy.data.actions.new(tarif["id"])
    ob.animation_data.action = eylem
    for i, a in enumerate(durumlar):
        isk.uygula(a)
        for pb in ob.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=i, group=pb.name)
        ob.pose.bones["pelvis"].keyframe_insert("location", frame=i, group="pelvis")
    # Döngü: son kareden sonra ilk kare (oynatıcı yumuşak kapansın diye)
    isk.uygula(durumlar[0])
    for pb in ob.pose.bones:
        pb.keyframe_insert("rotation_quaternion", frame=n, group=pb.name)
    ob.pose.bones["pelvis"].keyframe_insert("location", frame=n, group="pelvis")
    iz = ob.animation_data.nla_tracks.new()
    iz.name = tarif["id"]
    iz.strips.new(tarif["id"], 0, eylem)
    iz.mute = True
    ob.animation_data.action = None
    eylem.use_fake_user = True
    return n


def dinlenme(isk):
    for pb in isk.ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
