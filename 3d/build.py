#!/usr/bin/env python3
"""Fitlog 3D figür üretici.

Blender'ı ekransız çalıştırır (PyPI'daki `bpy` paketi), MakeHuman/MPFB ile kaslı,
yüzsüz bir manken figürü üretir, Fitlog'daki 24 kas grubunu yüzeye bölge olarak boyar ve
şunları yazar:

  models/fitlog-body.glb          model + iskelet + her kas için ayrı malzeme
  3d-kontrol/index.html           telefondan bakılacak kontrol sayfası
  3d-kontrol/figur-gri.jpg        figür gri, önden / arkadan / yandan
  3d-kontrol/figur-ten.jpg        figür ten renginde
  3d-kontrol/kaslar/<kas>.jpg     her kas tek başına, uygulamadaki gibi vurgulu

Kullanım:
  python 3d/build.py --mpfb /yol/mpfb2/src/mpfb [--no-render]

Gerekenler: pip install bpy pillow  (bpy'nin Python sürümüyle aynı Python)
"""
import argparse
import bisect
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "3d")

# Beden: MakeHuman makro değerleri (0..1). gender 1 = erkek.
# Hedef görünüm: 183 cm, 90 kg, yaklaşık %7 yağ; geniş omuz, V gövde, ince bel.
# Boy makrosu sabit kalır: kas sınırları (kas-bolgeleri.json) metre cinsinden bu boya göre yazıldı.
# 3D görüntüleyicide mutlak boyun önemi yok, yalnızca oranlar görünür.
BEDEN = {"gender": 1.0, "age": 0.5, "muscle": 1.0, "weight": 0.6, "height": 0.5, "proportions": 1.0}

# Kas sınırlarının hesaplandığı referans beden: kullanıcının sınırları onayladığı beden (2026-12-18).
# Sınırlar bu bedende hesaplanır ve aynı yüzlere taşınır (iki beden de aynı MakeHuman ağından gelir,
# yüz numaraları aynıdır). Böylece BEDEN ya da EK_HEDEF değişse de onaylı sınırlar kaymaz.
REFERANS_BEDEN = {"gender": 1.0, "age": 0.5, "muscle": 0.85, "weight": 0.45, "height": 0.5, "proportions": 0.5}
REFERANS_EK_HEDEF = {}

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

GOVDE_RENK = (0.42, 0.42, 0.42, 1.0)  # doğrusal renk; ekranda orta gri. GLB'deki varsayılan renk.
# Görünüm seçenekleri (sRGB). Uygulama malzemelerin rengini çalışırken değiştirir.
TENLER = {"gri": "#aaaaaa", "ten": "#c99a78"}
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


def bolgeleri_tasi(govde, bolgeler, kas_anahtarlari):
    """Referans bedende hesaplanan kas bölgelerini yüz özniteliği olarak yazar, başı değiştirir,
    sonra bölgeleri yeni yüz sırasına göre geri okur. Yeni baş yüzleri kassızdır."""
    me = govde.data
    if len(me.polygons) != len(bolgeler):
        raise SystemExit(f"Referans beden ile figürün yüz sayısı farklı: {len(bolgeler)} / {len(me.polygons)}")
    no = {k: i + 1 for i, k in enumerate(kas_anahtarlari)}
    oz = me.attributes.new("kas", "INT", "FACE")
    oz.data.foreach_set("value", [no[k] if k else 0 for k in bolgeler])
    manken_basi(govde)
    for p in me.polygons:
        p.use_smooth = True
    degerler = [0] * len(me.polygons)
    me.attributes["kas"].data.foreach_get("value", degerler)
    me.attributes.remove(me.attributes["kas"])
    return [kas_anahtarlari[d - 1] if d else None for d in degerler]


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

def _aralik(deger, ar):
    return ar[0] <= deger <= ar[1]


def bolgeleri_hesapla(govde, iskelet, kurallar, duzeltmeler, kas_anahtarlari):
    """Her yüze bir kas anahtarı (ya da None) verir."""
    mw = iskelet.matrix_world
    kemik_uc = {b.name: (mw @ b.head_local, mw @ b.tail_local) for b in iskelet.data.bones}
    vg_ad = {vg.index: vg.name for vg in govde.vertex_groups}
    me = govde.data

    # Gövdenin ön-arka merkezi: orta çizgiye yakın köşelerin, z'nin ±3 cm çevresindeki en ön ve en arka noktasının ortası.
    orta = sorted((v.co.z, v.co.y) for v in me.vertices if abs(v.co.x) < 0.06)
    oz = [z for z, _ in orta]

    onbellek = {}

    def merkez_y(z):
        k = round(z * 200)
        if k not in onbellek:
            i, j = bisect.bisect_left(oz, z - 0.03), bisect.bisect_right(oz, z + 0.03)
            ys = [y for _, y in orta[i:j]] or [0.0]
            onbellek[k] = (min(ys) + max(ys)) / 2
        return onbellek[k]

    CERCEVE = {"upperarm": "upperarm", "clavicle": "upperarm", "lowerarm": "lowerarm", "hand": "lowerarm",
               "thigh": "thigh", "calf": "calf", "foot": "calf"}

    def uzuv(p, kemik):
        bas, uc = kemik_uc[kemik]
        eks = uc - bas
        L = eks.length
        a = eks / L
        t = (p - bas).dot(a) / L
        on = Vector((0, -1, 0))
        on = (on - a * on.dot(a)).normalized()
        yan = Vector((1 if p.x >= 0 else -1, 0, 0))
        yan = (yan - a * yan.dot(a) - on * yan.dot(on)).normalized()
        r = (p - bas) - a * (p - bas).dot(a)
        teta = math.degrees(math.atan2(r.dot(yan), r.dot(on)))
        return t, teta

    sonuc = []
    for poly in me.polygons:
        agirlik = {}
        for vi in poly.vertices:
            for g in me.vertices[vi].groups:
                ad = vg_ad.get(g.group)
                if ad:
                    agirlik[ad] = agirlik.get(ad, 0) + g.weight
        if not agirlik:
            sonuc.append(None)
            continue
        kemik = max(agirlik, key=agirlik.get)
        taban = re.sub(r"_[lr]$", "", kemik)
        p = poly.center
        ax = abs(p.x)
        phi = math.degrees(math.atan2(ax, -(p.y - merkez_y(p.z))))
        t = teta = None
        if taban in CERCEVE:
            taraf = "_l" if p.x >= 0 else "_r"
            t, teta = uzuv(p, CERCEVE[taban] + taraf)

        kas = None
        for kural in kurallar:
            if kural.get("kemik") and taban not in kural["kemik"]:
                continue
            if "z" in kural and not _aralik(p.z, kural["z"]):
                continue
            if "ax" in kural and not _aralik(ax, kural["ax"]):
                continue
            if "phi" in kural and not _aralik(phi, kural["phi"]):
                continue
            if "t" in kural and (t is None or not _aralik(t, kural["t"])):
                continue
            if "teta" in kural and (teta is None or not any(_aralik(teta, a) for a in kural["teta"])):
                continue
            kas = kural["kas"]
            break
        sonuc.append(kas)

    for kas, yuzler in duzeltmeler.items():
        for f in yuzler:
            if 0 <= f < len(sonuc):
                sonuc[f] = None if kas == "govde" else kas

    bilinmeyen = {k for k in sonuc if k} - set(kas_anahtarlari)
    if bilinmeyen:
        raise SystemExit(f"kas-bolgeleri.json bilinmeyen kas anahtarı içeriyor: {sorted(bilinmeyen)}")
    return sonuc


def malzeme(ad, renk):
    m = bpy.data.materials.new(ad)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = renk
    bsdf.inputs["Roughness"].default_value = 0.75
    m.diffuse_color = renk
    m.use_backface_culling = True  # GLB'de tek yüzlü: three.js'te daha hızlı
    return m


def malzemeleri_ata(govde, bolgeler, kas_anahtarlari):
    me = govde.data
    me.materials.clear()
    me.materials.append(malzeme("govde", GOVDE_RENK))
    sira = {}
    for k in kas_anahtarlari:
        sira[k] = len(me.materials)
        me.materials.append(malzeme("kas_" + k, GOVDE_RENK))
    for poly, kas in zip(me.polygons, bolgeler):
        poly.material_index = sira[kas] if kas else 0
    return sira


# --------------------------------------------------------------------------- dışa aktarma

def glb_yaz(govde, iskelet, yol):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    govde.select_set(True)
    iskelet.select_set(True)
    bpy.context.view_layer.objects.active = iskelet
    bpy.ops.export_scene.gltf(
        filepath=yol,
        export_format="GLB",
        use_selection=True,
        export_skins=True,
        export_animations=False,
        export_morph=False,
        export_texcoords=False,
        export_materials="EXPORT",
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
    dunya.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    sc.world = dunya

    kam_veri = bpy.data.cameras.new("kamera")
    kam_veri.type = "ORTHO"
    kam_veri.ortho_scale = 1.95
    kam = bpy.data.objects.new("kamera", kam_veri)
    sc.collection.objects.link(kam)
    sc.camera = kam

    for ad, yon, guc in (("anahtar", (0.9, -1.2, 1.6), 3.0), ("dolgu", (-1.2, -0.4, 0.6), 1.0), ("arka", (0.3, 1.4, 1.2), 1.5)):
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


def _renk_ver(malzemeler, renk):
    for m in malzemeler:
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = renk


def _render(sc, yol):
    sc.render.filepath = yol
    bpy.ops.render.render(write_still=True)


def kontrol_gorselleri(govde, sira, kas_adlari, kas_anahtarlari, sayilar, cikis, genel_yol=None):
    from PIL import Image
    import numpy as np

    os.makedirs(os.path.join(cikis, "kaslar"), exist_ok=True)
    gecici = os.path.join(cikis, ".gecici")
    os.makedirs(gecici, exist_ok=True)
    sc, kam = _sahne_kur(govde)
    me = govde.data
    asil = [m for m in me.materials]

    # Kimlik malzemeleri: her malzeme düz, ayrı kırmızı değeri olan ışık yayan renk.
    kimlik = []
    for i, m in enumerate(asil):
        k = bpy.data.materials.new("kimlik_%d" % i)
        k.use_nodes = True
        nt = k.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = ((i + 1) * 8 / 255.0, 0, 0, 1)
        em.inputs["Strength"].default_value = 1.0
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs[0], out.inputs[0])
        kimlik.append(k)

    gri, idler, tenli = {}, {}, {}
    for ad, yon in GORUNUMLER:
        _kamera_yerlestir(kam, yon)
        for i, m in enumerate(asil):
            me.materials[i] = m
        sc.cycles.samples = 48
        sc.cycles.use_denoising = True
        sc.render.filter_size = 1.5
        sc.view_settings.view_transform = "Standard"
        _render(sc, os.path.join(gecici, ad + "_gri.png"))
        _renk_ver(asil, _lin(TENLER["ten"]))
        _render(sc, os.path.join(gecici, ad + "_ten.png"))
        _renk_ver(asil, GOVDE_RENK)
        tenli[ad] = np.asarray(Image.open(os.path.join(gecici, ad + "_ten.png")).convert("RGBA")).astype(np.float32) / 255
        for i, k in enumerate(kimlik):
            me.materials[i] = k
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.render.filter_size = 0.01
        sc.view_settings.view_transform = "Raw" if "Raw" in [e.identifier for e in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Standard"
        _render(sc, os.path.join(gecici, ad + "_id.png"))
        gri[ad] = np.asarray(Image.open(os.path.join(gecici, ad + "_gri.png")).convert("RGBA")).astype(np.float32) / 255
        idr = np.asarray(Image.open(os.path.join(gecici, ad + "_id.png")).convert("RGBA"))
        r = idr[..., 0].astype(np.int32)
        ham = sc.view_settings.view_transform == "Raw"
        beklenen = []
        for i in range(len(asil)):
            lin = (i + 1) * 8 / 255.0
            s = lin if ham else (12.92 * lin if lin <= 0.0031308 else 1.055 * lin ** (1 / 2.4) - 0.055)
            beklenen.append(round(s * 255))
        beklenen = np.array(beklenen)
        idx = np.abs(r[..., None] - beklenen[None, None, :]).argmin(-1)
        idx[idr[..., 3] < 128] = -1
        idler[ad] = idx
    for i, m in enumerate(asil):
        me.materials[i] = m
    shutil.rmtree(gecici, ignore_errors=True)

    ARKA = np.array([0.965, 0.965, 0.955])

    def birlestir(rgb, alfa):
        return rgb * alfa[..., None] + ARKA * (1 - alfa[..., None])

    def kirp(dizi, kenar=12):
        return dizi[kenar:-kenar, :]

    # 1) Geliştirme için genel bakış: her kas kendi renginde. Kontrol sayfasında yer almaz.
    paneller = []
    for ad, _ in GORUNUMLER:
        g = gri[ad]
        rgb = g[..., :3].copy()
        lum = rgb.mean(-1, keepdims=True)
        for k in kas_anahtarlari:
            renk = np.array([int(PALET[kas_anahtarlari.index(k)][j:j + 2], 16) for j in (1, 3, 5)]) / 255
            maske = idler[ad] == sira[k]
            rgb[maske] = (renk * (0.35 + 0.95 * lum))[maske]
        paneller.append(kirp(birlestir(np.clip(rgb, 0, 1), g[..., 3])))
    if genel_yol:  # yalnızca geliştirme sırasında sınırları görmek için
        genel = np.concatenate(paneller, axis=1)
        Image.fromarray((genel * 255).astype(np.uint8)).save(genel_yol, quality=86)

    # 2) Ten seçenekleri: vurgusuz figür, gri ve ten renginde.
    for ten, kaynak in (("gri", gri), ("ten", tenli)):
        paneller = [kirp(birlestir(kaynak[ad][..., :3], kaynak[ad][..., 3])) for ad, _ in GORUNUMLER]
        res = Image.fromarray((np.concatenate(paneller, axis=1) * 255).astype(np.uint8))
        res = res.resize((res.width * 2 // 3, res.height * 2 // 3), Image.LANCZOS)
        res.save(os.path.join(cikis, f"figur-{ten}.jpg"), quality=84)

    # 3) Her kas tek başına: gri figür, kas Fitlog kırmızısıyla. Ön ve arka yan yana.
    vurgu = np.array(VURGU) / 255
    for k in kas_anahtarlari:
        paneller = []
        for ad in ("on", "arka", "yan"):
            g = gri[ad]
            rgb = g[..., :3].copy()
            lum = rgb.mean(-1, keepdims=True)
            maske = idler[ad] == sira[k]
            rgb[maske] = (vurgu * (0.45 + 0.8 * lum))[maske]
            paneller.append(kirp(birlestir(np.clip(rgb, 0, 1), g[..., 3])))
        res = Image.fromarray((np.concatenate(paneller, axis=1) * 255).astype(np.uint8))
        res = res.resize((res.width // 2, res.height // 2), Image.LANCZOS)
        res.save(os.path.join(cikis, "kaslar", k + ".jpg"), quality=82)

    kontrol_sayfasi(cikis, kas_adlari, kas_anahtarlari, sayilar)


def kontrol_sayfasi(cikis, kas_adlari, kas_anahtarlari, sayilar):
    kartlar = "".join(
        f'<figure><img src="kaslar/{k}.jpg" alt="{html.escape(kas_adlari[k])}: önden, arkadan, yandan" loading="lazy">'
        f'<figcaption><b>{i + 1}. {html.escape(kas_adlari[k])}</b><span>{sayilar.get(k, 0)} yüz</span></figcaption></figure>'
        for i, k in enumerate(kas_anahtarlari)
    )
    sayfa = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fitlog 3D kontrol: kas bölgeleri</title>
<meta name="claude:search" content="Fitlog 3D figürünün kas bölgelerini kontrol sayfası. Gri bir insan figürünün önden, arkadan ve yandan görünümleri; her kartta tek bir kas kırmızıyla vurgulu. Kas haritası, anatomi kontrol listesi.">
<style>
  :root {{ color-scheme: light dark; --bg:#f6f6f4; --fg:#1c1c1c; --mut:#666; --card:#fff; --line:#ddd; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg:#141414; --fg:#eee; --mut:#aaa; --card:#1f1f1f; --line:#333; }} }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font:16px/1.5 system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); }}
  main {{ max-width: 980px; margin: 0 auto; padding: 20px 16px 48px; }}
  h1 {{ font-size: 1.4rem; margin: 0 0 4px; }}
  h2 {{ font-size: 1.1rem; margin: 28px 0 8px; }}
  p {{ margin: 0 0 10px; color: var(--mut); }}
  img {{ max-width: 100%; height: auto; display: block; border-radius: 10px; background:#f6f6f4; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }}
  figure {{ margin: 0; background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 8px; }}
  figcaption {{ display: flex; justify-content: space-between; padding: 6px 4px 0; font-size: .95rem; }}
  figcaption span {{ color: var(--mut); font-size: .85rem; }}
</style>
</head>
<body>
<main>
  <h1>Kas bölgeleri kontrolü</h1>
  <p>Fitlog'daki 24 kas grubunun 3D figürdeki yeri. Bir kasın sınırı yanlışsa kasın numarasını ve neyin yanlış olduğunu yazın. Örnek: “9 Biceps dirseğe kadar inmeli”.</p>
  <p>Figür tek renktir, kaslar yalnızca vücut şekliyle belli olur. Uygulamada yalnızca çalışan kas renk değiştirir.</p>
  <h2>Figür: gri</h2>
  <img src="figur-gri.jpg" alt="Gri figür önden, arkadan ve soldan">
  <h2>Figür: ten rengi</h2>
  <img src="figur-ten.jpg" alt="Ten rengi figür önden, arkadan ve soldan">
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
    ap.add_argument("--no-render", action="store_true", help="kontrol görsellerini üretme")
    ap.add_argument("--genel", help="geliştirme için: her kası ayrı renkte gösteren resmi bu yola yaz")
    args = ap.parse_args(argv)

    kas_anahtarlari, kas_adlari = kas_listesi()
    with open(os.path.join(HERE, "kas-bolgeleri.json"), encoding="utf-8") as f:
        tanim = json.load(f)

    mpfb_kur(os.path.abspath(args.mpfb))
    ref, ref_iskelet = figur_uret(REFERANS_BEDEN, REFERANS_EK_HEDEF)
    bolgeler = bolgeleri_hesapla(ref, ref_iskelet, tanim["kurallar"], tanim.get("duzeltmeler", {}), kas_anahtarlari)
    govde, iskelet = figur_uret(BEDEN, EK_HEDEF)
    bolgeler = bolgeleri_tasi(govde, bolgeler, kas_anahtarlari)
    sira = malzemeleri_ata(govde, bolgeler, kas_anahtarlari)

    sayilar = {k: 0 for k in kas_anahtarlari}
    for k in bolgeler:
        if k:
            sayilar[k] += 1
    print("Kas başına yüz sayısı:")
    for k in kas_anahtarlari:
        print(f"  {k:10s} {sayilar[k]:5d}  {kas_adlari[k]}")
    eksik = [k for k in kas_anahtarlari if sayilar[k] == 0]
    if eksik:
        raise SystemExit(f"Hiç yüzü olmayan kas var: {eksik}")
    print(f"Köşe: {len(govde.data.vertices)}, yüz: {len(govde.data.polygons)}, kemik: {len(iskelet.data.bones)}")

    glb = os.path.join(ROOT, "models", "fitlog-body.glb")
    glb_yaz(govde, iskelet, glb)
    print(f"GLB: {glb} ({os.path.getsize(glb) / 1e6:.2f} MB)")

    if not args.no_render:
        kontrol_gorselleri(govde, sira, kas_adlari, kas_anahtarlari, sayilar, os.path.join(ROOT, "3d-kontrol"), args.genel)
        print("Kontrol görselleri: 3d-kontrol/")


if __name__ == "__main__":
    main()
