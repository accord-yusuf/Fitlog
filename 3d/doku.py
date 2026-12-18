"""Fitlog 3D doku altyapısı.

- UV düzeni: yeni manken başına küresel izdüşümle UV verir, adaları yeniden yerleştirir
  (gövdeye daha çok alan, el/ayak/başa daha az).
- Doku pikseli geometrisi: her doku pikselinin vücuttaki 3D konumu, normali ve yüzey türevleri.
- Normal haritası: yükseklik haritasından teğet uzayı normal haritası.
- Dolgu: ada dışındaki pikselleri en yakın ada rengiyle doldurur (mipmap sızmasını önler).

Dokunun kendisi (kas çizimi) anatomi.py'dedir. Bu dosya yalnızca altyapıdır.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector


# --------------------------------------------------------------------------- UV

def _adalar(bm, uv):
    """UV adalarını bulur: aynı kenarı paylaşan ve kenarın iki ucunda UV'si aynı olan yüzler bir adadır."""
    ebeveyn = list(range(len(bm.faces)))

    def bul(i):
        while ebeveyn[i] != i:
            ebeveyn[i] = ebeveyn[ebeveyn[i]]
            i = ebeveyn[i]
        return i

    def uv_at(f, v):
        for lp in f.loops:
            if lp.vert is v:
                return lp[uv].uv
        return None

    for e in bm.edges:
        if len(e.link_faces) != 2:
            continue
        f1, f2 = e.link_faces
        ayni = all((uv_at(f1, v) - uv_at(f2, v)).length < 1e-5 for v in e.verts)
        if ayni:
            a, b = bul(f1.index), bul(f2.index)
            if a != b:
                ebeveyn[a] = b
    gruplar = {}
    for f in bm.faces:
        gruplar.setdefault(bul(f.index), []).append(f)
    return list(gruplar.values())


def kure_uv(yuzler, uv, c):
    """Yüzlere c merkezli küresel izdüşümle UV verir: u = yatay açı (arka orta dikiş), v = yükseklik açısı."""
    for f in yuzler:
        uvs = []
        for lp in f.loops:
            d = lp.vert.co - c
            th = math.atan2(d.x, -d.y)  # 0 = ön
            ph = math.asin(max(-1.0, min(1.0, d.z / max(d.length, 1e-9))))
            uvs.append([th / (2 * math.pi) + 0.5, ph / math.pi + 0.5])
        us = [q[0] for q in uvs]
        if max(us) - min(us) > 0.5:  # arka dikişi kesen yüz: küçük u'ları bir tur kaydır
            for q in uvs:
                if q[0] < 0.5:
                    q[0] += 1.0
        tepe = [i for i, lp in enumerate(f.loops) if (lp.vert.co - c).normalized().z > 0.999]
        if tepe:  # kutup: diğer köşelerin u ortalaması
            digerleri = [q[0] for i, q in enumerate(uvs) if i not in tepe]
            for i in tepe:
                uvs[i][0] = sum(digerleri) / len(digerleri)
        for lp, q in zip(f.loops, uvs):
            lp[uv].uv = q


def uv_duzenle(govde, kenar=0.008):
    """Yeni başa UV verir ve adaları yeniden yerleştirir.

    Düzen (0..1 UV karesi): solda büyük gövde adası; sağda dar bir sütunda baş, iki el, iki ayak.
    """
    me = govde.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    uv = bm.loops.layers.uv.active
    isaret = bm.faces.layers.int.get("yeni_bas")
    c = Vector(govde["bas_merkez"])

    # 1) Yeni baş: küresel izdüşüm.
    bas_yuzleri = [f for f in bm.faces if isaret is not None and f[isaret] == 1]
    kure_uv(bas_yuzleri, uv, c)

    # 2) Adaları bul ve sınıflandır.
    adalar = _adalar(bm, uv)
    bas_kume = set(bas_yuzleri)

    def kutu(yuzler):
        us = [lp[uv].uv.x for f in yuzler for lp in f.loops]
        vs = [lp[uv].uv.y for f in yuzler for lp in f.loops]
        return min(us), min(vs), max(us), max(vs)

    def alan3(yuzler):
        return sum(f.calc_area() for f in yuzler)

    def merkez(a):
        n = sum(len(f.verts) for f in a)
        return sum((v.co for f in a for v in f.verts), Vector()) / n

    bas_adalar = [a for a in adalar if a[0] in bas_kume]
    diger = sorted([a for a in adalar if a[0] not in bas_kume], key=alan3, reverse=True)
    govde_ada = diger[0]
    kucukler = diger[1:]
    # Ensede eski baş adasından kalan küçük parçalar: başla aynı izdüşüme al, baş grubuna kat.
    for a in [a for a in kucukler if merkez(a).z > 1.3]:
        kure_uv(a, uv, c)
        bas_adalar.append(a)
    kucukler = [a for a in kucukler if merkez(a).z <= 1.3]
    # El ve ayak: yüksekliğe göre (ayak aşağıda). Sol (+x) önce.
    eller = sorted([a for a in kucukler if merkez(a).z > 0.4], key=lambda a: -merkez(a).x)
    ayaklar = sorted([a for a in kucukler if merkez(a).z <= 0.4], key=lambda a: -merkez(a).x)
    if len(eller) != 2 or len(ayaklar) != 2 or len(kucukler) != 4:
        raise SystemExit(f"uv_duzenle: beklenmeyen ada sayısı (el {len(eller)}, ayak {len(ayaklar)}, küçük {len(kucukler)})")
    bas_ada = [f for a in bas_adalar for f in a]

    def yerlestir(yuzler, x0, y0, x1, y1):
        """Adayı (oranını koruyarak) verilen dikdörtgenin içine sığdırır ve ortalar."""
        a0, b0, a1, b1 = kutu(yuzler)
        k = min((x1 - x0) / (a1 - a0), (y1 - y0) / (b1 - b0))
        ox = x0 + ((x1 - x0) - (a1 - a0) * k) / 2
        oy = y0 + ((y1 - y0) - (b1 - b0) * k) / 2
        goruldu = set()
        for f in yuzler:
            for lp in f.loops:
                if lp.index in goruldu:
                    continue
                goruldu.add(lp.index)
                q = lp[uv].uv
                lp[uv].uv = (ox + (q.x - a0) * k, oy + (q.y - b0) * k)
        return k

    # Gövde: sol tarafta, yüksekliğin tamamı.
    a0, b0, a1, b1 = kutu(govde_ada)
    yuk = 1 - 2 * kenar
    gen = (a1 - a0) / (b1 - b0) * yuk
    yerlestir(govde_ada, kenar, kenar, kenar + gen, 1 - kenar)
    govde["govde_u_max"] = kenar + gen  # bunun sağındaki adalar: baş, eller, ayaklar
    # Sağ sütun: baş, sol el, sağ el, sol ayak, sağ ayak (yukarıdan aşağı).
    x0, x1 = kenar * 2 + gen, 1 - kenar
    parcalar = [bas_ada, eller[0], eller[1], ayaklar[0], ayaklar[1]]
    oranlar = [1.3, 1.0, 1.0, 0.9, 0.9]
    toplam = sum(oranlar)
    y = 1 - kenar
    for parca, o in zip(parcalar, oranlar):
        h = (1 - 2 * kenar - kenar * (len(parcalar) - 1)) * o / toplam
        yerlestir(parca, x0, y - h, x1, y)
        y -= h + kenar
    bm.to_mesh(me)
    bm.free()


# --------------------------------------------------------------------------- doku pikselleri

class Pikseller:
    """Her doku pikselinin vücuttaki yeri. Dizi boyutu N x N; boş piksellerde ucgen = -1."""

    def __init__(self, govde, N):
        me = govde.data
        me.calc_loop_triangles()
        lt = me.loop_triangles
        T = len(lt)
        self.N = N
        tri_loops = np.empty(T * 3, np.int64)
        lt.foreach_get("loops", tri_loops)
        tri_loops = tri_loops.reshape(T, 3)
        tri_verts = np.empty(T * 3, np.int64)
        lt.foreach_get("vertices", tri_verts)
        self.tri_verts = tri_verts.reshape(T, 3)
        tri_poly = np.empty(T, np.int64)
        lt.foreach_get("polygon_index", tri_poly)
        self.tri_poly = tri_poly
        uvd = np.empty(len(me.loops) * 2, np.float64)
        me.uv_layers.active.data.foreach_get("uv", uvd)
        uvd = uvd.reshape(-1, 2)
        tri_uv = uvd[tri_loops]  # (T,3,2)
        V = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get("co", V)
        self.V = V.reshape(-1, 3)
        Nv = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get("normal", Nv)
        self.Nv = Nv.reshape(-1, 3)

        # Piksel merkezleri: x = u*N - 0.5, y = (1-v)*N - 0.5
        px = tri_uv[..., 0] * N - 0.5
        py = (1 - tri_uv[..., 1]) * N - 0.5
        ucgen = np.full((N, N), -1, np.int32)
        b1 = np.zeros((N, N), np.float32)
        b2 = np.zeros((N, N), np.float32)
        for i in range(T):
            x = px[i]
            y = py[i]
            xa, xb = int(math.floor(x.min())), int(math.ceil(x.max()))
            ya, yb = int(math.floor(y.min())), int(math.ceil(y.max()))
            xa, ya = max(xa, 0), max(ya, 0)
            xb, yb = min(xb, N - 1), min(yb, N - 1)
            if xb < xa or yb < ya:
                continue
            gx, gy = np.meshgrid(np.arange(xa, xb + 1), np.arange(ya, yb + 1))
            d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            if abs(d) < 1e-12:
                continue
            l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
            l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
            l2 = 1 - l0 - l1
            ic = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
            if not ic.any():
                continue
            yy, xx = gy[ic], gx[ic]
            ucgen[yy, xx] = i
            b1[yy, xx] = l1[ic]
            b2[yy, xx] = l2[ic]
        self.ucgen = ucgen
        self.dolu = ucgen >= 0
        idx = np.nonzero(self.dolu)
        self.iy, self.ix = idx
        t = ucgen[idx]
        self.t = t
        w1 = b1[idx].astype(np.float64)
        w2 = b2[idx].astype(np.float64)
        w0 = 1 - w1 - w2
        tv = self.tri_verts[t]
        self.b = np.stack([w0, w1, w2], 1)
        self.P = (self.V[tv[:, 0]] * w0[:, None] + self.V[tv[:, 1]] * w1[:, None] + self.V[tv[:, 2]] * w2[:, None])
        n = (self.Nv[tv[:, 0]] * w0[:, None] + self.Nv[tv[:, 1]] * w1[:, None] + self.Nv[tv[:, 2]] * w2[:, None])
        self.Nrm = n / np.linalg.norm(n, axis=1, keepdims=True)
        self.poly = self.tri_poly[t]

        # Üçgen başına yüzey türevleri: dP/du, dP/dv (Blender UV yönünde, v yukarı).
        P0, P1, P2 = (self.V[self.tri_verts[:, k]] for k in range(3))
        U0, U1, U2 = (tri_uv[:, k] for k in range(3))
        e1, e2 = P1 - P0, P2 - P0
        d1, d2 = U1 - U0, U2 - U0
        det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        det = np.where(np.abs(det) < 1e-14, 1e-14, det)
        Pu = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / det[:, None]
        Pv = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / det[:, None]
        self.Pu = Pu[t]
        self.Pv = Pv[t]

    def resim(self, degerler, bos=0.0):
        """Piksel değerlerini (dolu pikseller sırasıyla) N x N (x kanal) diziye yerleştirir."""
        degerler = np.asarray(degerler)
        sekil = (self.N, self.N) + degerler.shape[1:]
        out = np.full(sekil, bos, dtype=np.float32 if degerler.dtype.kind == "f" else degerler.dtype)
        out[self.iy, self.ix] = degerler
        return out


def doldur(resim, dolu):
    """Boş pikselleri en yakın dolu pikselin değeriyle doldurur."""
    from scipy import ndimage
    _, (iy, ix) = ndimage.distance_transform_edt(~dolu, return_indices=True)
    return resim[iy, ix]


def normal_haritasi(pk, h):
    """Yükseklik haritasından (metre, N x N) teğet uzayı normal haritası (0..1 RGB, N x N x 3)."""
    N = pk.N
    hd = doldur(h, pk.dolu).astype(np.float64)
    # UV türevleri: x ekseni u, y ekseni -v. Merkezi fark.
    hu = (np.roll(hd, -1, 1) - np.roll(hd, 1, 1)) * (N / 2.0)
    hv = (np.roll(hd, 1, 0) - np.roll(hd, -1, 0)) * (N / 2.0)
    hu = hu[pk.iy, pk.ix]
    hv = hv[pk.iy, pk.ix]
    Pu, Pv, Nn = pk.Pu, pk.Pv, pk.Nrm
    # Yüzey gradyanı: J G^-1 [hu, hv]
    g11 = (Pu * Pu).sum(1)
    g12 = (Pu * Pv).sum(1)
    g22 = (Pv * Pv).sum(1)
    det = g11 * g22 - g12 * g12
    det = np.where(np.abs(det) < 1e-20, 1e-20, det)
    a = (g22 * hu - g12 * hv) / det
    b = (-g12 * hu + g11 * hv) / det
    grad = Pu * a[:, None] + Pv * b[:, None]
    grad -= Nn * (grad * Nn).sum(1, keepdims=True)
    n2 = Nn - grad
    n2 /= np.linalg.norm(n2, axis=1, keepdims=True)
    # Teğet çerçevesi: T ~ dP/du, B ~ dP/dv (normale dik bileşenler)
    T = Pu - Nn * (Pu * Nn).sum(1, keepdims=True)
    B = Pv - Nn * (Pv * Nn).sum(1, keepdims=True)
    T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    B /= np.linalg.norm(B, axis=1, keepdims=True) + 1e-12
    M = np.stack([T, B, Nn], 2)  # sütunlar
    ts = np.linalg.solve(M, n2[..., None])[..., 0]
    ts /= np.linalg.norm(ts, axis=1, keepdims=True)
    out = pk.resim(ts * 0.5 + 0.5)
    out[~pk.dolu] = (0.5, 0.5, 1.0)
    return doldur(out, pk.dolu)


def kaydet(dizi, yol, kalite=None):
    """0..1 dizisini (N x N veya N x N x 3) 8 bit resim olarak kaydeder."""
    from PIL import Image
    a = np.clip(np.asarray(dizi) * 255 + 0.5, 0, 255).astype(np.uint8)
    im = Image.fromarray(a)
    if yol.lower().endswith((".jpg", ".jpeg")):
        im.save(yol, quality=kalite or 92)
    else:
        im.save(yol, optimize=True)


def dokulu_malzeme(ad, renk_yolu, normal_yolu, normal_gucu=1.0):
    """Renk ve normal haritası kullanan Blender malzemesi (glTF'e de böyle aktarılır)."""
    m = bpy.data.materials.new(ad)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.55
    r = nt.nodes.new("ShaderNodeTexImage")
    r.image = bpy.data.images.load(renk_yolu, check_existing=True)
    r.image.colorspace_settings.name = "sRGB"
    nt.links.new(r.outputs["Color"], bsdf.inputs["Base Color"])
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(normal_yolu, check_existing=True)
    n.image.colorspace_settings.name = "Non-Color"
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.space = "TANGENT"
    nm.inputs["Strength"].default_value = normal_gucu
    nt.links.new(n.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    m.use_backface_culling = True
    return m
