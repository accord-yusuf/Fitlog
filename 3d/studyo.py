"""Fitlog 3D stüdyo: hareket videolarının görünümü.

Üretilen figürü (build.py) heykel gibi pürüzsüz, mat bir manken olarak hazırlar ve stüdyoda çeker:

- Beden: ağ iki kez inceltilir; kas kabarmaları (anatomi.py'nin yükseklik haritası) yumuşatılıp gerçek
  geometri olarak işlenir. Lif çizimi yalnızca çalışan kasın içinde, ışımanın altında görünür.
- Şort: beden ağının kalça ve üst uyluk kısmından kesilir, düzleştirilir, kumaş kalınlığı verilir.
- Kas ışıması: ana kas turuncu-kırmızı, kenarı beyaz-mor parlar; yardımcı kas oranına göre daha soluk.
  Şiddet tarifteki "kasilma" eğrisini izler, kas aynı anda hafifçe kabarır.
- Sahne: koyu fon, yumuşak ana ışık, iki yandan soğuk kenar ışığı.
"""
import math

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

KOLEKSIYON = "studyo"


def _yumusat(L, v, kez, olcek=1.0):
    for _ in range(max(1, round(kez * olcek))):
        v = 0.5 * v + 0.5 * (L @ v)
    return v


def _komsuluk(me):
    """Köşelerin komşu ortalaması (satırları 1'e toplanan seyrek matris)."""
    from scipy import sparse
    e = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", e)
    e = e.reshape(-1, 2)
    n = len(me.vertices)
    A = sparse.coo_matrix((np.ones(len(e) * 2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (n, n)).tocsr()
    return sparse.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A


def _al(me, alan, boy=3):
    a = np.empty(len(me.vertices) * boy, np.float64)
    me.vertices.foreach_get(alan, a)
    return a.reshape(-1, boy)


def _nitelik(me, ad, v):
    a = me.attributes.get(ad) or me.attributes.new(ad, "FLOAT", "POINT")
    a.data.foreach_set("value", v.astype(np.float32))


def _agirlik(ob, *adlar):
    """Köşe başına verilen kemik gruplarının toplam ağırlığı."""
    idx = {ob.vertex_groups[a].index for a in adlar if a in ob.vertex_groups}
    return np.array([sum(g.weight for g in v.groups if g.group in idx) for v in ob.data.vertices])


def _y(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Studyo:
    hedef = (0, 0, 0.92)  # kameranın baktığı yer

    def __init__(self, govde, iskelet, yukseklik, grup, kas_anahtarlari, renk_yolu, inceltme=2):
        """yukseklik, grup: N x N haritalar (boş pikselleri doldurulmuş)."""
        self.iskelet = iskelet
        self.kaslar = kas_anahtarlari
        self.olcek = 4 ** (inceltme - 2)  # yumuşatma turu, ağ sıklığının karesiyle orantılı
        self.renk_yolu = renk_yolu
        self.kol = bpy.data.collections.new(KOLEKSIYON)
        bpy.context.scene.collection.children.link(self.kol)
        self._beden(govde, yukseklik, grup, inceltme)
        self._sort()
        self._malzemeler()
        self._sahne()

    # ----------------------------------------------------------------- beden

    def _beden(self, govde, yukseklik, grup, inceltme):
        ob = govde.copy()
        ob.data = govde.data.copy()
        ob.name = ob.data.name = "StudyoBeden"
        ob.hide_render = False
        self.kol.objects.link(ob)
        ob.modifiers.clear()
        m = ob.modifiers.new("ince", "SUBSURF")
        m.levels = m.render_levels = inceltme
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        ob.modifiers.clear()
        ob.data = me
        self.beden = ob
        L = self.L = _komsuluk(me)

        # Her köşenin doku pikseli
        uv = np.empty(len(me.loops) * 2)
        me.uv_layers.active.data.foreach_get("uv", uv)
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        kuv = np.zeros((len(me.vertices), 2))
        kuv[lv] = uv.reshape(-1, 2)
        N = yukseklik.shape[0]
        ix = np.clip((kuv[:, 0] * N).astype(int), 0, N - 1)
        iy = np.clip(((1 - kuv[:, 1]) * N).astype(int), 0, N - 1)

        # Kas kabarmaları: yumuşatılmış gerçek geometri. Oluklar yumuşak kalır, çizgi olmaz.
        h = yukseklik[iy, ix].astype(np.float64)
        h1 = _yumusat(L, h, 5, self.olcek)
        h2 = _yumusat(L, h1, 60, self.olcek)
        co, nr = _al(me, "co"), _al(me, "normal")
        # Boyunda kabarma azaltılır: ince boyun kasları orada kırışık gibi görünür
        guc = 1.9 * (1 - 0.75 * _y(co[:, 2], 1.40, 1.46))
        # Dirsek çevresinde de: bükülünce oluklar kırışığa döner
        kemik = self.iskelet.data.bones
        uz = np.min([np.linalg.norm(co - np.array(kemik["lowerarm" + e].head_local), axis=1) for e in ("_l", "_r")], axis=0)
        self.dirsek = 1 - _y(uz, 0.09, 0.21)
        guc = guc * (1 - 0.7 * self.dirsek)
        h1 = h1 + (_yumusat(L, h1, 24, self.olcek) - h1) * self.dirsek
        co = co + nr * ((h1 - h2) * guc)[:, None]
        me.vertices.foreach_set("co", co.ravel())
        _nitelik(me, "oluk", np.clip((h2 - h1) / 0.0012, 0, 1) * (1 - 0.8 * self.dirsek))
        self.grup_kose = grup[iy, ix]
        me.update()
        for p in me.polygons:
            p.use_smooth = True

        self._armatur(ob)
        # Kalkmış kolda omuz ve koltuk altı, bükülen kolda dirsek derisini yumuşatır (dinlenmedeki ayrıntı korunur)
        w = _agirlik(ob, "clavicle_l", "clavicle_r", "upperarm_l", "upperarm_r")
        vg = ob.vertex_groups.new(name="omuz_yumusak")
        w = _yumusat(L, np.minimum(w * 1.6, 1) * (np.abs(_al(me, "co")[:, 0]) > 0.05), 25, self.olcek)
        w = np.maximum(w, self.dirsek)
        for i in np.nonzero(w > 0.01)[0]:
            vg.add([int(i)], float(w[i]), "REPLACE")
        m = ob.modifiers.new("omuz", "CORRECTIVE_SMOOTH")
        m.factor, m.iterations, m.rest_source, m.vertex_group = 0.5, max(1, round(40 * self.olcek)), "BIND", vg.name
        bpy.context.view_layer.objects.active = ob
        for pb in self.iskelet.pose.bones:
            pb.rotation_quaternion, pb.location = (1, 0, 0, 0), (0, 0, 0)
        bpy.context.view_layer.update()
        with bpy.context.temp_override(object=ob, active_object=ob):
            bpy.ops.object.correctivesmooth_bind(modifier="omuz")
        print("omuz yumuşatma bağlandı:", m.is_bind)
        ob.shape_key_add(name="Temel")
        self.co = _al(me, "co")
        self.nr = _al(me, "normal")
        # Nefes: göğüs kafesi öne ve yana açılır
        z = self.co[:, 2]
        g = _agirlik(ob, "spine_02", "spine_03", "clavicle_l", "clavicle_r")
        w = _yumusat(L, g * _y(z, 1.05, 1.22) * (1 - _y(z, 1.36, 1.46)), 20, self.olcek)
        yon = self.nr * np.array([0.8, 1.0, 0.25])
        self._sekil("nefes", self.co + yon * (w * 0.0075)[:, None])

    def _armatur(self, ob):
        ob.parent = self.iskelet
        m = ob.modifiers.new("iskelet", "ARMATURE")
        m.object = self.iskelet
        m.use_deform_preserve_volume = True  # omuz ve dirsekte hacim korunur
        return m

    def _sekil(self, ad, co):
        k = self.beden.data.shape_keys
        kb = k.key_blocks.get(ad) if k else None
        kb = kb or self.beden.shape_key_add(name=ad, from_mix=False)
        kb.data.foreach_set("co", co.astype(np.float32).ravel())
        return kb

    # ----------------------------------------------------------------- şort

    def _sort(self):
        b = self.beden
        govde_w = _agirlik(b, "pelvis", "spine_01", "thigh_l", "thigh_r", "spine_02")
        kalca = self.iskelet.data.bones["thigh_l"].head_local
        diz = self.iskelet.data.bones["calf_l"].head_local
        bel = kalca.z + 0.115
        paca = kalca.z + (diz.z - kalca.z) * 0.50

        me = bpy.data.meshes.new("StudyoSort")
        bm = bmesh.new()
        bm.from_mesh(b.data)
        dl = bm.verts.layers.deform.active
        bm.verts.ensure_lookup_table()
        for ly in list(bm.verts.layers.shape.values()):
            bm.verts.layers.shape.remove(ly)
        z = self.co[:, 2]
        sec = (govde_w > 0.6) & (z > paca - 0.05) & (z < bel + 0.05)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not sec[v.index]], context="VERTS")
        # Bel ve paça: temiz düzlem kesikleri. Bel arkada biraz yüksek, paça dışta biraz yüksek.
        def kes(nokta, normal, kosul=None):
            geom = [g for g in list(bm.verts) + list(bm.edges) + list(bm.faces)
                    if kosul is None or all(kosul(v) for v in ([g] if isinstance(g, bmesh.types.BMVert) else g.verts))]
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=nokta, plane_no=normal, clear_outer=True, dist=1e-6)
        kes((0, 0, bel), Vector((0, -0.10, 1)))
        for s in (1, -1):
            kes((s * kalca.x, 0, paca), Vector((-s * 0.16, 0, -1)), lambda v, s=s: v.co.x * s > -1e-5)
        bm.to_mesh(me)
        bm.free()
        for i in reversed(range(len(me.materials))):
            me.materials.pop(index=i)
        ob = bpy.data.objects.new("StudyoSort", me)
        self.kol.objects.link(ob)
        for vg in b.vertex_groups:  # sıra bedenle aynı: ağırlıklar grup numarasıyla taşınır
            ob.vertex_groups.new(name=vg.name)

        # Kumaş: beden ayrıntısını örten yumuşatma, sonra bedenin dışına taşıma ve paçaya doğru bolluk
        L = _komsuluk(me)
        co0 = _al(me, "co")
        kenar = np.zeros(len(me.vertices), bool)
        say = {}
        for p in me.polygons:
            for k in p.edge_keys:
                say[k] = say.get(k, 0) + 1
        for (i, j), n in say.items():
            if n == 1:
                kenar[i] = kenar[j] = True
        co = co0.copy()
        for _ in range(max(1, round(90 * self.olcek))):
            yeni = 0.5 * co + 0.5 * (L @ co)
            yeni[kenar, 2] = co0[kenar, 2]
            yeni[kenar, :2] = co0[kenar, :2]
            co = yeni
        me.vertices.foreach_set("co", co.ravel())
        me.update()
        nr = _al(me, "normal")
        # Yumuşatma içeri çöktüyse bedenin yüzeyine geri it
        ic = np.maximum(((co0 - co) * nr).sum(1), 0)
        ic = _yumusat(L, ic, 60, self.olcek)  # ayrıntıyı değil, yalnızca hacmi geri verir
        asagi = _y(-co[:, 2], -(kalca.z - 0.02), -paca)
        kiv = 0.0012 * np.sin(co[:, 2] * 95 + 5 * np.sin(co[:, 0] * 21) + 4 * np.sin(co[:, 1] * 17)) * (0.3 + 0.7 * asagi)
        co = co + nr * (ic + 0.0055 + 0.0055 * asagi + kiv)[:, None]
        me.vertices.foreach_set("co", co.ravel())
        for p in me.polygons:
            p.use_smooth = True
        self._armatur(ob)
        k = ob.modifiers.new("kalinlik", "SOLIDIFY")
        k.thickness = 0.003
        k.offset = -1
        self.sort = ob

        # Şortun altında kalan deri içeri çekilir ki hareket ederken kumaştan taşmasın
        bz, by, bx = self.co[:, 2], self.co[:, 1], np.abs(self.co[:, 0])
        ust = bel + 0.10 * by - bz
        alt = bz - (paca - 0.16 * (bx - kalca.x))
        w = (govde_w > 0.6) * _y(ust, 0.008, 0.03) * _y(alt, 0.008, 0.03)
        w = _yumusat(self.L, w, 2, self.olcek)
        self.ortulu = w > 0.97  # şortun tamamen örttüğü deri
        icerde = self.co - self.nr * (w * 0.014)[:, None]
        fark = icerde - self.co
        me = self.beden.data
        for kb in me.shape_keys.key_blocks:
            a = np.empty(len(me.vertices) * 3)
            kb.data.foreach_get("co", a)
            kb.data.foreach_set("co", (a.reshape(-1, 3) + fark).ravel())
        me.vertices.foreach_set("co", icerde.ravel())
        self.co = icerde

    # ----------------------------------------------------------------- malzeme

    def _malzemeler(self):
        m = bpy.data.materials.new("studyo_beden")
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        yeni = nt.nodes.new
        bag = nt.links.new

        def nit(ad):
            n = yeni("ShaderNodeAttribute")
            n.attribute_name = ad
            return n.outputs["Fac"]

        def hes(tur, a, c, kirp=False):
            n = yeni("ShaderNodeMath")
            n.operation = tur
            n.use_clamp = kirp
            for i, x in enumerate((a, c)):
                if isinstance(x, (int, float)):
                    n.inputs[i].default_value = x
                else:
                    bag(x, n.inputs[i])
            return n.outputs[0]

        def karis(f, a, c):
            n = yeni("ShaderNodeMix")
            n.data_type = "RGBA"
            g = [i for i in n.inputs if i.type == "RGBA"]
            fg = [i for i in n.inputs if i.type == "VALUE"][0]
            for h, x in ((fg, f), (g[0], a), (g[1], c)):
                if isinstance(x, (tuple, int, float)):
                    h.default_value = x
                else:
                    bag(x, h)
            return [o for o in n.outputs if o.type == "RGBA"][0]

        self.siddet = yeni("ShaderNodeValue")
        s = self.siddet.outputs[0]
        ic, kenar, hale = nit("kas_ic"), nit("kas_kenar"), nit("kas_hale")
        deri = karis(hes("MULTIPLY", nit("oluk"), 0.6), (0.50, 0.525, 0.56, 1), (0.22, 0.24, 0.28, 1))
        # Çalışan kasın içinde lifler: dokunun koyu-açık çizgileri
        tx = yeni("ShaderNodeTexImage")
        tx.image = bpy.data.images.load(self.renk_yolu, check_existing=True)
        lif = yeni("ShaderNodeMapRange")
        bag(tx.outputs["Color"], lif.inputs["Value"])
        lif.inputs["From Min"].default_value, lif.inputs["From Max"].default_value = 0.12, 0.50
        sicak = karis(lif.outputs["Result"], (0.42, 0.012, 0.03, 1), (1.0, 0.13, 0.035, 1))
        ic_s = hes("MULTIPLY", ic, hes("ADD", hes("MULTIPLY", s, 0.65), 0.35))
        bag(karis(hes("MULTIPLY", ic_s, 0.92), deri, sicak), b.inputs["Base Color"])
        # Işıma: iç turuncu-kırmızı, kenar beyaz-mor, dışarı doğru sönen mor hale
        ic_e = hes("MULTIPLY", hes("MULTIPLY", ic, s), 0.55)
        kn_e = hes("MULTIPLY", kenar, hes("ADD", hes("MULTIPLY", s, 1.5), 0.35))
        hl_e = hes("MULTIPLY", hale, hes("MULTIPLY", s, 0.35))
        sd = None
        for renk, guc in ((sicak, ic_e), ((1.0, 0.42, 0.95, 1), kn_e), ((0.30, 0.12, 1.0, 1), hl_e)):
            e = yeni("ShaderNodeEmission")
            if isinstance(renk, tuple):
                e.inputs["Color"].default_value = renk
            else:
                bag(renk, e.inputs["Color"])
            bag(guc, e.inputs["Strength"])
            if sd is None:
                sd = e.outputs[0]
            else:
                t = yeni("ShaderNodeAddShader")
                bag(sd, t.inputs[0])
                bag(e.outputs[0], t.inputs[1])
                sd = t.outputs[0]
        t = yeni("ShaderNodeAddShader")
        bag(b.outputs[0], t.inputs[0])
        bag(sd, t.inputs[1])
        bag(t.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
        b.inputs["Roughness"].default_value = 0.42
        b.inputs["Specular IOR Level"].default_value = 0.42
        self.beden.data.materials.clear()
        self.beden.data.materials.append(m)

        k = bpy.data.materials.new("studyo_sort")
        k.use_nodes = True
        nt = k.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (0.010, 0.010, 0.012, 1)
        b.inputs["Roughness"].default_value = 0.72
        b.inputs["Sheen Weight"].default_value = 0.25
        b.inputs["Sheen Roughness"].default_value = 0.4
        g = nt.nodes.new("ShaderNodeTexNoise")
        g.inputs["Scale"].default_value = 26
        g.inputs["Detail"].default_value = 3
        tk = nt.nodes.new("ShaderNodeTexCoord")
        bm = nt.nodes.new("ShaderNodeBump")
        bm.inputs["Strength"].default_value = 0.22
        bm.inputs["Distance"].default_value = 0.01
        nt.links.new(tk.outputs["UV"], g.inputs["Vector"])
        nt.links.new(g.outputs["Fac"], bm.inputs["Height"])
        nt.links.new(bm.outputs["Normal"], b.inputs["Normal"])
        self.sort.data.materials.append(k)

    def kas_ayarla(self, oranlar):
        """Çalışan kasları seçer. oranlar: {'delt_s': 1.0, ...}. Ana kas (en yüksek oran) kenar ışığı alır."""
        me, L = self.beden.data, self.L
        en = max(oranlar.values(), default=0)
        ic = np.zeros(len(me.vertices))
        kenar, hale, sis, ham = ic.copy(), ic.copy(), ic.copy(), ic.copy()
        for k, o in oranlar.items():
            if o <= 0:
                continue
            m = _yumusat(L, (self.grup_kose == self.kaslar.index(k) + 1).astype(float), 22, self.olcek)
            govde = _y(m, 0.42, 0.72)
            ana = o >= 0.65 * en
            ic = np.maximum(ic, govde * (1.0 if ana else 0.55 * o / en + 0.12))
            sis += _yumusat(L, m, 25, self.olcek) * o
            if ana:
                ham = np.maximum(ham, m)
                kenar = np.maximum(kenar, np.exp(-((m - 0.42) / 0.17) ** 2))
                hale = np.maximum(hale, _yumusat(L, m, 45, self.olcek) * (1 - govde))
        # Uçları beyazlatan kenar, kasın bitişinde en parlak
        for ad, v in (("kas_ic", ic), ("kas_kenar", kenar), ("kas_hale", hale), ("kas_ham", ham)):
            _nitelik(me, ad, np.clip(v, 0, 1))
        # Yön ve miktar yumuşatılır: güçlü kabarmada oluklar birbirine geçmesin
        sis = np.clip(sis, 0, 1) * (1 - 0.6 * self.dirsek)
        sekil = self.nr * (sis * 0.0025)[:, None]
        self._sekil("kasilma", self.co + np.column_stack([_yumusat(L, sekil[:, i], 40, self.olcek) for i in range(3)]))
        me.update()

    # ----------------------------------------------------------------- sahne

    def _sahne(self):
        kol = self.kol
        w = bpy.data.worlds.new("studyo")
        w.use_nodes = True
        w.node_tree.nodes["Background"].inputs[0].default_value = (0.055, 0.062, 0.078, 1)
        w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
        self.dunya = w

        def duz(ad, renk, puruz):
            m = bpy.data.materials.new(ad)
            m.use_nodes = True
            b = m.node_tree.nodes["Principled BSDF"]
            b.inputs["Base Color"].default_value = renk
            b.inputs["Roughness"].default_value = puruz
            return m
        # Zemin ve onunla birleşen fon: figürün çevresinde dönel simetrik, her açıdan aynı görünür
        bm = bmesh.new()
        profil = [(0, 0), (1.5, 0), (3.6, 0)]
        profil += [(3.6 + 1.6 * math.sin(t), 1.6 - 1.6 * math.cos(t)) for t in np.linspace(0.1, math.pi / 2, 12)] + [(5.2, 7)]
        n = 96
        halka = [[bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z)) for i in range(n)]
                 for r, z in profil[1:]]
        bm.faces.new(halka[0])  # normaller içe ve yukarı bakar
        for a, b in zip(halka, halka[1:]):
            for i in range(n):
                bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]))
        me = bpy.data.meshes.new("fon")
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(duz("fon", (0.040, 0.044, 0.054, 1), 0.62))
        self.fon = bpy.data.objects.new("fon", me)
        kol.objects.link(self.fon)
        self.fon.visible_shadow = False
        # Mat: ince, köşesi yuvarlatılmış siyah kauçuk
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation((0, 0, -0.006)) @ Matrix.Diagonal((1.9, 1.5, 0.012, 1)))
        me = bpy.data.meshes.new("mat")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(duz("mat", (0.022, 0.024, 0.029, 1), 0.7))
        self.mat = bpy.data.objects.new("mat", me)
        kol.objects.link(self.mat)
        pah = self.mat.modifiers.new("pah", "BEVEL")
        pah.width, pah.segments = 0.004, 3
        self.fon.location.z = -0.012

        self.isiklar = bpy.data.objects.new("isiklar", None)  # kamerayla birlikte döner
        kol.objects.link(self.isiklar)
        hedef = Vector((0, 0, 1.0))
        for ad, yer, boy, guc, renk in (
            ("ana", (-1.6, -2.4, 3.0), 1.3, 62, (1.0, 0.985, 0.96)),
            ("dolgu", (2.4, -2.2, 1.5), 2.0, 9, (0.80, 0.88, 1.0)),
            ("kenar_sol", (-2.3, 1.9, 2.3), 1.0, 85, (0.66, 0.78, 1.0)),
            ("kenar_sag", (2.4, 1.7, 2.1), 1.0, 95, (0.70, 0.72, 1.0)),
            ("tepe", (0, 0.3, 3.7), 1.4, 24, (0.92, 0.95, 1.0)),
        ):
            l = bpy.data.lights.new(ad, "AREA")
            l.shape, l.size, l.energy, l.color = "DISK", boy, guc, renk
            o = bpy.data.objects.new(ad, l)
            o.location = yer
            o.rotation_euler = (Vector(yer) - hedef).to_track_quat("Z", "Y").to_euler()
            o.parent = self.isiklar
            o.visible_camera = False
            kol.objects.link(o)
        kv = bpy.data.cameras.new("studyo_kamera")
        kv.lens = 62
        self.kamera = bpy.data.objects.new("studyo_kamera", kv)
        kol.objects.link(self.kamera)

    def yonelt(self, yon, uzaklik=3.7, hedef=None):
        """yon: kameradan figüre. Işık düzeni kamerayla birlikte döner, her açı aynı kalitede aydınlanır."""
        yon = Vector(yon).normalized()
        hedef = hedef or self.hedef
        self.kamera.location = Vector(hedef) - yon * uzaklik
        self.kamera.rotation_euler = (-yon).to_track_quat("Z", "Y").to_euler()
        self.isiklar.rotation_euler = (0, 0, math.atan2(-yon.x, yon.y))

    def ac(self, genislik, yukseklik, ornek=32):
        """Sahne ayarları. Render sırasında yalnızca stüdyo nesneleri ve seçili ekipman görünür."""
        sc = bpy.context.scene
        sc.world = self.dunya
        sc.camera = self.kamera
        r, c = sc.render, sc.cycles
        r.engine = "CYCLES"
        c.device = "CPU"
        c.samples = ornek
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.03
        c.use_denoising = True
        c.denoiser = "OPENIMAGEDENOISE"
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 2, 1, 1, 0
        c.caustics_reflective = c.caustics_refractive = False
        r.use_persistent_data = True
        r.film_transparent = False
        r.filter_size = 1.5
        r.resolution_x, r.resolution_y, r.resolution_percentage = genislik, yukseklik, 100
        r.image_settings.file_format = "PNG"
        r.image_settings.color_mode = "RGB"
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "None"
        sc.view_settings.exposure = 0.0

    def poz(self, isk, a):
        isk.uygula(a)
        kb = self.beden.data.shape_keys.key_blocks
        kb["nefes"].value = a.get("nefes", 0)
        kb["kasilma"].value = a.get("kasilma", 0)
        self.siddet.outputs[0].default_value = a.get("kasilma", 1)
        bpy.context.view_layer.update()

    def cek(self, yol):
        bpy.context.scene.render.filepath = yol
        bpy.ops.render.render(write_still=True)
        parilti(yol)


def parilti(yol):
    """Işıyan kasın çevresine yumuşak mercek parıltısı ekler (yalnızca doygun kırmızı-mor bölgelerden)."""
    from PIL import Image
    from scipy.ndimage import gaussian_filter
    a = np.asarray(Image.open(yol).convert("RGB")).astype(np.float32) / 255
    doy = a.max(-1) - a.min(-1)
    m = np.clip((doy - 0.22) / 0.35, 0, 1)[..., None]
    b = a.shape[0] / 1080
    p = a * m
    hale = sum(g * gaussian_filter(p, (s * b, s * b, 0)) for s, g in ((5, 0.30), (18, 0.28)))
    a = 1 - (1 - a) * (1 - np.clip(hale, 0, 1))
    Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(yol)
