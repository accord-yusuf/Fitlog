#!/usr/bin/env python3
"""Fitlog 3D figür üretici.

Blender'ı ekransız çalıştırır (PyPI'daki `bpy` paketi), MakeHuman/MPFB ile gri bir
insan figürü üretir, Fitlog'daki 24 kas grubunu yüzeye bölge olarak boyar ve
şunları yazar:

  models/fitlog-body.glb        model + iskelet + her kas için ayrı malzeme
  3d-kontrol/index.html         telefondan bakılacak kontrol sayfası
  3d-kontrol/kaslar/<kas>.jpg   her kas tek başına, uygulamadaki gibi vurgulu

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
BEDEN = {"gender": 1.0, "age": 0.5, "muscle": 0.85, "weight": 0.45, "height": 0.5, "proportions": 0.5}
RIG = "game_engine"  # 53 kemik, parmaklar dahil, oyun motorlarına uygun sade iskelet

GOVDE_RENK = (0.42, 0.42, 0.42, 1.0)  # doğrusal renk; ekranda orta gri
GOZ_RENK = (0.08, 0.08, 0.08, 1.0)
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

def figur_uret():
    HS = mpfb("services.humanservice", "HumanService")
    HOP = mpfb("entities.objectproperties", "HumanObjectProperties")
    TS = mpfb("services.targetservice", "TargetService")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    govde = HS.create_human()
    for k, v in BEDEN.items():
        HOP.set_value(k, v, entity_reference=govde)
    TS.reapply_macro_details(govde)
    iskelet = HS.add_builtin_rig(govde, RIG)
    TS.bake_targets(govde)

    # Yardımcı geometriyi (saç, giysi, diş, eklem küpleri) sil. Gövde ve göz kalır.
    tut = {"body", "helper-l-eye", "helper-r-eye"}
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

    # Gözlerin ağırlığı yoksa kafaya bağla.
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
    return m


def malzemeleri_ata(govde, bolgeler, kas_anahtarlari):
    me = govde.data
    me.materials.clear()
    me.materials.append(malzeme("govde", GOVDE_RENK))
    me.materials.append(malzeme("goz", GOZ_RENK))
    sira = {}
    for k in kas_anahtarlari:
        sira[k] = len(me.materials)
        me.materials.append(malzeme("kas_" + k, GOVDE_RENK))
    for poly, kas in zip(me.polygons, bolgeler):
        poly.material_index = sira[kas] if kas else 0
    # Gözler: z yüksekliği kafada, öne bakan küçük kapalı parçalar. Gövdeden ayrık adacıkları bul.
    _gozleri_isaretle(govde)
    return sira


def _gozleri_isaretle(govde):
    bm = bmesh.new()
    bm.from_mesh(govde.data)
    bm.faces.ensure_lookup_table()
    gorulen = set()
    adalar = []
    for f in bm.faces:
        if f.index in gorulen:
            continue
        yigin, ada = [f], []
        gorulen.add(f.index)
        while yigin:
            g = yigin.pop()
            ada.append(g.index)
            for e in g.edges:
                for n in e.link_faces:
                    if n.index not in gorulen:
                        gorulen.add(n.index)
                        yigin.append(n)
        adalar.append(ada)
    bm.free()
    adalar.sort(key=len, reverse=True)
    for ada in adalar[1:]:  # en büyük ada gövdedir
        for i in ada:
            govde.data.polygons[i].material_index = 1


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

    gri, idler = {}, {}
    for ad, yon in GORUNUMLER:
        _kamera_yerlestir(kam, yon)
        for i, m in enumerate(asil):
            me.materials[i] = m
        sc.cycles.samples = 48
        sc.cycles.use_denoising = True
        sc.render.filter_size = 1.5
        sc.view_settings.view_transform = "Standard"
        _render(sc, os.path.join(gecici, ad + "_gri.png"))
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

    # 2) Her kas tek başına: gri figür, kas Fitlog kırmızısıyla. Ön ve arka yan yana.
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
  <p>Figür tek renk griydir, kaslar yalnızca vücut şekliyle belli olur. Uygulamada yalnızca çalışan kas renk değiştirir.</p>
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
    govde, iskelet = figur_uret()
    bolgeler = bolgeleri_hesapla(govde, iskelet, tanim["kurallar"], tanim.get("duzeltmeler", {}), kas_anahtarlari)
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
