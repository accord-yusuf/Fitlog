#!/usr/bin/env python3
"""Fitlog 3D figür üretici.

Blender'ı ekransız çalıştırır (PyPI'daki `bpy` paketi), MakeHuman/MPFB ile kaslı, yüzsüz bir
manken figürü üretir, kasları lifleri ve kirişleriyle dokuya çizer (anatomi.py, kaslar.py) ve şunları yazar:

  models/fitlog-body.glb          model + iskelet + doku (renk ve normal haritası)
  models/fitlog-kas-grup.png      kas grubu haritası: piksel = grup numarası x 10 (Fitlog MG sırası, 0 = yok)
  models/hareketler.json          GLB'deki animasyonların listesi (ad, süre, gösterilecek ekipman)
  3d-kontrol/index.html           telefondan bakılacak kontrol sayfası
  3d-kontrol/figur-gri.jpg        figür gri, önden / arkadan / yandan
  3d-kontrol/figur-ten.jpg        figür ten renginde
  3d-kontrol/kaslar/<kas>.jpg     her kas grubu tek başına, uygulamadaki gibi vurgulu
  3d-kontrol/hareket/<id>.jpg     her hareketin başlangıç / orta / tepe pozları
  3d-kontrol/hareket/<id>.webp    hareketin döngü halinde oynayan görüntüsü
  3d-kontrol/hareket/<id>-<açı>.mp4  videolar (stüdyo görünümü, studyo.py), 1080 piksel, 60 kare/sn, sabit kamera, üç tekrar: capraz (45°), on, yan, arka (ffmpeg gerekir)

Hareketler 3d/tarifler/*.json dosyalarından gelir (biçim: hareket.py).

Kullanım:
  python 3d/build.py --mpfb /yol/mpfb2/src/mpfb [--doku 2048] [--no-render] [--video-yok]

Gerekenler: pip install bpy pillow scipy  (bpy'nin Python sürümüyle aynı Python)
"""
import argparse
import bisect
import glob
import html
import importlib
import json
import math
import os
import re
import shutil
import sys

import bpy
import addon_utils
import bmesh
from mathutils import Vector

ISKELET = None  # hareket.Iskelet, main() kurar
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "3d")
sys.path.insert(0, HERE)
URETIM = os.path.join(HERE, ".uretim")  # ara doku dosyaları (git'e girmez)

import hareket  # noqa: E402  (3d/ klasörü yola eklendikten sonra)

# Beden: MakeHuman makro değerleri (0..1). gender 1 = erkek.
# Hedef görünüm: 183 cm, 90 kg, yaklaşık %7 yağ; geniş omuz, V gövde, ince bel.
# Boy makrosu sabit kalır: kas sınırları (kas-bolgeleri.json) metre cinsinden bu boya göre yazıldı.
# 3D görüntüleyicide mutlak boyun önemi yok, yalnızca oranlar görünür.
BEDEN = {"gender": 1.0, "age": 0.5, "muscle": 1.0, "weight": 0.6, "height": 0.5, "proportions": 1.0}

# Makrodan sonra eklenen ayrıntı hedefleri (MPFB data/targets altında). l-/r- ile başlayanlar iki tarafa da uygulanır.
# Kullanıcı vücut geliştirici görünümünü istedi: güçlü V gövde, geniş omuz, dolgun göğüs ve kanat, kalın boyun.
EK_HEDEF = {
    "torso/torso-vshape-incr": 0.7,
    "torso/torso-muscle-pectoral-incr": 0.6,
    "torso/torso-muscle-dorsi-incr": 0.6,
    "torso/measure-waist-circ-decr": 0.5,
    "torso/measure-shoulder-dist-incr": 0.3,
    "stomach/stomach-pregnant-decr": 0.4,
    "arms/l-upperarm-shoulder-muscle-incr": 0.6,
    "arms/l-upperarm-muscle-incr": 0.5,
    "arms/l-lowerarm-muscle-incr": 0.4,
    "legs/l-upperleg-muscle-incr": 0.5,
    "legs/l-lowerleg-muscle-incr": 0.6,
    "neck/measure-neck-circ-incr": 0.3,
}

RIG = "game_engine"  # 53 kemik, parmaklar dahil, oyun motorlarına uygun sade iskelet

# Görünüm seçenekleri (sRGB). Uygulama malzemelerin rengini çalışırken değiştirir.
TENLER = {"gri": "#ffffff", "ten": "#e6b898"}  # doku rengiyle çarpılır
VURGU = (0xD6, 0x33, 0x2C)  # Fitlog --plate-red

# Genel bakış resmi için birbirinden ayrışan 24 renk (komşu kaslar farklı tonda olsun diye karışık sıralı).
PALET = [
    "#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#42d4f4", "#f032e6",
    "#bfef45", "#fabed4", "#469990", "#dcbeff", "#9a6324", "#fffac8", "#800000", "#aaffc3",
    "#808000", "#ffd8b1", "#000075", "#00e676", "#00b3b3", "#ff7f50", "#6b8e23", "#c71585",
]


# --------------------------------------------------------------------------- MPFB

def mpfb_kur(kaynak):
    """MPFB'yi Blender'ın kullanıcı eklenti klasörüne kopyalar ve etkinleştirir."""
    ext = bpy.utils.user_resource("EXTENSIONS", path="user_default", create=True)
    hedef = os.path.join(ext, "mpfb")
    if os.path.exists(hedef):
        shutil.rmtree(hedef)
    shutil.copytree(kaynak, hedef)
    addon_utils.enable("bl_ext.user_default.mpfb", default_set=True)


def mpfb(modul, ad):
    return getattr(importlib.import_module("bl_ext.user_default.mpfb." + modul), ad)


# --------------------------------------------------------------------------- figür

def figur_uret(beden, ek_hedef):
    """Sahneyi sıfırlar, MakeHuman figürünü ve iskeletini üretir. Baş henüz değiştirilmemiştir."""
    HS = mpfb("services.humanservice", "HumanService")
    HOP = mpfb("entities.objectproperties", "HumanObjectProperties")
    TS = mpfb("services.targetservice", "TargetService")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    govde = HS.create_human()
    for k, v in beden.items():
        HOP.set_value(k, v, entity_reference=govde)
    TS.reapply_macro_details(govde)
    LS = mpfb("services.locationservice", "LocationService")
    kok = LS.get_mpfb_data("targets")
    for ad, agirlik in ek_hedef.items():
        klasor, dosya = ad.split("/")
        for d in ([dosya, "r-" + dosya[2:]] if dosya.startswith("l-") else [dosya]):
            TS.load_target(govde, os.path.join(kok, klasor, d + ".target.gz"), weight=agirlik)
    iskelet = HS.add_builtin_rig(govde, RIG)
    TS.bake_targets(govde)

    # Yardımcı geometriyi (saç, giysi, diş, göz, eklem küpleri) sil. Yalnızca gövde kalır.
    tut = {"body"}
    gidx = {vg.index: vg.name for vg in govde.vertex_groups}
    bm = bmesh.new()
    bm.from_mesh(govde.data)
    deform = bm.verts.layers.deform.active
    sil = []
    for v in bm.verts:
        adlar = {gidx[i] for i, w in v[deform].items() if w > 0}
        if not adlar & tut:
            sil.append(v)
    bmesh.ops.delete(bm, geom=sil, context="VERTS")
    bm.to_mesh(govde.data)
    bm.free()

    # Kemik adı taşımayan köşe gruplarını ve maske değiştiricilerini kaldır.
    kemikler = {b.name for b in iskelet.data.bones}
    for vg in list(govde.vertex_groups):
        if vg.name not in kemikler:
            govde.vertex_groups.remove(vg)
    for m in list(govde.modifiers):
        if m.type != "ARMATURE":
            govde.modifiers.remove(m)

    # Ağırlığı olmayan köşeleri kafaya bağla (manken başı bunları siler).
    bas = govde.vertex_groups.get("head")
    if bas is not None:
        for v in govde.data.vertices:
            if not v.groups:
                bas.add([v.index], 1.0, "REPLACE")

    govde.name = "FitlogBody"
    govde.data.name = "FitlogBody"
    iskelet.name = "FitlogRig"
    iskelet.data.name = "FitlogRig"
    return govde, iskelet


def bas_degistir(govde):
    """Yüzü siler, yerine manken başını koyar ve yüzeyi yumuşak gölgelendirir."""
    manken_basi(govde)
    for p in govde.data.polygons:
        p.use_smooth = True


def manken_basi(govde, hata_ayikla=None):
    """Yüzü (göz, kulak, burun, dudak) siler, yerine özelliksiz, pürüzsüz bir manken başı koyar.

    1. Orijinal başın biçimi, baş merkezinden her yöne ışın atılarak ölçülür.
    2. Bu yarıçap haritasında dar çıkıntılar (kulak, burun, dudak) morfolojik açma ile silinir,
       sonra harita yumuşatılır. Kafatası ve çene biçimi kalır.
    3. Ağırlığı en çok "head" kemiğinde olan köşeler silinir. Yeni baş eşit aralıklı sütunlarla
       örülür ve boynun açık kalan ağzına fermuar gibi dikilir. Böylece boyunla ek yeri olmaz.
    """
    import numpy as np
    from mathutils.bvhtree import BVHTree

    me = govde.data
    gi = govde.vertex_groups["head"].index
    bas = []
    for v in me.vertices:
        if v.groups and max(v.groups, key=lambda g: g.weight).group == gi:
            bas.append(v.co.copy())
    zmin, zmax = min(p.z for p in bas), max(p.z for p in bas)
    ymin, ymax = min(p.y for p in bas), max(p.y for p in bas)
    c = Vector((0.0, (ymin + ymax) / 2 + 0.012, zmin + 0.55 * (zmax - zmin)))

    # 1) Yarıçap haritası: teta (yatay açı, 0 = ön, 90 = sol) x fi (yükseklik açısı).
    #    Yalnızca baş ve boyun yüzleri (omuzlara çarpmasın diye).
    kose = [v.co.copy() for v in me.vertices]
    yuzler = [p.vertices[:] for p in me.polygons if p.center.z > zmin - 0.08]
    agac = BVHTree.FromPolygons(kose, yuzler)
    adim = 3.0
    TH = np.arange(-180.0, 180.0, adim)
    PH = np.arange(-87.0, 90.01, adim)

    def yon(th, ph):
        t, p = math.radians(th), math.radians(ph)
        return Vector((math.sin(t) * math.cos(p), -math.cos(t) * math.cos(p), math.sin(p)))

    # Önde (|teta| < 55) en dış çarpma: ağız içi ölçümü yanıltmasın.
    # Yanda ve arkada ilk çarpma: kulak kepçesi başın dışında kaldığı için ölçüme girmez.
    ENFAZLA = 0.2
    ham = np.full((len(PH), len(TH)), np.nan)
    for j, ph in enumerate(PH):
        for i, th in enumerate(TH):
            d = yon(th, ph)
            en_dis = abs(th) < 55
            o, son = c.copy(), None
            for _ in range(12 if en_dis else 1):
                kalan = ENFAZLA - (o - c).length
                if kalan <= 0:
                    break
                hit = agac.ray_cast(o, d, kalan)
                if hit[0] is None:
                    break
                son = (hit[0] - c).length
                o = hit[0] + d * 1e-4
            if son is not None:
                ham[j, i] = son

    def doldur(a):
        a = a.copy()
        for _ in range(300):
            bos = np.isnan(a)
            if not bos.any():
                break
            st = np.stack([np.roll(a, 1, 1), np.roll(a, -1, 1),
                           np.vstack([a[:1], a[:-1]]), np.vstack([a[1:], a[-1:]])])
            say = (~np.isnan(st)).sum(0)
            yeni = np.where(say > 0, np.nansum(st, 0) / np.maximum(say, 1), np.nan)
            a[bos] = yeni[bos]
        return a

    def suzgec(a, wp, wt, f):
        p = np.pad(a, ((wp, wp), (0, 0)), mode="edge")
        st = [np.roll(p, dt, 1)[wp + dp: wp + dp + a.shape[0]] for dp in range(-wp, wp + 1) for dt in range(-wt, wt + 1)]
        return f(np.stack(st), 0)

    def bulanik(a, kez):
        for _ in range(kez):
            a = (np.roll(a, 1, 1) + 2 * a + np.roll(a, -1, 1)) / 4
            p = np.pad(a, ((1, 1), (0, 0)), mode="edge")
            a = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        return a

    ham = doldur(ham)
    # Kapama (önce en büyük, sonra en küçük süzgeç): dar çukurları doldurur (göz, ağız, kulak çukuru).
    # Açma (önce en küçük, sonra en büyük süzgeç): dar çıkıntıları siler (burun, kulak kepçesi, dudak).
    kapali = suzgec(suzgec(ham, 5, 7, np.max), 5, 7, np.min)
    acik = suzgec(suzgec(kapali, 5, 9, np.min), 5, 9, np.max)
    yumusak = bulanik(acik, 10)
    gecis = bulanik(acik, 2)  # boyna yakın ilk satırlar: orijinal yüzeye yakın ama çukursuz
    if hata_ayikla:
        hata_ayikla(ham, acik, yumusak)

    def ornekle(a, th, ph):
        x = ((th + 180.0) % 360.0) / adim
        y = min(max((ph - PH[0]) / adim, 0.0), len(PH) - 1.001)
        i0, j0 = int(math.floor(x)) % len(TH), int(math.floor(y))
        fx, fy = x - math.floor(x), y - j0
        i1 = (i0 + 1) % len(TH)
        return ((a[j0, i0] * (1 - fx) + a[j0, i1] * fx) * (1 - fy) + (a[j0 + 1, i0] * (1 - fx) + a[j0 + 1, i1] * fx) * fy)

    # 2) Başı sil, boynun ağzını (açık kenar halkasını) bul.
    bm = bmesh.new()
    bm.from_mesh(me)
    deform = bm.verts.layers.deform.verify()
    isaret = bm.faces.layers.int.get("yeni_bas") or bm.faces.layers.int.new("yeni_bas")  # katman, yüz oluşturmadan önce
    sil = [v for v in bm.verts if v[deform] and max(v[deform].items(), key=lambda kv: kv[1])[0] == gi]
    bmesh.ops.delete(bm, geom=sil, context="VERTS")
    kalan = {e for e in bm.edges if e.is_boundary}
    halkalar = []
    while kalan:
        e = kalan.pop()
        sira = [e.verts[0], e.verts[1]]
        while True:
            devam = [k for k in sira[-1].link_edges if k in kalan]
            if not devam:
                break
            kalan.discard(devam[0])
            sonraki = devam[0].other_vert(sira[-1])
            if sonraki is sira[0]:
                break
            sira.append(sonraki)
        halkalar.append(sira)
    if len(halkalar) != 1:
        raise SystemExit(f"manken_basi: tek bir boyun ağzı bekleniyordu, {len(halkalar)} açık kenar halkası var")
    halka = halkalar[0]

    def aci(p):
        d = p - c
        return math.degrees(math.atan2(d.x, -d.y)), math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))

    # Halkayı teta artan yönde, en küçük tetalı köşeden başlayarak diz; tetayı açılmış (sürekli) tut.
    toplam = sum((aci(b.co)[0] - aci(a.co)[0] + 180) % 360 - 180 for a, b in zip(halka, halka[1:] + halka[:1]))
    if toplam < 0:
        halka.reverse()
    bas_i = min(range(len(halka)), key=lambda i: aci(halka[i].co)[0])
    halka = halka[bas_i:] + halka[:bas_i]
    h_teta = [aci(halka[0].co)[0]]
    for a, b in zip(halka, halka[1:]):
        h_teta.append(h_teta[-1] + (aci(b.co)[0] - aci(a.co)[0] + 180) % 360 - 180)

    def halkada(th):
        """Halkanın verilen tetadaki yükseklik açısı ve en yakın köşesi."""
        en = min(range(len(halka)), key=lambda i: abs((h_teta[i] - th + 180) % 360 - 180))
        # iki komşu köşe arasında doğrusal ara değer
        best = None
        for i in range(len(halka)):
            t0, t1 = h_teta[i], h_teta[i + 1] if i + 1 < len(halka) else h_teta[0] + 360
            for kay in (0, 360, -360):
                tt = th + kay
                if t0 <= tt <= t1 and t1 > t0:
                    f = (tt - t0) / (t1 - t0)
                    p0, p1 = aci(halka[i].co)[1], aci(halka[(i + 1) % len(halka)].co)[1]
                    best = p0 + (p1 - p0) * f
                    break
            if best is not None:
                break
        if best is None:
            best = aci(halka[en].co)[1]
        return best, halka[en]

    # 3) Eşit aralıklı sütunlarla yeni başı ör.
    SUTUN, SATIR, GECIS = 48, 30, 6
    sutunlar = []
    for j in range(SUTUN):
        th = -180.0 + j * 360.0 / SUTUN
        ph0, yakin = halkada(th)
        agirlik0 = dict(yakin[deform].items())
        sutun = []
        for k in range(1, SATIR):
            ph = ph0 + (89.0 - ph0) * k / SATIR
            w = min(1.0, (k - 1) / GECIS)
            w = w * w * (3 - 2 * w)
            r = ornekle(gecis, th, ph) * (1 - w) + ornekle(yumusak, th, ph) * w
            nv = bm.verts.new(c + yon(th, ph) * r)
            for g, a in agirlik0.items():
                if g != gi:
                    nv[deform][g] = a * (1 - w)
            nv[deform][gi] = agirlik0.get(gi, 0.0) * (1 - w) + w
            sutun.append(nv)
        sutunlar.append(sutun)
    tepe = bm.verts.new(c + Vector((0, 0, float(np.mean(yumusak[-1])))))
    tepe[deform][gi] = 1.0

    yeni = []
    for j in range(SUTUN):
        a, b = sutunlar[j], sutunlar[(j + 1) % SUTUN]
        for k in range(SATIR - 2):
            yeni.append(bm.faces.new([a[k], b[k], b[k + 1], a[k + 1]]))
        yeni.append(bm.faces.new([a[-1], b[-1], tepe]))

    # Fermuar: halka (n köşe) ile ilk satır (SUTUN köşe) arasını üçgenlerle ör.
    A, tA = halka, h_teta + [h_teta[0] + 360]
    B = [s[0] for s in sutunlar]
    tB = [-180.0 + j * 360.0 / SUTUN for j in range(SUTUN + 1)]
    # İki dizinin başlangıcını hizala: tA[0] [-180, 180) aralığında, tB[0] = -180.
    ia = ib = 0
    n, m = len(A), len(B)
    while ia < n or ib < m:
        ilerle_a = ib >= m or (ia < n and tA[ia + 1] <= tB[ib + 1])
        if ilerle_a:
            yeni.append(bm.faces.new([A[ia % n], A[(ia + 1) % n], B[ib % m]]))
            ia += 1
        else:
            yeni.append(bm.faces.new([A[ia % n], B[(ib + 1) % m], B[ib % m]]))
            ib += 1
    bmesh.ops.recalc_face_normals(bm, faces=yeni)
    # Yeni baş yüzlerini işaretle: doku koordinatları (UV) sonra bunlara ayrıca verilir.
    for f in yeni:
        f[isaret] = 1
    govde["bas_merkez"] = list(c)

    # Ek yerini yumuşat: halka, geçiş satırları ve altındaki iki sıra boyun köşesi.
    yumusat = set(A) | {v for s in sutunlar for v in s[:GECIS]}
    for _ in range(2):
        yumusat |= {e.other_vert(v) for v in list(yumusat) for e in v.link_edges}
    for _ in range(6):
        bmesh.ops.smooth_vert(bm, verts=list(yumusat), factor=0.5,
                              use_axis_x=True, use_axis_y=True, use_axis_z=True)

    # Kemik ağırlıklarını da aynı bölgede (biraz daha geniş) yumuşat: baş dönerken boyunda kırışık olmasın.
    agir = set(yumusat) | {v for s in sutunlar for v in s[:GECIS + 4]}
    for _ in range(2):
        agir |= {e.other_vert(v) for v in list(agir) for e in v.link_edges}
    for _ in range(12):
        yeni_w = {}
        for v in agir:
            komsu = [e.other_vert(v) for e in v.link_edges] + [v]
            top = {}
            for u in komsu:
                for g, a in u[deform].items():
                    top[g] = top.get(g, 0.0) + a
            yeni_w[v] = top
        for v, top in yeni_w.items():
            toplam = sum(top.values()) or 1.0
            v[deform].clear()
            for g, a in top.items():
                if a / toplam > 0.005:
                    v[deform][g] = a / toplam
    bm.to_mesh(me)
    bm.free()


# --------------------------------------------------------------------------- kas bölgeleri

# --------------------------------------------------------------------------- anatomik doku

def dokulari_uret(govde, iskelet, N, kas_anahtarlari):
    """Kas çizimi dokularını üretir (anatomi.py, kaslar.py). Dönüş: renk, normal, grup dosya yolları ve grup piksel sayıları."""
    import numpy as np
    from PIL import Image
    import anatomi
    import doku
    import kaslar
    doku.uv_duzenle(govde)
    pk = doku.Pikseller(govde, N)
    beden = anatomi.Beden(govde, iskelet)
    deri = anatomi.deri_maskesi(govde, pk)
    sonuc = anatomi.doku_uret(beden, pk, kaslar.KASLAR, kas_anahtarlari, deri=deri)
    os.makedirs(URETIM, exist_ok=True)
    renk = doku.doldur(pk.resim(sonuc["renk"]), pk.dolu)
    renk_yol = os.path.join(URETIM, "renk.png")
    doku.kaydet(np.stack([renk] * 3, -1), renk_yol)
    normal_yol = os.path.join(URETIM, "normal.png")
    doku.kaydet(doku.normal_haritasi(pk, pk.resim(sonuc["yukseklik"])), normal_yol)
    # Kas grubu haritası: piksel değeri = grup numarası x 10 (Fitlog MG sırası, 1..24; 0 = kas yok)
    grup = pk.resim(sonuc["grup"].astype(np.int32), bos=0)
    grup = doku.doldur(grup, pk.dolu)
    grup_yol = os.path.join(ROOT, "models", "fitlog-kas-grup.png")
    os.makedirs(os.path.dirname(grup_yol), exist_ok=True)
    Image.fromarray((grup * 10).astype(np.uint8), mode="L").save(grup_yol, optimize=True)
    np.savez(os.path.join(URETIM, "haritalar.npz"), grup=grup.astype(np.uint8),
             yukseklik=doku.doldur(pk.resim(sonuc["yukseklik"]), pk.dolu).astype(np.float32))  # stüdyo için
    sayilar = {k: int((sonuc["grup"] == i + 1).sum()) for i, k in enumerate(kas_anahtarlari)}
    me = govde.data
    me.materials.clear()
    me.materials.append(doku.dokulu_malzeme("govde", renk_yol, normal_yol))
    for p in me.polygons:
        p.material_index = 0
    if "yeni_bas" in me.attributes:
        me.attributes.remove(me.attributes["yeni_bas"])
    return grup_yol, sayilar


def glb_yaz(govde, iskelet, yol, ekipman=()):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in (govde, iskelet, *ekipman):
        o.select_set(True)
    bpy.context.view_layer.objects.active = iskelet
    for pb in iskelet.pose.bones:  # GLB dinlenme duruşunda yazılır; hareketler animasyondadır
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    bpy.context.scene.render.fps = hareket.FPS
    var = bool(iskelet.animation_data and iskelet.animation_data.nla_tracks)
    bpy.ops.export_scene.gltf(
        filepath=yol,
        export_format="GLB",
        use_selection=True,
        export_skins=True,
        export_animations=var,
        export_animation_mode="ACTIONS",
        export_force_sampling=True,
        export_frame_step=1,
        export_anim_slide_to_zero=True,
        export_morph=False,
        export_texcoords=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=90,
        export_yup=True,
    )


# --------------------------------------------------------------------------- kontrol görselleri

GORUNUMLER = [  # ad, kamera yönü (kameradan figüre)
    ("on", Vector((0, 1, 0))),
    ("arka", Vector((0, -1, 0))),
    ("yan", Vector((-1, 0, 0))),
]


def _sahne_kur(govde):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.film_transparent = True
    sc.render.resolution_x = 480
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"

    dunya = bpy.data.worlds.new("dunya")
    dunya.use_nodes = True
    dunya.node_tree.nodes["Background"].inputs[0].default_value = (0.6, 0.6, 0.62, 1)
    dunya.node_tree.nodes["Background"].inputs[1].default_value = 0.45
    sc.world = dunya

    kam_veri = bpy.data.cameras.new("kamera")
    kam_veri.type = "ORTHO"
    kam_veri.ortho_scale = 1.95
    kam = bpy.data.objects.new("kamera", kam_veri)
    sc.collection.objects.link(kam)
    sc.camera = kam

    for ad, yon, guc in (("anahtar", (0.9, -1.2, 1.6), 3.6), ("dolgu", (-1.2, -0.4, 0.6), 0.9), ("arka", (0.3, 1.4, 1.2), 2.0)):
        isik = bpy.data.lights.new(ad, "SUN")
        isik.energy = guc
        isik.angle = math.radians(8)
        o = bpy.data.objects.new(ad, isik)
        o.rotation_euler = Vector(yon).to_track_quat("Z", "Y").to_euler()
        sc.collection.objects.link(o)
    return sc, kam


def _kamera_yerlestir(kam, yon):
    hedef = Vector((0, 0, 0.88))
    kam.location = hedef - yon * 5
    kam.rotation_euler = (-yon).to_track_quat("Z", "Y").to_euler()


def _lin(hex_renk):
    """sRGB onaltılık rengi Blender'ın doğrusal rengine çevirir."""
    c = [int(hex_renk[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c) + (1.0,)


def _render(sc, yol):
    sc.render.filepath = yol
    bpy.ops.render.render(write_still=True)


def _ton_ekle(m, renk):
    """Doku rengini bir renkle çarpar (yalnızca kontrol görselleri için; GLB'de malzeme rengiyle yapılır)."""
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    kaynak = bsdf.inputs["Base Color"].links[0].from_socket
    karis = nt.nodes.new("ShaderNodeMix")
    karis.data_type = "RGBA"
    karis.blend_type = "MULTIPLY"
    giris = {i.name: i for i in karis.inputs if i.type == "RGBA"}
    [i for i in karis.inputs if i.name == "Factor" and i.type == "VALUE"][0].default_value = 1.0
    nt.links.new(kaynak, giris["A"])
    giris["B"].default_value = renk
    nt.links.new([o for o in karis.outputs if o.type == "RGBA"][0], bsdf.inputs["Base Color"])
    return karis, kaynak


def _ton_kaldir(m, karis, kaynak):
    nt = m.node_tree
    nt.links.new(kaynak, nt.nodes["Principled BSDF"].inputs["Base Color"])
    nt.nodes.remove(karis)


ZEMIN = (0.086, 0.086, 0.09)


def _birlestir(rgb, alfa):
    import numpy as np
    return rgb * alfa[..., None] + np.array(ZEMIN) * (1 - alfa[..., None])


def _kimlik_malzemesi(grup_yol):
    """Kas grubu haritasını düz renk olarak gösteren malzeme (en yakın piksel, ışık yok)."""
    km = bpy.data.materials.get("kimlik")
    if km:
        return km
    km = bpy.data.materials.new("kimlik")
    km.use_nodes = True
    nt = km.node_tree
    nt.nodes.clear()
    tx = nt.nodes.new("ShaderNodeTexImage")
    tx.image = bpy.data.images.load(grup_yol, check_existing=True)
    tx.image.colorspace_settings.name = "Non-Color"
    tx.interpolation = "Closest"
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tx.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    return km


def _siyah_malzeme():
    m = bpy.data.materials.get("kimlik_siyah")
    if m:
        return m
    m = bpy.data.materials.new("kimlik_siyah")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0, 0, 0, 1)
    nt.links.new(em.outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs[0])
    return m


def _render_gri(sc, yol, ornek=48):
    sc.cycles.samples = ornek
    sc.cycles.use_denoising = True
    sc.render.filter_size = 1.5
    sc.view_settings.view_transform = "Standard"
    _render(sc, yol)


def _render_id(sc, me, km, yol):
    """Kas grubu kimlik görüntüsü: her piksel için grup numarası (0 = kas yok, -1 = boş). Ekipman siyah (0) çizilir."""
    import numpy as np
    from PIL import Image
    asil = me.materials[0]
    ekipman = [o for o in bpy.data.objects if o.name.startswith("ekipman_") and not o.hide_render]
    eski = {o.name: list(o.data.materials) for o in ekipman}
    siyah = _siyah_malzeme()
    for o in ekipman:
        for i in range(len(o.data.materials)):
            o.data.materials[i] = siyah
    me.materials[0] = km
    sc.cycles.samples = 1
    sc.cycles.use_denoising = False
    sc.render.filter_size = 0.01
    ham_var = "Raw" in [e.identifier for e in sc.view_settings.bl_rna.properties["view_transform"].enum_items]
    sc.view_settings.view_transform = "Raw" if ham_var else "Standard"
    _render(sc, yol)
    me.materials[0] = asil
    for o in ekipman:
        for i, m in enumerate(eski[o.name]):
            o.data.materials[i] = m
    sc.view_settings.view_transform = "Standard"
    idr = np.asarray(Image.open(yol).convert("RGBA"))
    v = idr[..., 0].astype(np.float64) / 255
    if not ham_var:  # Standard görünümde sRGB'den doğrusala
        v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    idx = np.rint(v * 255 / 10).astype(np.int32)
    idx[idr[..., 3] < 128] = -1
    return idx


def _parlat(rgba, idx, oranlar, kas_anahtarlari):
    """Uygulamadaki gibi: çalışan kas, orana göre Fitlog kırmızısıyla boyanır (ana kas güçlü, yardımcı soluk)."""
    import numpy as np
    rgb = rgba[..., :3].copy()
    lum = rgb.mean(-1, keepdims=True)
    kirmizi = np.clip(np.array(VURGU) / 255 * (0.05 + 1.65 * lum), 0, 1)
    for i, k in enumerate(kas_anahtarlari):
        o = oranlar.get(k, 0)
        if o <= 0:
            continue
        m = idx == i + 1
        g = 0.88 * min(1.0, o)
        rgb[m] = (g * kirmizi + (1 - g) * rgb)[m]
    return _birlestir(rgb, rgba[..., 3])


def kontrol_gorselleri(govde, grup_yol, kas_adlari, kas_anahtarlari, sayilar, cikis, genel_yol=None):
    import numpy as np
    from PIL import Image

    os.makedirs(os.path.join(cikis, "kaslar"), exist_ok=True)
    gecici = os.path.join(URETIM, "kontrol")
    os.makedirs(gecici, exist_ok=True)
    sc, kam = _sahne_kur(govde)
    me = govde.data
    asil = me.materials[0]

    km = _kimlik_malzemesi(grup_yol)
    ekipman = [o for o in bpy.data.objects if o.name.startswith("ekipman_")]
    for o in ekipman:  # figür görsellerinde ekipman yok
        o.hide_render = True

    gri, ten, idler = {}, {}, {}
    for ad, yon in GORUNUMLER:
        _kamera_yerlestir(kam, yon)
        _render_gri(sc, os.path.join(gecici, ad + "_gri.png"))
        karis, kaynak = _ton_ekle(asil, _lin(TENLER["ten"]))
        _render(sc, os.path.join(gecici, ad + "_ten.png"))
        _ton_kaldir(asil, karis, kaynak)
        for hedef, dosya in ((gri, "_gri.png"), (ten, "_ten.png")):
            hedef[ad] = np.asarray(Image.open(os.path.join(gecici, ad + dosya)).convert("RGBA")).astype(np.float32) / 255
        idler[ad] = _render_id(sc, me, km, os.path.join(gecici, ad + "_id.png"))

    def birlestir(rgb, alfa):
        return _birlestir(rgb, alfa)

    def kirp(dizi, kenar=12):
        return dizi[kenar:-kenar, :]

    # 1) Figür: gri ve ten rengi
    for ad_, kaynak_ in (("gri", gri), ("ten", ten)):
        paneller = [kirp(birlestir(kaynak_[ad][..., :3], kaynak_[ad][..., 3])) for ad, _ in GORUNUMLER]
        res = Image.fromarray((np.concatenate(paneller, axis=1) * 255).astype(np.uint8))
        res = res.resize((res.width * 2 // 3, res.height * 2 // 3), Image.LANCZOS)
        res.save(os.path.join(cikis, f"figur-{ad_}.jpg"), quality=86)

    # 2) Geliştirme için: her grup kendi renginde
    if genel_yol:
        paneller = []
        for ad, _ in GORUNUMLER:
            g = gri[ad]
            rgb = g[..., :3].copy()
            lum = rgb.mean(-1, keepdims=True)
            for i, k in enumerate(kas_anahtarlari):
                renk = np.array([int(PALET[i][j:j + 2], 16) for j in (1, 3, 5)]) / 255
                maske = idler[ad] == i + 1
                rgb[maske] = (renk * (0.35 + 0.95 * lum))[maske]
            paneller.append(kirp(birlestir(np.clip(rgb, 0, 1), g[..., 3])))
        Image.fromarray((np.concatenate(paneller, axis=1) * 255).astype(np.uint8)).save(genel_yol, quality=86)

    # 3) Her kas grubu tek başına: çizim gri, grup Fitlog kırmızısıyla boyanır
    vurgu = np.array(VURGU) / 255
    for i, k in enumerate(kas_anahtarlari):
        paneller = []
        for ad in ("on", "arka", "yan"):
            g = gri[ad]
            rgb = g[..., :3].copy()
            lum = rgb.mean(-1, keepdims=True)
            maske = idler[ad] == i + 1
            kirmizi = np.clip(vurgu * (0.05 + 1.65 * lum), 0, 1)
            rgb[maske] = (0.88 * kirmizi + 0.12 * rgb)[maske]
            paneller.append(kirp(birlestir(rgb, g[..., 3])))
        res = Image.fromarray((np.concatenate(paneller, axis=1) * 255).astype(np.uint8))
        res = res.resize((res.width // 2, res.height // 2), Image.LANCZOS)
        res.save(os.path.join(cikis, "kaslar", k + ".jpg"), quality=84)
    shutil.rmtree(gecici, ignore_errors=True)
    hareketler = hareket_gorselleri(govde, cikis, kas_anahtarlari) if TARIFLER else []
    kontrol_sayfasi(cikis, kas_adlari, kas_anahtarlari, sayilar, hareketler)


# Hareket görsellerinin kameraları (kameradan figüre yön). Tarifteki "kamera" alanı ana görünümü seçer.
KAMERALAR = {
    "on_capraz": Vector((0.6, 1, -0.12)).normalized(),
    "arka_capraz": Vector((0.6, -1, -0.12)).normalized(),
    "on": Vector((0, 1, 0)),
    "yan": Vector((-1, 0, 0)),
}
TARIFLER = sorted(glob.glob(os.path.join(HERE, "tarifler", "*.json")))


VIDEO = True  # --video-yok ile kapanır
VIDEO_FPS = 60
VIDEO_TEKRAR = 3
VIDEO_BOYUT = 1080
VIDEO_ORNEK = 6
# Sabit kameralar: ad, sayfadaki adı, kameradan figüre yön. Görünüm (beden, şort, ışık, ışıma): studyo.py
VIDEO_ACILAR = [
    ("capraz", "45° çapraz", Vector((1, 1, -0.13)).normalized()),
    ("on", "karşıdan", Vector((0, 1, -0.13)).normalized()),
    ("yan", "yandan", Vector((-1, 0, -0.13)).normalized()),
    ("arka", "arkadan", Vector((0, -1, -0.13)).normalized()),
]


def video_kareleri(st, t, aci, klasor, parca=(0, 1)):
    """Bir açının karelerini çizer. Var olan kareler atlanır: yarıda kalan üretim kaldığı yerden sürer.
    parca (i, k): karelerin k'da biri, böylece iş birden çok sürece bölünebilir."""
    os.makedirs(klasor, exist_ok=True)
    ISKELET.ayarla(t)
    kareler, n, _ = hareket.kareler(t, VIDEO_FPS)
    st.ac(VIDEO_BOYUT, VIDEO_BOYUT, VIDEO_ORNEK)
    st.yonelt(next(y for a, _, y in VIDEO_ACILAR if a == aci))
    for i in range(parca[0], n, parca[1]):
        yol = os.path.join(klasor, f"{i:04d}.png")
        if os.path.exists(yol):
            continue
        st.poz(ISKELET, kareler[i])
        gecici = os.path.join(klasor, f"yarim_{i:04d}.png")
        st.cek(gecici)
        os.replace(gecici, yol)
        if i % 30 == 0:
            print(f"  {t['id']}-{aci} {i}/{n}", flush=True)
    return n


def video_birlestir(klasor, yol, n):
    """Tek tekrarın karelerini VIDEO_TEKRAR kez döngüye sokup H.264 MP4 yazar (kamera sabit, tekrarlar aynı)."""
    import subprocess
    ff = shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("ffmpeg yok, video üretilemez (--video-yok ile kapatılabilir)")
    eksik = [i for i in range(n) if not os.path.exists(os.path.join(klasor, f"{i:04d}.png"))]
    if eksik:
        raise SystemExit(f"{yol}: {len(eksik)} kare eksik")
    subprocess.run(
        [ff, "-y", "-loglevel", "error", "-stream_loop", str(VIDEO_TEKRAR - 1), "-framerate", str(VIDEO_FPS),
         "-i", os.path.join(klasor, "%04d.png"), "-c:v", "libx264", "-preset", "slow", "-crf", "17",
         "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-vf", "scale=out_color_matrix=bt709", "-r", str(VIDEO_FPS), "-movflags", "+faststart", yol], check=True)


def kas_oranlari(ad):
    """index.html'deki hareket kataloğundan (CAT) hareketin kas oranları: {'delt_s': 1.0, ...}."""
    with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
        metin = f.read()
    m = re.search(r"\['" + re.escape(ad) + r"', '[^']*', '([a-z_]+:[^']*)'", metin)
    if not m:
        print(f"Uyarı: '{ad}' index.html kataloğunda yok, kontrol görselinde kas parlaması olmayacak")
        return {}
    return {k: float(v) for k, v in (p.split(":") for p in m.group(1).split())}


def hareket_gorselleri(govde, cikis, kas_anahtarlari):
    """Her tarif için, stüdyo görünümünde: poz özeti (jpg), videolar (mp4) ve döngü (webp). Dönüş: sayfa bilgileri."""
    from PIL import Image
    klasor = os.path.join(cikis, "hareket")
    os.makedirs(klasor, exist_ok=True)
    st = studyo_kur(govde, kas_anahtarlari)
    sonuc = []
    for yol in TARIFLER:
        t = hareket.tarif_oku(yol)
        studyo_hazirla(st, t)
        ana = KAMERALAR[t.get("kamera", "on_capraz")]
        _, n, durumlar = hareket.kareler(t)
        ISKELET.ayarla(t)
        ara = os.path.join(URETIM, "video", t["id"])

        # 1) Poz özeti: üst sıra ana kameradan başlangıç / orta / tepe; alt sıra soldan başlangıç, önden ve soldan tepe
        if "tepe" in t:
            orta = hareket.kareler(t, 60)[0][round(t["tepe"] * 30)]
        else:
            orta = {k: (durumlar[0][k] + durumlar[1][k]) / 2 for k in durumlar[0]}
        sira = [(durumlar[0], ana), (orta, ana), (durumlar[1], ana),
                (durumlar[0], KAMERALAR["yan"]), (durumlar[1], KAMERALAR["on"]), (durumlar[1], KAMERALAR["yan"])]
        ozet = Image.new("RGB", (480 * 3, 480 * 2))
        st.ac(480, 480, 24)
        tek = os.path.join(URETIM, "poz.png")
        for i, (a, y) in enumerate(sira):
            st.yonelt(y)
            st.poz(ISKELET, a)
            st.cek(tek)
            ozet.paste(Image.open(tek).convert("RGB"), ((i % 3) * 480, (i // 3) * 480))
        ozet.save(os.path.join(klasor, t["id"] + ".jpg"), quality=88)

        # 2) Videolar: her açıdan sabit kamera
        videolar = []
        if VIDEO:
            for ad, baslik, _ in VIDEO_ACILAR:
                kl = os.path.join(ara, ad)
                vn = video_kareleri(st, t, ad, kl)
                video_birlestir(kl, os.path.join(klasor, f"{t['id']}-{ad}.mp4"), vn)
                videolar.append((ad, baslik))
        else:  # önceki üretimin videoları duruyorsa sayfada kalır
            videolar = [(a, b) for a, b, _ in VIDEO_ACILAR if os.path.exists(os.path.join(klasor, f"{t['id']}-{a}.mp4"))]

        # 3) Döngü: çapraz videonun karelerinden, saniyede 20 kare
        kl = os.path.join(ara, "capraz")
        if VIDEO:
            resim = [Image.open(os.path.join(kl, f"{i:04d}.png")).convert("RGB").resize((480, 480), Image.LANCZOS)
                     for i in range(0, vn, 3)]
            resim[0].save(os.path.join(klasor, t["id"] + ".webp"), save_all=True, append_images=resim[1:],
                          duration=50, loop=0, quality=72, method=4)
        sonuc.append({"id": t["id"], "ad": t["ad"], "sure": n / hareket.FPS, "videolar": videolar})
        print(f"Hareket görseli: {t['id']} ({n} kare, {len(videolar)} video)")
    hareket.dinlenme(ISKELET)
    return sonuc


def studyo_kur(govde, kas_anahtarlari, inceltme=2):
    """Stüdyo sahnesini kurar; asıl figürü ve kontrol ışıklarını render'dan gizler."""
    import numpy as np
    import studyo
    d = np.load(os.path.join(URETIM, "haritalar.npz"))
    for o in bpy.data.objects:
        if o is govde or o.type == "LIGHT":
            o.hide_render = True
    hareket.dinlenme(ISKELET)
    return studyo.Studyo(govde, ISKELET.ob, d["yukseklik"], d["grup"], kas_anahtarlari, os.path.join(URETIM, "renk.png"), inceltme)


def studyo_hazirla(st, t):
    """Tarifin çalışan kaslarını ve ekipmanını seçer."""
    st.kas_ayarla(t.get("kaslar") or kas_oranlari(t["ad"]))
    st.hedef = tuple(t.get("sahne", {}).get("hedef", (0, 0, 0.92)))
    kullan = {"ekipman_" + e for e in t.get("ekipman", [])}
    for o in bpy.data.objects:
        if o.name.startswith("ekipman_"):
            o.hide_render = o.name not in kullan


def kontrol_sayfasi(cikis, kas_adlari, kas_anahtarlari, sayilar, hareketler=()):
    hk = "".join(
        f'<section class="hareket"><h3>{html.escape(h["ad"])} <small>({h["sure"]:.1f} sn döngü)</small></h3>'
        f'<img src="hareket/{h["id"]}.webp" alt="{html.escape(h["ad"])}: döngü halinde hareket" class="dongu">'
        + (('<p>Videolar (60 kare/sn, üç tekrar): ' + ' · '.join(f'<a href="hareket/{h["id"]}-{a}.mp4">{b}</a>' for a, b in h["videolar"]) + '</p>') if h.get("videolar") else '') +
        f'<img src="hareket/{h["id"]}.jpg" alt="{html.escape(h["ad"])}: başlangıç, orta ve tepe pozları" loading="lazy">'
        f'</section>'
        for h in hareketler
    )
    hareket_bolumu = f"""<h2>Hareketler</h2>
  <p>Üstteki görüntü hareketi döngü halinde oynatır. Alttaki resimde üst sıra: başlangıç, orta, tepe (önden çapraz); alt sıra: başlangıç soldan, tepe önden, tepe soldan. Ana kas turuncu-kırmızı parlar, yardımcı kaslar oranlarına göre daha soluktur; parlaklık kasılmayla artıp azalır. Form yanlışsa hareketin adını ve neyin yanlış olduğunu yazın (örneğin "tepede kol daha yüksek", "dirsek daha bükük").</p>
  {hk}""" if hareketler else ""
    kartlar = "".join(
        f'<figure><img src="kaslar/{k}.jpg" alt="{html.escape(kas_adlari[k])}: önden, arkadan, yandan" loading="lazy">'
        f'<figcaption><b>{i + 1}. {html.escape(kas_adlari[k])}</b></figcaption></figure>'
        for i, k in enumerate(kas_anahtarlari)
    )
    sayfa = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fitlog 3D kontrol: kas bölgeleri ve hareketler</title>
<meta name="claude:search" content="Fitlog 3D figürünün kontrol sayfası. Kasları lifleri ve kirişleriyle çizilmiş gri anatomik figürün önden, arkadan ve yandan görünümleri; her kartta bir kas grubu kırmızıyla vurgulu. Écorché, kas haritası, anatomi kontrol listesi.">
<style>
  :root {{ color-scheme: dark; --bg:#121212; --fg:#eee; --mut:#a8a8a8; --card:#1b1b1b; --line:#2c2c2c; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font:16px/1.5 system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); }}
  main {{ max-width: 1000px; margin: 0 auto; padding: 20px 16px 48px; }}
  h1 {{ font-size: 1.4rem; margin: 0 0 4px; }}
  h2 {{ font-size: 1.1rem; margin: 28px 0 8px; }}
  p {{ margin: 0 0 10px; color: var(--mut); }}
  img {{ max-width: 100%; height: auto; display: block; border-radius: 10px; background:#161617; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }}
  figure {{ margin: 0; background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 8px; }}
  figcaption {{ padding: 6px 4px 0; font-size: .95rem; }}
  h3 {{ font-size: 1rem; margin: 18px 0 8px; }}
  h3 small {{ color: var(--mut); font-weight: normal; }}
  .hareket img {{ margin-bottom: 10px; }}
  .hareket img.dongu {{ max-width: 400px; width: 100%; }}
</style>
</head>
<body>
<main>
  <h1>3D figür kontrolü</h1>
  <p>Kaslar lifleri, kirişleri ve aralarındaki oluklarla çizildi. Uygulamada yalnızca çalışan kas renk değiştirir. Bir kasın yeri ya da görünümü yanlışsa kart numarasını ve neyin yanlış olduğunu yazın.</p>
  {hareket_bolumu}
  <h2>Figür: gri</h2>
  <img src="figur-gri.jpg" alt="Gri anatomik figür önden, arkadan ve soldan">
  <h2>Figür: ten rengi</h2>
  <img src="figur-ten.jpg" alt="Ten rengi anatomik figür önden, arkadan ve soldan">
  <h2>Kas kas</h2>
  <p>Her resimde soldan sağa: önden, arkadan, soldan. Kırmızı alan o kasın Fitlog'da parlayacağı bölge.</p>
  <div class="grid">{kartlar}</div>
</main>
</body>
</html>
"""
    with open(os.path.join(cikis, "index.html"), "w", encoding="utf-8") as f:
        f.write(sayfa)


# --------------------------------------------------------------------------- ana akış

def kas_listesi():
    """index.html'deki MG dizisinden kas anahtarlarını ve Türkçe adlarını okur (tek kaynak)."""
    with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
        metin = f.read()
    blok = re.search(r"const MG = \[(.*?)\n\];", metin, re.S).group(1)
    ciftler = re.findall(r"\['(\w+)', '([^']+)'", blok)
    if len(ciftler) != 24:
        raise SystemExit(f"index.html'de 24 kas grubu bekleniyordu, {len(ciftler)} bulundu")
    return [k for k, _ in ciftler], dict(ciftler)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--mpfb", required=True, help="mpfb2 deposundaki src/mpfb klasörü")
    ap.add_argument("--doku", type=int, default=2048, help="doku boyutu (piksel)")
    ap.add_argument("--no-render", action="store_true", help="kontrol görsellerini üretme")
    ap.add_argument("--video-yok", action="store_true", help="hareket videolarını (MP4) üretme")
    ap.add_argument("--genel", help="geliştirme için: her kas grubunu ayrı renkte gösteren resmi bu yola yaz")
    args = ap.parse_args(argv)

    global VIDEO
    VIDEO = not args.video_yok
    kas_anahtarlari, kas_adlari = kas_listesi()
    mpfb_kur(os.path.abspath(args.mpfb))
    govde, iskelet = figur_uret(BEDEN, EK_HEDEF)
    bas_degistir(govde)
    grup_yol, sayilar = dokulari_uret(govde, iskelet, args.doku, kas_anahtarlari)
    global ISKELET
    ISKELET = hareket.Iskelet(iskelet)
    liste = []
    for yol in TARIFLER:
        t = hareket.tarif_oku(yol)
        n = hareket.animasyon_kur(ISKELET, t)
        liste.append({"id": t["id"], "ad": t["ad"], "sure": round(n / hareket.FPS, 3),
                      "ekipman": ["ekipman_" + e for e in t.get("ekipman", [])], "kamera": t.get("kamera", "on_capraz")})
        print(f"Animasyon: {t['id']} ({n} kare, {n / hareket.FPS:.2f} sn)")
    ekipman = [o for o in bpy.data.objects if o.name.startswith("ekipman_")]

    print("Kas grubu başına doku pikseli:")
    for k in kas_anahtarlari:
        print(f"  {k:10s} {sayilar[k]:8d}  {kas_adlari[k]}")
    eksik = [k for k in kas_anahtarlari if sayilar[k] == 0]
    if eksik:
        raise SystemExit(f"Hiç pikseli olmayan kas grubu var: {eksik}")
    print(f"Köşe: {len(govde.data.vertices)}, yüz: {len(govde.data.polygons)}, kemik: {len(iskelet.data.bones)}")

    glb = os.path.join(ROOT, "models", "fitlog-body.glb")
    glb_yaz(govde, iskelet, glb, ekipman)
    with open(os.path.join(ROOT, "models", "hareketler.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": hareket.FPS, "hareketler": liste}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"GLB: {glb} ({os.path.getsize(glb) / 1e6:.2f} MB), kas grubu haritası: {grup_yol}")

    if not args.no_render:
        kontrol_gorselleri(govde, grup_yol, kas_adlari, kas_anahtarlari, sayilar, os.path.join(ROOT, "3d-kontrol"), args.genel)
        print("Kontrol görselleri: 3d-kontrol/")


if __name__ == "__main__":
    main()
