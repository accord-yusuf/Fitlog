#!/usr/bin/env python3
"""Stüdyo figürünü three.js için dışa aktarır (tarayıcıda canlı oynar, videolar da oradan çekilir).

  models/studyo-<id>.glb       beden, şort, ekipman, iskelet ve hareket (yalnızca deforme eden veri)
  models/studyo-<id>.json      kare kare nefes, kasılma ve düzeltme ağırlıkları

Önce build.py çalışmış olmalı (models/fitlog-body.glb değil, bellekteki figür yeniden kurulur).
Kullanım: python 3d/web_aktar.py --mpfb /yol/mpfb2/src/mpfb --hareket ez-bar-skull-crusher

three.js yalnızca doğrusal deri bağlamayı (LBS) bilir; Blender'daki hacim koruma ve omuz yumuşatması yoktur.
Aradaki fark, hareketin birkaç anında ölçülüp düzeltici biçim (morph) olarak yazılır: o anlarda sonuç birebir aynıdır.
"""
import argparse
import json
import os

import bpy
import bmesh  # bpy yüklendikten sonra
import numpy as np

import build
import hareket
import studyo

FPS = 60
DUZELTME = 5  # omuz açısı boyunca eşit aralıklı düzeltme biçimi sayısı


def _dunya(ob):
    e = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = e.to_mesh()
    a = studyo._al(m, "co")
    e.to_mesh_clear()
    return a


def _lbs(ob, isk):
    """Köşe başına karışmış deri matrisi (n, 4, 4), glTF'teki gibi en güçlü 4 kemikle."""
    n = len(ob.data.vertices)
    ad = {g.index: g.name for g in ob.vertex_groups}
    pb = isk.ob.pose.bones
    M = {}
    for i, a in ad.items():
        if a in pb:
            M[i] = np.array(pb[a].matrix @ pb[a].bone.matrix_local.inverted())
    out = np.zeros((n, 4, 4))
    for v in ob.data.vertices:
        g = sorted(((q.weight, q.group) for q in v.groups if q.group in M), reverse=True)[:4]
        t = sum(w for w, _ in g) or 1
        for w, k in g:
            out[v.index] += M[k] * (w / t)
    return out


def aktar(mpfb, kimlik):
    t = hareket.tarif_oku(os.path.join(build.HERE, "tarifler", kimlik + ".json"))
    ka, _ = build.kas_listesi()
    build.mpfb_kur(os.path.abspath(mpfb))
    govde, iskelet = build.figur_uret(build.BEDEN, build.EK_HEDEF)
    build.bas_degistir(govde)
    build.dokulari_uret(govde, iskelet, 2048, ka)
    isk = build.ISKELET = hareket.Iskelet(iskelet)
    isk.ayarla(t)
    kareler, n, _ = hareket.kareler(t, FPS)
    for e in t["ekipman"]:
        hareket.ekipman_ekle(isk, e, kareler[0])
    st = build.studyo_kur(govde, ka, inceltme=1)
    build.studyo_hazirla(st, t)
    kb = st.beden.data.shape_keys.key_blocks

    # Düzeltme biçimleri: hareketi süren eklemin açısına göre dizili anlar
    aci = np.array([k[t.get("surucu", "omuz_kaldir_sol")] for k in kareler])
    tepe = int(aci.argmax())
    hedefler = np.linspace(aci[:tepe + 1].min(), aci.max(), DUZELTME)
    bas = int(aci[:tepe + 1].argmin())
    anlar = [bas + int(np.abs(aci[bas:tepe + 1] - h).argmin()) for h in hedefler]
    for ob in (st.beden, st.sort):
        if ob is st.sort:  # kalınlık ağa işlenir
            bpy.context.view_layer.objects.active = ob
            with bpy.context.temp_override(object=ob, active_object=ob):
                hareket.dinlenme(isk)
                bpy.context.view_layer.update()
                bpy.ops.object.modifier_apply(modifier="kalinlik")
            ob.shape_key_add(name="Temel")
        temel = studyo._al(ob.data, "co")
        farklar = []
        for f in anlar:
            isk.uygula(kareler[f])
            kb["nefes"].value = kb["kasilma"].value = 0
            bpy.context.view_layer.update()
            y = _dunya(ob)
            A = _lbs(ob, isk)
            x = np.linalg.solve(A[:, :3, :3], (y - A[:, :3, 3])[..., None])[..., 0]
            fark = x - temel
            fark *= np.minimum(1, 0.05 / np.maximum(np.linalg.norm(fark, axis=1), 1e-9))[:, None]
            farklar.append(fark)
            print("düzeltme", ob.name, f, "en büyük %.1f mm" % (np.linalg.norm(fark, axis=1).max() * 1000))
        for i, fark in enumerate(farklar):
            k = ob.shape_key_add(name=f"duz_{i}", from_mix=False)
            k.data.foreach_set("co", (temel + fark).astype(np.float32).ravel())
        for m in list(ob.modifiers):
            if m.type == "ARMATURE":
                m.use_deform_preserve_volume = False
            else:
                ob.modifiers.remove(m)
        vg = ob.vertex_groups.get("omuz_yumusak")
        if vg:
            ob.vertex_groups.remove(vg)
    agirlik = [[round(float(np.interp(a, hedefler, np.eye(DUZELTME)[i])), 4) for i in range(DUZELTME)] for a in aci]

    # Işıma maskeleri tek renk özniteliğinde: iç, ham ana kas maskesi (kenar çizgisi gölgelendiricide hesaplanır), hale, oluk
    me = st.beden.data
    c = np.ones((len(me.vertices), 4), np.float32)
    for i, ad in enumerate(("kas_ic", "kas_ham", "kas_hale", "oluk")):
        v = np.empty(len(me.vertices), np.float32)
        me.attributes[ad].data.foreach_get("value", v)
        c[:, i] = v
    maske = me.attributes.new("_MASKE", "FLOAT_COLOR", "POINT")
    maske.data.foreach_set("color", c.ravel())
    for a in [a.name for a in me.attributes]:
        if a.startswith("kas_") or a == "oluk":
            me.attributes.remove(me.attributes[a])
    for ob, ad in ((st.beden, "beden"), (st.sort, "sort")):
        m = bpy.data.materials.new("web_" + ad)
        ob.data.materials.clear()
        ob.data.materials.append(m)
        ob.name = ad

    # Şortun tamamen örttüğü deri silinir (kumaş kenarlarından nokta nokta görünmesin, dosya da küçülsün)
    bm = bmesh.new()
    bm.from_mesh(st.beden.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if st.ortulu[v.index]], context="VERTS")
    bm.to_mesh(st.beden.data)
    bm.free()

    # Hareket
    iskelet.animation_data_clear()
    iskelet.animation_data_create()
    bpy.context.scene.render.fps = FPS
    eylem = bpy.data.actions.new(t["id"])
    iskelet.animation_data.action = eylem
    for i in range(n + 1):
        isk.uygula(kareler[i % n])
        for pb in iskelet.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=i, group=pb.name)
        iskelet.pose.bones["pelvis"].keyframe_insert("location", frame=i, group="pelvis")
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, n
    for k in st.beden.data.shape_keys.key_blocks:
        k.value = 0
    bpy.ops.object.select_all(action="DESELECT")
    for o in [st.beden, st.sort, iskelet] + [bpy.data.objects["ekipman_" + e] for e in t["ekipman"]]:
        o.hide_render = False
        o.select_set(True)
    yol = os.path.join(build.ROOT, "models", f"studyo-{t['id']}.glb")
    bpy.ops.export_scene.gltf(
        filepath=yol, export_format="GLB", use_selection=True, export_skins=True, export_animations=True,
        export_animation_mode="ACTIVE_ACTIONS", export_force_sampling=True, export_frame_range=True,
        export_morph=True, export_morph_normal=False, export_morph_animation=False, export_attributes=True,
        export_texcoords=False, export_influence_nb=4, export_yup=True)
    with open(os.path.join(build.ROOT, "models", f"studyo-{t['id']}.json"), "w", encoding="utf-8") as f:
        json.dump({"ad": t["ad"], "fps": FPS, "kare": n, "sahne": t.get("sahne", {}), "nefes": [round(k["nefes"], 4) for k in kareler],
                   "kasilma": [round(k["kasilma"], 4) for k in kareler], "duzeltme": agirlik}, f, separators=(",", ":"))
    print("AKTARILDI", round(os.path.getsize(yol) / 1e6, 2), "MB", n, "kare")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mpfb", required=True)
    ap.add_argument("--hareket", required=True, help="tarif dosyasının adı (uzantısız)")
    a = ap.parse_args()
    aktar(a.mpfb, a.hareket)
