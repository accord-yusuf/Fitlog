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
}
TEK_TARAFLI = {"govde_one", "govde_yana", "govde_dondur", "bas_one"}
YAN_EK = ("_sol", "_sag")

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
    for anahtar in ("ad", "baslangic", "pozlar"):
        if anahtar not in t:
            raise SystemExit(f"{yol}: '{anahtar}' eksik")
    for poz in [t["baslangic"]] + t["pozlar"]:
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


def kareler(tarif, fps=FPS):
    """Tarifi kare kare açı sözlüklerine çevirir. Pozlar arası yumuşak geçiş (başta ve sonda hız sıfır).
    Hareket döngüyle oynatılır, bu yüzden son poz başlangıçla aynı olmalıdır.
    Dönüş: (kareler, kare sayısı, pozların tam açı sözlükleri)."""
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
        G["pelvis"] = Quaternion()
        G["spine_01"] = omur
        G["spine_02"] = G["spine_01"] @ omur
        G["spine_03"] = G["spine_02"] @ omur
        boyun = rot(X, a.get("bas_one", 0) / 2)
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
        return G

    def _parmaklar(self, G, t, e, kavrama):
        """kavrama 0..1: 0 = açık el (modeldeki gibi), 1 = sapı tam saran yumruk."""
        n = self.avuc(t)
        acilar = {1: 72, 2: 85, 3: 55}
        for p in PARMAK:
            onceki = G["hand" + e]
            for k in (1, 2, 3):
                ad = f"{p}_0{k}{e}"
                d = self.N[ad] @ (self.kemik[ad].tail_local - self.kemik[ad].head_local)
                G[ad] = onceki @ rot(d.cross(n), acilar[k] * kavrama)
                onceki = G[ad]
        onceki = G["hand" + e]
        for k, (aci, ice) in {1: (60, 15), 2: (50, 0), 3: (50, 0)}.items():
            ad = f"thumb_0{k}{e}"
            d = self.N[ad] @ (self.kemik[ad].tail_local - self.kemik[ad].head_local)
            G[ad] = onceki @ rot(d.cross(n), aci * kavrama) @ rot(n, (ice if t == "sol" else -ice) * kavrama)
            onceki = G[ad]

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
            pb.location = (0, 0, 0)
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
    """Altıgen başlı dambıl (yaklaşık 10 kg). Sap ekseni yerel Y, merkez orijin. Ölçüler metre."""
    import bmesh
    bm = bmesh.new()
    sap_r, sap_y = 0.0165, 0.135
    bas_r, bas_k = 0.062, 0.052
    yatir = Matrix.Rotation(math.radians(90), 4, "X")
    r = bmesh.ops.create_cone(bm, segments=16, radius1=sap_r, radius2=sap_r, depth=sap_y + bas_k, cap_ends=True, matrix=yatir)
    for f in {f for v in r["verts"] for f in v.link_faces}:
        f.material_index = 0
        f.smooth = len(f.verts) == 4
    for isaret in (1, -1):
        m = Matrix.Translation((0, isaret * (sap_y / 2 + bas_k / 2), 0)) @ yatir
        r = bmesh.ops.create_cone(bm, segments=6, radius1=bas_r, radius2=bas_r, depth=bas_k, cap_ends=True, matrix=m)
        for f in {f for v in r["verts"] for f in v.link_faces}:
            f.material_index = 1
    me = bpy.data.meshes.new(ad)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(_malzeme("dambil_sap", (0.32, 0.32, 0.33, 1), metal=0.9, puruz=0.35))
    me.materials.append(_malzeme("dambil_bas", (0.035, 0.035, 0.038, 1), metal=0.2, puruz=0.6))
    ob = bpy.data.objects.new(ad, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


EKIPMAN = {"dumbbell": dambil}


def ekipman_ekle(isk, ad):
    """Ekipmanı oluşturur ve ilgili ele bağlar. ad: 'dumbbell_sol' gibi. Nesne adı 'ekipman_<ad>'."""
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
    a = N @ (isk.bas("middle_01" + e) - bilek)
    merkez_notr = a.normalized() * (a.length * 0.93) + isk.avuc(t) * 0.028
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
    for ad in tarif.get("ekipman", []):
        ekipman_ekle(isk, ad)
    durumlar, n, _ = kareler(tarif)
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
