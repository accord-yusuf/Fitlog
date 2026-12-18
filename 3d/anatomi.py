"""Fitlog 3D anatomik doku: kasları tek tek, lifleri ve kirişleriyle çizer (écorché tarzı).

Her kas, vücut yüzeyinde dört kenarlı bir yama olarak tanımlanır:
  koken    kasın başladığı kenar (s = 0..1 boyunca noktalar)
  yapisma  kasın yapıştığı kenar (aynı s sırasıyla)
  yan0     koken[0] ile yapisma[0] arasındaki kenar (ara noktalar)
  yan1     koken[-1] ile yapisma[-1] arasındaki kenar (ara noktalar)
Lifler kökten yapışmaya uzanır (t = 0..1); s, lifler arasındaki konumdur.

İşleyiş, her kas ve her taraf için:
  1. Kontrol noktaları yüzeye oturtulur (nokta tanımları: Beden.nokta).
  2. Kasın çevresi ağ üzerinde bir duvar olarak çizilir, içi taşma doldurmayla bulunur.
  3. Kas ve 3 cm çevresi düzleme açılır (LSCM, açıyı koruyan izdüşüm).
  4. Düzlemde kenar eğrileri ve Coons yaması kurulur; her doku pikseli için (s, t) bulunur.
Sonra bütün kaslar katman sırasıyla birleştirilir ve gölgelendirilir (renk, yükseklik).
"""
import math

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


# --------------------------------------------------------------------------- beden geometrisi

class Beden:
    """Ağ geometrisi, komşuluk grafiği, iskelet çerçeveleri ve nokta tanımları."""

    def __init__(self, govde, iskelet):
        from scipy import sparse
        from scipy.spatial import cKDTree
        me = govde.data
        me.calc_loop_triangles()
        n = len(me.vertices)
        V = np.empty(n * 3)
        me.vertices.foreach_get("co", V)
        self.V = V.reshape(-1, 3)
        T = np.empty(len(me.loop_triangles) * 3, np.int64)
        me.loop_triangles.foreach_get("vertices", T)
        self.T = T.reshape(-1, 3)
        self.agac = BVHTree.FromPolygons([Vector(p) for p in self.V], [tuple(t) for t in self.T])
        self.kd = cKDTree(self.V)
        # Kenar grafiği (uzunluk ağırlıklı)
        e = np.concatenate([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]])
        e = np.sort(e, 1)
        e = np.unique(e, axis=0)
        w = np.linalg.norm(self.V[e[:, 0]] - self.V[e[:, 1]], axis=1)
        self.kenar = e
        self.graf = sparse.coo_matrix((np.concatenate([w, w]), (np.concatenate([e[:, 0], e[:, 1]]), np.concatenate([e[:, 1], e[:, 0]]))), shape=(n, n)).tocsr()
        mw = iskelet.matrix_world
        self.kemik = {b.name: (np.array(mw @ b.head_local), np.array(mw @ b.tail_local)) for b in iskelet.data.bones}
        # Gövde ön-arka merkezi (z'ye göre)
        orta = self.V[np.abs(self.V[:, 0]) < 0.06]
        self._orta = orta[np.argsort(orta[:, 2])]

    def yc(self, z):
        o = self._orta
        i, j = np.searchsorted(o[:, 2], [z - 0.03, z + 0.03])
        ys = o[i:j, 1]
        return float((ys.min() + ys.max()) / 2) if len(ys) else 0.0

    def cerceve(self, tur, taraf):
        """Uzuv çerçevesi: (baş, eksen birim vektörü, uzunluk, ön, yan). yan = dış (lateral) taraf."""
        k = "_" + taraf
        isaret = 1.0 if taraf == "l" else -1.0
        if tur in ("k", "o"):
            ub, uu = self.kemik["upperarm" + k]
            ab, au = self.kemik["lowerarm" + k]
            kol = (uu - ub) / np.linalg.norm(uu - ub)
            onkol = (au - ab) / np.linalg.norm(au - ab)
            # Dirsek bükülme ekseni, dışa (lateral) bakan yönde
            yan = np.cross(kol, onkol)
            yan /= np.linalg.norm(yan)
            if yan[0] * isaret < 0:
                yan = -yan
            if tur == "k":
                bas, uc, a = ub, uu, kol
            else:
                bas, uc, a = ab, au, onkol
            yan = yan - a * yan.dot(a)
            yan /= np.linalg.norm(yan)
            on = np.cross(yan, a) if tur == "k" else np.cross(a, yan)
            # ön: kolda önkolun gittiği yöne (biseps tarafı), önkolda kola doğru (bükülmenin içi)
            hedef = onkol if tur == "k" else -kol
            if on.dot(hedef) < 0:
                on = -on
            return bas, a, float(np.linalg.norm(uc - bas)), on, yan
        if tur in ("u", "b"):
            bas, uc = self.kemik[("thigh" if tur == "u" else "calf") + k]
            a = (uc - bas) / np.linalg.norm(uc - bas)
            on = np.array([0.0, -1.0, 0.0])
            on = on - a * on.dot(a)
            on /= np.linalg.norm(on)
            yan = np.array([isaret, 0.0, 0.0])
            yan = yan - a * yan.dot(a) - on * yan.dot(on)
            yan /= np.linalg.norm(yan)
            return bas, a, float(np.linalg.norm(uc - bas)), on, yan
        raise ValueError(tur)

    def _isin(self, o, d, enfazla=1.0, yedek=None):
        """Işının ilk çarptığı yüzey noktası. enfazla mesafede çarpmazsa, o + d * yedek noktasına en yakın yüzey."""
        hit = self.agac.ray_cast(Vector(o), Vector(d), enfazla)
        if hit[0] is None:
            q = Vector(o) + Vector(d) * (yedek if yedek is not None else 0.0)
            hit = self.agac.find_nearest(q)
        return np.array(hit[0])

    def nokta(self, tanim, taraf="l"):
        """Nokta tanımını yüzeydeki 3B noktaya çevirir.

        ("g", fi, z)       gövde: orta eksenden fi açısıyla (0 ön, 90 yan, 180 arka) ışın
        ("k", teta, t)     üst kol: kemik ekseni boyunca t (0 omuz, 1 dirsek), teta (0 ön, 90 dış, 180 arka)
        ("o", teta, t)     ön kol: t (0 dirsek, 1 bilek), teta (0 bükülmenin içi, 90 dış)
        ("u", teta, t)     uyluk: t (0 kalça eklemi, 1 diz)
        ("b", teta, t)     baldır: t (0 diz, 1 ayak bileği)
        ("p", x, y, z)     doğrudan nokta (sol taraf), en yakın yüzey noktasına oturur
        """
        isaret = 1.0 if taraf == "l" else -1.0
        tur = tanim[0]
        if tur == "g":
            fi, z = math.radians(tanim[1]), tanim[2]
            o = np.array([0.0, self.yc(z), z])
            d = np.array([isaret * math.sin(fi), -math.cos(fi), 0.0])
            return self._isin(o, d, 0.35, 0.12)
        if tur in ("k", "o", "u", "b"):
            bas, a, L, on, yan = self.cerceve(tur, taraf)
            th, t = math.radians(tanim[1]), tanim[2]
            o = bas + a * t * L
            d = on * math.cos(th) + yan * math.sin(th)
            # Uzuv kalınlığından uzaktaki çarpmalar (örneğin koltuk altında gövdenin içinden geçen ışın) geçersiz
            yaricap = {"k": 0.075, "o": 0.06, "u": 0.11, "b": 0.08}[tur]
            return self._isin(o, d, yaricap * 1.6, yaricap)
        if tur == "p":
            q = Vector((isaret * tanim[1], tanim[2], tanim[3]))
            return np.array(self.agac.find_nearest(q)[0])
        raise ValueError(tanim)


# --------------------------------------------------------------------------- eğriler

def catmull_rom(noktalar, kapali=False, adim=200):
    """Merkezcil Catmull-Rom eğrisi; yoğun örneklenmiş noktalar (M x boyut)."""
    P = np.asarray(noktalar, dtype=np.float64)
    if len(P) == 1:
        return P.copy()
    if len(P) == 2 and not kapali:
        s = np.linspace(0, 1, adim)[:, None]
        return P[0] * (1 - s) + P[1] * s
    if kapali:
        Q = np.concatenate([P[-1:], P, P[:2]])
    else:
        Q = np.concatenate([2 * P[:1] - P[1:2], P, 2 * P[-1:] - P[-2:-1]])
    out = []
    for i in range(len(Q) - 3):
        p0, p1, p2, p3 = Q[i], Q[i + 1], Q[i + 2], Q[i + 3]
        t0 = 0.0
        t1 = t0 + max(np.linalg.norm(p1 - p0), 1e-9) ** 0.5
        t2 = t1 + max(np.linalg.norm(p2 - p1), 1e-9) ** 0.5
        t3 = t2 + max(np.linalg.norm(p3 - p2), 1e-9) ** 0.5
        k = max(2, adim // max(1, len(P) - 1))
        tt = np.linspace(t1, t2, k, endpoint=False)[:, None]
        a1 = (t1 - tt) / (t1 - t0) * p0 + (tt - t0) / (t1 - t0) * p1
        a2 = (t2 - tt) / (t2 - t1) * p1 + (tt - t1) / (t2 - t1) * p2
        a3 = (t3 - tt) / (t3 - t2) * p2 + (tt - t2) / (t3 - t2) * p3
        b1 = (t2 - tt) / (t2 - t0) * a1 + (tt - t0) / (t2 - t0) * a2
        b2 = (t3 - tt) / (t3 - t1) * a2 + (tt - t1) / (t3 - t1) * a3
        out.append((t2 - tt) / (t2 - t1) * b1 + (tt - t1) / (t2 - t1) * b2)
    if not kapali:
        out.append(P[-1:])
    return np.concatenate(out)


class Egri:
    """Yay uzunluğuyla parametrelenmiş eğri: e(u), u = 0..1."""

    def __init__(self, noktalar):
        self.p = catmull_rom(noktalar, adim=400)
        if len(self.p) == 1:
            self.p = np.repeat(self.p, 2, 0)
        d = np.linalg.norm(np.diff(self.p, axis=0), axis=1)
        L = np.concatenate([[0], np.cumsum(d)])
        self.u = L / L[-1] if L[-1] > 1e-12 else np.linspace(0, 1, len(L))

    def __call__(self, u):
        u = np.clip(np.asarray(u, dtype=np.float64), 0, 1)
        return np.stack([np.interp(u, self.u, self.p[:, k]) for k in range(self.p.shape[1])], -1)


# --------------------------------------------------------------------------- LSCM

def lscm(V, F):
    """Açıyı koruyan düzleme açma (Lévy ve ark. 2002). V: n x 3, F: m x 3 (yerel). 2B koordinat (n x 2) döner."""
    from scipy import sparse
    from scipy.sparse.linalg import spsolve
    n, m = len(V), len(F)
    p0, p1, p2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    e1, e2 = p1 - p0, p2 - p0
    nn = np.cross(e1, e2)
    alan2 = np.linalg.norm(nn, axis=1)
    iyi = alan2 > 1e-14
    F, e1, e2, nn, alan2 = F[iyi], e1[iyi], e2[iyi], nn[iyi], alan2[iyi]
    m = len(F)
    x1 = np.linalg.norm(e1, axis=1)
    ex = e1 / x1[:, None]
    ey = np.cross(nn / alan2[:, None], ex)
    x2 = (e2 * ex).sum(1)
    y2 = (e2 * ey).sum(1)
    # W_j = z_{j+2} - z_{j+1}; z0 = 0, z1 = (x1, 0), z2 = (x2, y2)
    Wr = np.stack([x2 - x1, -x2, x1], 1)
    Wi = np.stack([y2, -y2, np.zeros(m)], 1)
    k = 1.0 / np.sqrt(alan2)[:, None]
    Wr, Wi = Wr * k, Wi * k
    satir_r = np.repeat(np.arange(m) * 2, 3)
    satir_i = satir_r + 1
    sut = F.reshape(-1)
    # gerçek: sum Wr u - Wi v ; sanal: sum Wi u + Wr v
    rows = np.concatenate([satir_r, satir_r, satir_i, satir_i])
    cols = np.concatenate([sut, sut + n, sut, sut + n])
    vals = np.concatenate([Wr.reshape(-1), -Wi.reshape(-1), Wi.reshape(-1), Wr.reshape(-1)])
    A = sparse.coo_matrix((vals, (rows, cols)), shape=(2 * m, 2 * n)).tocsc()
    # İki sabit nokta: birbirinden en uzak iki köşe (yaklaşık)
    a = int(np.argmax(np.linalg.norm(V - V.mean(0), axis=1)))
    b = int(np.argmax(np.linalg.norm(V - V[a], axis=1)))
    sabit = np.array([a, b, a + n, b + n])
    degerler = np.array([0.0, np.linalg.norm(V[b] - V[a]), 0.0, 0.0])
    serbest = np.setdiff1d(np.arange(2 * n), sabit)
    Af = A[:, serbest]
    rhs = -A[:, sabit] @ degerler
    x = spsolve((Af.T @ Af).tocsc(), Af.T @ rhs)
    sonuc = np.zeros(2 * n)
    sonuc[serbest] = x
    sonuc[sabit] = degerler
    uv = np.stack([sonuc[:n], sonuc[n:]], 1)
    # Ölçek: 2B alan = 3B alan
    q0, q1, q2 = uv[F[:, 0]], uv[F[:, 1]], uv[F[:, 2]]
    a2 = ((q1[:, 0] - q0[:, 0]) * (q2[:, 1] - q0[:, 1]) - (q2[:, 0] - q0[:, 0]) * (q1[:, 1] - q0[:, 1]))
    if a2.sum() < 0:
        uv[:, 1] = -uv[:, 1]
        a2 = -a2
    uv *= math.sqrt(alan2.sum() / max(a2.sum(), 1e-20))
    return uv


# --------------------------------------------------------------------------- kas

class Kas:
    def __init__(self, ad, grup, koken, yapisma, yan0=(), yan1=(), *, katman=1, tur="kas", lif=28,
                 kiris_koken=0.0, kiris_yapisma=0.0, kabarma=1.0, taraflar="lr", serit=None, pennat=0.0,
                 kiris_daralma=1.0, bicim=None):
        """grup: Fitlog kas grubu (MG anahtarı) ya da None; ya da [(s0, s1, anahtar), ...] (s'ye göre bölünmüş).
        tur: "kas", "kiris" (kiriş/zar, açık renk), "kemik" (açık, pürüzsüz).
        kiris_koken / kiris_yapisma: t ekseninde kiriş payı; sayı ya da (s=0'daki, s=1'deki) çifti.
        serit: rektus gibi kaslarda araya giren kiriş şeritleri, t değerleri listesi.
        pennat: çift tüylü kas (rektus femoris gibi) için lif eğimi; 0 = paralel lifler."""
        self.ad, self.grup = ad, grup
        self.koken, self.yapisma = list(koken), list(yapisma)
        self.yan0, self.yan1 = list(yan0), list(yan1)
        self.katman, self.tur, self.lif = katman, tur, lif
        self.kiris_koken, self.kiris_yapisma = kiris_koken, kiris_yapisma
        self.kabarma, self.taraflar, self.serit, self.pennat = kabarma, taraflar, serit or [], pennat
        self.kiris_daralma = kiris_daralma  # kirişin uçtaki genişliği (kas genişliğine oranla); 1 = daralmaz
        # bicim: "ig" (iğ biçimli: ortası dolgun, uçlara sivrilir) ya da "yaprak" (yaprak kas: köşeleri yuvarlak)
        self.bicim = bicim or ("ig" if kiris_daralma < 1.0 else "yaprak")


def _kapali_duvar(beden, P3):
    """Kontrol noktalarını (yüzeyde) ağ üzerindeki en kısa yollarla birleştirip kapalı bir köşe duvarı yapar."""
    from scipy.sparse import csgraph
    _, kose = beden.kd.query(np.asarray(P3))
    sira = [int(kose[0])]
    for k in kose[1:]:
        if int(k) != sira[-1]:
            sira.append(int(k))
    if len(sira) > 1 and sira[-1] == sira[0]:
        sira.pop()
    duvar = []
    for a, b in zip(sira, sira[1:] + sira[:1]):
        duvar.append(a)
        if a == b:
            continue
        _, onceki = csgraph.dijkstra(beden.graf, indices=[a], return_predecessors=True, limit=0.6)
        yol = []
        x = b
        while x != a and x >= 0:
            yol.append(x)
            x = onceki[0, x]
        duvar.extend(reversed(yol[1:]))
    return np.array(duvar)


def kas_isle(beden, kas, taraf, pk, uyari=print):
    """Bir kasın bir tarafını işler. Dönüş: (piksel indisleri, s, t) ya da None."""
    from scipy import sparse
    from scipy.sparse import csgraph
    from scipy.spatial import cKDTree
    K = [beden.nokta(p, taraf) for p in kas.koken]
    Y = [beden.nokta(p, taraf) for p in kas.yapisma]
    A0 = [beden.nokta(p, taraf) for p in kas.yan0]
    A1 = [beden.nokta(p, taraf) for p in kas.yan1]
    halka = K + A1 + Y[::-1] + A0[::-1]
    # Tekrarlanan noktaları ayıkla (sivri uçlarda koken ya da yapışma tek nokta olabilir)
    temiz = [halka[0]]
    for p in halka[1:]:
        if np.linalg.norm(p - temiz[-1]) > 1e-4:
            temiz.append(p)
    if np.linalg.norm(temiz[0] - temiz[-1]) < 1e-4:
        temiz.pop()
    duvar = _kapali_duvar(beden, np.array(temiz))
    n = len(beden.V)
    duvar_mask = np.zeros(n, bool)
    duvar_mask[duvar] = True
    # Taşma doldurma: duvar dışındaki bileşenler; en büyüğü dışarısıdır.
    G = beden.graf.tocoo()
    iyi = ~duvar_mask[G.row] & ~duvar_mask[G.col]
    G2 = sparse.coo_matrix((G.data[iyi], (G.row[iyi], G.col[iyi])), shape=(n, n))
    ncomp, etiket = csgraph.connected_components(G2, directed=False)
    etiket = np.where(duvar_mask, -1, etiket)
    say = np.bincount(etiket[etiket >= 0], minlength=ncomp)
    dis = int(np.argmax(say))
    ic = (etiket >= 0) & (etiket != dis)
    if ic.sum() > 0.3 * n:
        uyari(f"  {kas.ad}/{taraf}: iç bölge çok büyük, duvar kapanmamış olabilir")
        return None
    # Bölge: iç + duvar + 4 cm yaka; tek parça değilse en büyük parça
    d = csgraph.dijkstra(beden.graf, indices=duvar, limit=0.04, min_only=True)
    bolge = ic | duvar_mask | np.isfinite(d)
    tri_ok = bolge[beden.T].all(1)
    Tb0 = beden.T[tri_ok]
    if len(Tb0):
        e = np.concatenate([Tb0[:, [0, 1]], Tb0[:, [1, 2]], Tb0[:, [2, 0]]])
        Gb = sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
        nc, et = csgraph.connected_components(Gb, directed=False)
        if nc > 1:
            kullanilan = np.unique(Tb0)
            say2 = np.bincount(et[kullanilan], minlength=nc)
            buyuk = int(np.argmax(say2))
            tri_ok &= (et[beden.T[:, 0]] == buyuk)
    Tb = beden.T[tri_ok]
    koseler = np.unique(Tb)
    yerel = -np.ones(n, np.int64)
    yerel[koseler] = np.arange(len(koseler))
    uv = lscm(beden.V[koseler], yerel[Tb])
    if not np.isfinite(uv).all():
        V_, E_, F_ = len(koseler), len(np.unique(np.sort(np.concatenate([Tb[:, [0, 1]], Tb[:, [1, 2]], Tb[:, [2, 0]]]), 1), axis=0)), len(Tb)
        uyari(f"  {kas.ad}/{taraf}: düzleme açma başarısız (köşe {V_}, Euler {V_ - E_ + F_})")
        return None

    def iki_b(p3):
        loc, nrm, ti, dist = beden.agac.find_nearest(Vector(p3))
        if not tri_ok[ti]:
            # en yakın bölge üçgeni
            _, k = cKDTree(beden.V[koseler]).query(p3)
            return uv[k]
        a, b, c = beden.V[beden.T[ti]]
        v0, v1, v2 = b - a, c - a, np.array(loc) - a
        d00, d01, d11 = v0.dot(v0), v0.dot(v1), v1.dot(v1)
        d20, d21 = v2.dot(v0), v2.dot(v1)
        den = d00 * d11 - d01 * d01
        w1 = (d11 * d20 - d01 * d21) / den
        w2 = (d00 * d21 - d01 * d20) / den
        w0 = 1 - w1 - w2
        t3 = yerel[beden.T[ti]]
        return w0 * uv[t3[0]] + w1 * uv[t3[1]] + w2 * uv[t3[2]]

    K2 = [iki_b(p) for p in K]
    Y2 = [iki_b(p) for p in Y]
    A02 = [iki_b(p) for p in A0]
    A12 = [iki_b(p) for p in A1]
    C0 = Egri(K2)
    C1 = Egri(Y2)
    D0 = Egri([K2[0]] + A02 + [Y2[0]])
    D1 = Egri([K2[-1]] + A12 + [Y2[-1]])
    P00, P10, P01, P11 = C0(0.0), C0(1.0), C1(0.0), C1(1.0)

    def coons(s, t):
        s = np.asarray(s)[..., None]
        t = np.asarray(t)[..., None]
        return ((1 - t) * C0(s[..., 0]) + t * C1(s[..., 0]) + (1 - s) * D0(t[..., 0]) + s * D1(t[..., 0])
                - ((1 - s) * (1 - t) * P00 + s * (1 - t) * P10 + (1 - s) * t * P01 + s * t * P11))

    # Bölgedeki doku pikselleri ve 2B konumları
    pmask = tri_ok[pk.t]
    pidx = np.nonzero(pmask)[0]
    if len(pidx) == 0:
        return None
    tv = yerel[beden.T[pk.t[pidx]]]
    q = (uv[tv[:, 0]] * pk.b[pidx, 0:1] + uv[tv[:, 1]] * pk.b[pidx, 1:2] + uv[tv[:, 2]] * pk.b[pidx, 2:3])
    # Ters Coons: başlangıç için yama örneklerine en yakın komşu, sonra Newton.
    g = np.linspace(0, 1, 121)
    gs, gt = np.meshgrid(g, g)
    ornek = coons(gs.ravel(), gt.ravel())
    agac = cKDTree(ornek)
    dist, k = agac.query(q)
    # Yamaya uzak pikselleri ele (kabaca yama boyutunun ötesindekiler)
    adim = np.median(np.linalg.norm(np.diff(ornek.reshape(121, 121, 2), axis=1), axis=2)) + \
        np.median(np.linalg.norm(np.diff(ornek.reshape(121, 121, 2), axis=0), axis=2))
    yakin = dist < 3 * adim + 0.002
    pidx, q, k = pidx[yakin], q[yakin], k[yakin]
    s = gs.ravel()[k].copy()
    t = gt.ravel()[k].copy()
    h = 1e-4
    for _ in range(8):
        P = coons(s, t)
        Ps = (coons(np.clip(s + h, 0, 1), t) - coons(np.clip(s - h, 0, 1), t)) / (np.clip(s + h, 0, 1) - np.clip(s - h, 0, 1))[:, None]
        Pt = (coons(s, np.clip(t + h, 0, 1)) - coons(s, np.clip(t - h, 0, 1))) / (np.clip(t + h, 0, 1) - np.clip(t - h, 0, 1))[:, None]
        r = q - P
        det = Ps[:, 0] * Pt[:, 1] - Ps[:, 1] * Pt[:, 0]
        det = np.where(np.abs(det) < 1e-12, 1e-12, det)
        ds = (r[:, 0] * Pt[:, 1] - r[:, 1] * Pt[:, 0]) / det
        dt = (Ps[:, 0] * r[:, 1] - Ps[:, 1] * r[:, 0]) / det
        s = np.clip(s + np.clip(ds, -0.2, 0.2), -0.3, 1.3)
        t = np.clip(t + np.clip(dt, -0.2, 0.2), -0.3, 1.3)
    kalan = np.linalg.norm(q - coons(np.clip(s, 0, 1), np.clip(t, 0, 1)), axis=1)
    ic = (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1) & (kalan < 0.0015)
    yarim = np.array([0.5])
    genislik = float(np.linalg.norm(coons(np.array([0.0]), yarim) - coons(np.array([1.0]), yarim)))
    uzunluk = float(np.linalg.norm(coons(yarim, np.array([0.0])) - coons(yarim, np.array([1.0]))))
    return pidx[ic], s[ic], t[ic], uzunluk, genislik


# --------------------------------------------------------------------------- birleştirme ve gölgelendirme

def _kiris_payi(deger, s):
    if isinstance(deger, (tuple, list)):
        return deger[0] * (1 - s) + deger[1] * s
    return np.full_like(s, float(deger))


def deri_maskesi(govde, pk):
    """Düz deri tonunda kalacak pikseller: yeni manken başı, eller, ayaklar."""
    me = govde.data
    n = len(me.polygons)
    bas = np.zeros(n, np.int64)
    if "yeni_bas" in me.attributes:
        me.attributes["yeni_bas"].data.foreach_get("value", bas)
    adlar = {vg.index: vg.name for vg in govde.vertex_groups}
    el_ayak = ("hand", "index", "middle", "ring", "pinky", "thumb", "foot", "ball")
    kose_deri = np.zeros(len(me.vertices), bool)
    for v in me.vertices:
        if v.groups:
            g = max(v.groups, key=lambda x: x.weight)
            ad = adlar.get(g.group, "")
            kose_deri[v.index] = ad.startswith(el_ayak) or ad == "head"
    poli = np.zeros(n, bool)
    for p in me.polygons:
        poli[p.index] = bas[p.index] == 1 or all(kose_deri[i] for i in p.vertices)
    return poli[pk.poly]


def doku_uret(beden, pk, kaslar, gruplar, uyari=print, deri=None):
    """Bütün kasları işler ve birleştirir. Dönüş: sözlük (renk, yükseklik, grup kimliği, kas kimliği).
    deri: piksel maskesi (baş, eller, ayaklar); buralar düz deri tonunda kalır."""
    from scipy.spatial import cKDTree
    M = len(pk.t)
    kas_no = np.full(M, -1, np.int32)
    katman = np.full(M, -99, np.int32)
    S = np.zeros(M, np.float32)
    Tt = np.zeros(M, np.float32)
    liste = []  # (kas, taraf)
    uzunluklar = []
    genislikler = []
    for kas in kaslar:
        for taraf in kas.taraflar:
            sonuc = kas_isle(beden, kas, taraf, pk, uyari)
            no = len(liste)
            liste.append((kas, taraf))
            uzunluklar.append(0.1 if sonuc is None else sonuc[3])
            genislikler.append(0.05 if sonuc is None else max(sonuc[4], 0.004))
            if sonuc is None:
                uyari(f"  {kas.ad}/{taraf}: piksel yok")
                continue
            idx, s, t = sonuc[:3]
            ust = katman[idx] <= kas.katman
            idx, s, t = idx[ust], s[ust], t[ust]
            kas_no[idx] = no
            katman[idx] = kas.katman
            S[idx] = s
            Tt[idx] = t
    def yumusak(x, a, b):
        x = np.clip((x - a) / max(b - a, 1e-9), 0, 1)
        return x * x * (3 - 2 * x)

    # Kas başına parametre dizileri
    tur = np.array([{"kas": 0, "kiris": 1, "kemik": 2, "zar": 4}[k.tur] for k, _ in liste] + [3])
    lif = np.array([k.lif for k, _ in liste] + [1], np.float64)
    kabar = np.array([k.kabarma for k, _ in liste] + [0.0])
    pennat = np.array([k.pennat for k, _ in liste] + [0.0])
    uzun = np.array(uzunluklar + [0.1])
    s, t = S.astype(np.float64), Tt.astype(np.float64)

    gen = np.array(genislikler + [0.05])
    # Kiriş bölgesi ve kas biçimi. Kirişler V biçimli geçişle başlar; iğ biçimli kaslar ortada dolgun,
    # uçlara doğru yuvarlakça sivrilir; yaprak kasların köşeleri yuvarlanır. Biçimin dışında kalan yer
    # derin katman olur (aynı kasın kimliğiyle, parlatma için).
    kiris = np.zeros(M)
    derin_doku = np.zeros(M, bool)
    serit_d = np.full(M, 1.0)  # rektus gibi kaslarda araya giren kiriş şeridine uzaklık (m)
    for no, (kas, _) in enumerate(liste):
        m = np.nonzero(kas_no == no)[0]
        if len(m) == 0:
            continue
        sm, tm = s[m], t[m]
        W, L = gen[no], uzun[no]
        if kas.tur == "kas":
            v = 1.2 - 0.8 * np.abs(2 * sm - 1)
            kk = _kiris_payi(kas.kiris_koken, sm) * v
            ky = _kiris_payi(kas.kiris_yapisma, sm) * v
            k_o = np.where(kk > 1e-6, 1 - yumusak(tm - kk, 0.0, 0.06), 0.0)
            k_y = np.where(ky > 1e-6, yumusak(tm - (1 - ky), -0.06, 0.0), 0.0)
            kiris[m] = np.maximum(k_o, k_y)
            for ts in kas.serit:
                kiris[m] = np.maximum(kiris[m], np.exp(-((tm - ts) / 0.016) ** 2))
                serit_d[m] = np.minimum(serit_d[m], np.abs(tm - ts) * L)
            if kas.bicim == "ig":
                kk0 = _kiris_payi(kas.kiris_koken, sm)
                ky0 = _kiris_payi(kas.kiris_yapisma, sm)
                tb = np.clip((tm - kk0) / np.maximum(1 - kk0 - ky0, 1e-3), 0, 1)
                karin = np.sin(np.pi * tb) ** 0.55
                izin = np.maximum(karin, kas.kiris_daralma * ((kk0 > 1e-6) & (tm < kk0 + 0.1) | (ky0 > 1e-6) & (tm > 1 - ky0 - 0.1)))
                dis = np.abs(sm - 0.5) > 0.5 * izin
            else:
                izin = np.ones_like(sm)
                dis = np.zeros(len(m), bool)
        else:
            dis = np.zeros(len(m), bool)
        # Köşe yuvarlama (metre cinsinden)
        R = min(0.22 * W, 0.18 * L, 0.03)
        ds = np.minimum(sm, 1 - sm) * W
        dt = np.minimum(tm, 1 - tm) * L
        kose = (ds < R) & (dt < R) & ((R - ds) ** 2 + (R - dt) ** 2 > R * R)
        derin_doku[m[dis | kose]] = True
    # Boşluklar: en yakın kasın derin katmanıyla doldur (3 cm'ye kadar). Baş, el, ayak deri olarak kalır.
    deri_m = np.zeros(M, bool) if deri is None else deri
    bos = np.nonzero((kas_no < 0) & ~deri_m)[0]
    kaynak = np.nonzero(kas_no >= 0)[0]
    if len(bos) and len(kaynak):
        uz, j = cKDTree(pk.P[kaynak]).query(pk.P[bos], distance_upper_bound=0.03)
        ok = np.isfinite(uz)
        hedef, kay = bos[ok], kaynak[j[ok]]
        kas_no[hedef] = kas_no[kay]
        s[hedef], t[hedef] = s[kay], t[kay]
        kiris[hedef] = 0.0
        derin_doku[hedef] = True
    kn = np.where(kas_no >= 0, kas_no, len(liste))
    kiris = np.where(tur[kn] == 0, kiris, np.where(tur[kn] == 1, 1.0, 0.0))
    kiris = np.where(derin_doku, 0.0, kiris)

    # Kenar uzaklığı (görünen sınır): 3B uzaklık
    gorunen = np.where(derin_doku, kas_no + 100000, kas_no).astype(np.float32)
    kimlik = pk.resim(gorunen, bos=-2.0)
    sinir = np.zeros_like(kimlik, bool)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        komsu = np.roll(np.roll(kimlik, dy, 0), dx, 1)
        sinir |= (komsu != kimlik) & (komsu != -2.0) & (kimlik != -2.0)
    sinir_p = sinir[pk.iy, pk.ix]
    agac = cKDTree(pk.P[sinir_p])
    d, _ = agac.query(pk.P, distance_upper_bound=0.05)
    d = np.where(np.isfinite(d), d, 0.05)
    dk = np.minimum(d, serit_d + 0.001)  # kabarma ve gölge için: kiriş şeritleri de sınır sayılır
    Wt = gen[kn]
    kubbe_w = np.clip(0.34 * Wt, 0.006, 0.04)

    # Lifler: kas genişliğine göre sıklık (yaklaşık 3.4 mm aralık), hafif dalgalı
    N = np.maximum(5.0, Wt / 0.0034)
    pen = pennat[kn]
    f = s * N + 0.12 * np.sin(t * 9.0 + s * 4.0)
    f = np.where(pen > 0, np.abs(s - 0.5) * N + t * pen * N / 2, f)
    rng = np.random.default_rng(7)
    lif_rasgele = rng.random(4096)
    fi = np.floor(f).astype(np.int64)
    ff = f - fi
    tek = lif_rasgele[(fi * 131 + kn * 17) % 4096]
    boy = 0.5 + 0.5 * np.sin(t * (6 + 5 * tek) + tek * 40)  # lif boyunca yavaş değişen görünürlük
    cizgi = np.exp(-((ff - 0.5) / 0.10) ** 2) * (0.35 + 0.65 * boy)
    parlak = np.exp(-((ff - 0.2) / 0.12) ** 2) * boy * tek

    # Renk (sRGB 0..1)
    gobek = yumusak(dk / kubbe_w, 0.0, 1.0)  # kasın ortası aydınlık, kenarı yumuşakça gölgeli
    kas_renk = (0.52 + 0.20 * gobek) * (1 - 0.22 * cizgi) * (0.96 + 0.04 * tek) + 0.05 * parlak
    kiris_renk = 0.80 + 0.06 * gobek - 0.04 * np.exp(-((ff - 0.5) / 0.2) ** 2)
    renk = kas_renk * (1 - kiris) + kiris_renk * kiris
    renk = np.where(tur[kn] == 2, 0.76 + 0.06 * gobek, renk)
    renk = np.where(tur[kn] == 4, 0.50 + 0.06 * gobek, renk)
    derin_renk = (0.38 + 0.06 * gobek) * (1 - 0.12 * cizgi)
    renk = np.where(derin_doku, derin_renk, renk)
    renk = np.where(tur[kn] == 3, np.where(deri_m, 0.72, 0.36), renk)
    # İnce, yumuşak kenar çizgisi ve geniş, hafif gölge
    oluk = 0.30 + 0.70 * yumusak(d, 0.0, 0.0013)
    golge = 0.78 + 0.22 * gobek
    renk = renk * np.where(deri_m, 1.0, np.where(derin_doku, 0.7 + 0.3 * oluk, oluk * golge))

    # Yükseklik (metre): kubbe biçimli kabarma; kirişler ve derin katman alçak
    kubbe = 1 - (1 - np.clip(dk / kubbe_w, 0, 1)) ** 2
    yuk = 0.0032 * kabar[kn] * kubbe
    yuk = yuk * (1 - 0.7 * kiris)
    yuk += 0.00008 * (1 - kiris) * np.cos(2 * np.pi * ff) * (tur[kn] == 0)
    yuk = np.where(derin_doku, 0.0006 * yumusak(d, 0.0, 0.004), yuk)
    yuk = np.where((tur[kn] == 3) | deri_m, 0.0, yuk)

    # Grup kimliği (Fitlog MG sırası, 1..24; 0 = yok)
    grup_no = np.zeros(M, np.uint8)
    for no, (kas, _) in enumerate(liste):
        m = kas_no == no
        if not m.any() or kas.grup is None:
            continue
        if isinstance(kas.grup, str):
            grup_no[m] = gruplar.index(kas.grup) + 1
        else:
            for s0, s1, g in kas.grup:
                mm = m & (s >= s0) & (s <= s1)
                grup_no[mm] = gruplar.index(g) + 1
    return {"renk": renk, "yukseklik": yuk, "grup": grup_no, "kas": kas_no, "liste": liste}
