"""Finds views that show the same board at another zoom or scroll position, and places them on one canvas."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .job import Job
from .segment import Run
from .views import ViewStore

FW = 960  # features are taken at this width


FINE = 16384  # descriptors are kept as 16-bit integers of this scale
ALIKE = 0.86  # two details this similar are taken for the same one


class Feat:
    """What is remembered about a view. A long lecture has hundreds of them in memory at once, so the picture is
    compressed without loss, the masks are packed to one bit per pixel and the descriptors to 16 bits."""

    __slots__ = ("_g", "_ink", "_ok", "de", "f", "pt", "shape")

    def __init__(self, g: np.ndarray, ok: np.ndarray, pt: np.ndarray, de: np.ndarray, ink: np.ndarray, f: float):
        self.shape, self.pt, self.f = g.shape, pt, f  # f: full-size pixels per feature pixel
        self._g = cv2.imencode(".png", g, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1]
        self.de = np.rint(de * FINE).astype(np.int16)
        self._ok, self._ink = np.packbits(ok > 0), np.packbits(ink > 0)

    def _open(self, bits: np.ndarray) -> np.ndarray:
        return np.unpackbits(bits, count=self.shape[0] * self.shape[1]).reshape(self.shape)

    @property
    def g(self) -> np.ndarray:
        return cv2.imdecode(self._g, cv2.IMREAD_GRAYSCALE)

    @property
    def ok(self) -> np.ndarray:
        return self._open(self._ok)

    @property
    def ink(self) -> np.ndarray:
        return self._open(self._ink)


@dataclass
class Edge:
    i: int
    j: int
    inliers: int
    s: float  # x_j = s * x_i + t (full-size pixels)
    t: np.ndarray
    a_in_b: float
    b_in_a: float
    overlap: float
    p: np.ndarray
    q: np.ndarray

    @property
    def weight(self) -> float:
        return self.inliers * max(self.a_in_b, self.b_in_a) * (1 + self.overlap)


@dataclass
class Board:
    views: list[int]
    s: np.ndarray  # canvas = s * x + t per view
    t: np.ndarray
    flags: dict = field(default_factory=dict)


def ink(g: np.ndarray, sigma: float = 9, level: int = 28) -> np.ndarray:
    """Strokes and edges, dark on light or light on dark alike."""
    return (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), sigma)) > level).astype(np.uint8)


def features(im: np.ndarray, seen: np.ndarray, n: int = 1800) -> Feat:
    H, W = seen.shape
    f = W / FW
    size = (FW, max(2, round(H / f)))
    g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA)
    ok = cv2.resize(seen.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    ok[:4], ok[-6:], ok[:, :4], ok[:, -4:] = 0, 0, 0, 0
    ok = cv2.erode(ok, np.ones((5, 5), np.uint8))
    # paint covered areas in the colour of the paper, or their outline would count as writing
    if not ok.all() and ok.any():
        g[ok == 0] = int(np.median(g[ok > 0]))
    kp, de = cv2.SIFT_create(n, contrastThreshold=0.03).detectAndCompute(g, ok)
    if de is None:
        de = np.zeros((0, 128), np.float32)
    return Feat(g, ok, np.float32([k.pt for k in kp]).reshape(-1, 2), np.sqrt(de / (de.sum(1, keepdims=True) + 1e-6)).astype(np.float32), ink(g) * ok, f)


class Index:
    """One shared index of descriptors that counts how many details of a view turn up in each later view."""

    def __init__(self, pick: list[np.ndarray]):
        self.pick, self.n = pick, len(pick)
        self.start = np.concatenate([[0], np.cumsum([len(p) for p in pick])]).astype(np.int32)
        self.own = np.repeat(np.arange(self.n, dtype=np.int32), np.diff(self.start))
        self.bank = np.concatenate(pick).astype(np.float32) / FINE

    def votes(self, i: int) -> np.ndarray:
        a, b = self.start[i], self.start[i + 1]
        q, k = np.nonzero(self.bank[a:b] @ self.bank[b:].T > ALIKE)
        hit = np.unique(self.own[b + k].astype(np.int64) * (b - a) + q)  # a detail counts once per view, however often it repeats
        return np.bincount(hit // (b - a), minlength=self.n)


def candidates(F: list[Feat], job: Job, top: int = 7, near: int = 3) -> list[tuple[int, int]]:
    """Which pairs are worth a close look?

    Comparing every pair of a long lecture takes 20 minutes. Instead every view asks one shared index of descriptors
    which other views contain the same details, and only the best few are compared properly.
    """
    n, per = len(F), 160
    pairs = {(i, j) for i in range(n) for j in range(i + 1, min(n, i + near + 1))}
    if not n:
        return []
    index = Index([f.de[:: max(1, len(f.de) // per)][:per] for f in F])
    for i in range(n - 1):  # only later views: each pair needs one look
        job.progress(i, n, "looking for repeats")
        if len(index.pick[i]) < 12:
            continue
        votes = index.votes(i)
        for j in np.argsort(-votes)[:top]:
            if votes[j] >= 5:
                pairs.add((i, int(j)))
    return sorted(pairs)


def nearest(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every descriptor in `a`: which one in `b` is most alike, how much, and how much the runner-up is."""
    sim = a.astype(np.float32) @ b.astype(np.float32).T / FINE**2
    r = np.arange(len(sim))
    k = sim.argmax(1)
    s0 = sim[r, k].copy()
    sim[r, k] = -1
    return k, s0, sim.max(1)


def match(i: int, j: int, A: Feat, B: Feat) -> Edge | None:
    if len(A.pt) < 12 or len(B.pt) < 12:
        return None
    b, s0, s1 = nearest(A.de, B.de)
    ok = np.sqrt(np.maximum(2 - 2 * s0, 0)) < 0.8 * np.sqrt(np.maximum(2 - 2 * s1, 0))
    if ok.sum() < 12:
        return None
    P, Q = A.pt[ok], B.pt[b[ok]]
    M, inl = cv2.estimateAffinePartial2D(P, Q, method=cv2.RANSAC, ransacReprojThreshold=2.5, maxIters=1500)
    if M is None:
        return None
    inl = inl.ravel() > 0
    s, rot = float(np.hypot(M[0, 0], M[1, 0])), abs(float(np.arctan2(M[1, 0], M[0, 0])))
    if inl.sum() < 12 or rot > 0.02 or not 0.15 < s < 6.5:
        return None
    h, w = A.shape
    H2, W2 = B.shape
    one = np.ones((7, 7), np.uint8)
    a_ok, b_ok = A.ok, B.ok
    if s <= 1:  # compare at the coarser of the two
        flag = cv2.INTER_AREA if s < 0.7 else cv2.INTER_LINEAR
        wa = cv2.warpAffine(a_ok, M, (W2, H2), flags=cv2.INTER_NEAREST)
        o = cv2.erode(((wa > 0) & (b_ok > 0)).astype(np.uint8), one)
        src = cv2.GaussianBlur(A.g, (0, 0), 0.5 / s) if s < 0.7 else A.g
        I, J = ink(cv2.warpAffine(src, M, (W2, H2), flags=flag, borderValue=255)) * o, B.ink * o
    else:
        Mi = cv2.invertAffineTransform(M)
        flag = cv2.INTER_AREA if s > 1.4 else cv2.INTER_LINEAR
        wb = cv2.warpAffine(b_ok, Mi, (w, h), flags=cv2.INTER_NEAREST)
        o = cv2.erode(((wb > 0) & (a_ok > 0)).astype(np.uint8), one)
        src = cv2.GaussianBlur(B.g, (0, 0), 0.5 * s) if s > 1.4 else B.g
        J, I = ink(cv2.warpAffine(src, Mi, (w, h), flags=flag, borderValue=255)) * o, A.ink * o
    ni, nj = int(I.sum()), int(J.sum())
    if min(ni, nj) < 60:
        return None
    ab, ba = float((I & cv2.dilate(J, one)).sum()) / ni, float((J & cv2.dilate(I, one)).sum()) / nj
    P, Q = P[inl] * A.f, Q[inl] * B.f
    if len(P) > 40:
        k = np.linspace(0, len(P) - 1, 40).astype(int)
        P, Q = P[k], Q[k]
    a0, b0 = P.mean(0), Q.mean(0)
    s = float(((P - a0) * (Q - b0)).sum() / max(1e-6, ((P - a0) ** 2).sum()))
    return Edge(i, j, int(inl.sum()), s, b0 - s * a0, ab, ba, float(o.mean()), P, Q)


def trusted(e: Edge, W: int) -> bool:
    """Two slides often share a header or a diagram. Only a match of the *whole* overlap counts as the same board."""
    if not 0.2 <= e.s <= 5 or e.overlap < 0.04:
        return False

    def spread(p: np.ndarray) -> float:
        return float(min(np.ptp(p[:, 0]), np.ptp(p[:, 1]) * 1.8))
    if min(spread(e.p), spread(e.q)) < 0.036 * W or max(np.ptp(e.p[:, 0]), np.ptp(e.p[:, 1])) < 0.104 * W:
        return False
    near = e.j - e.i <= 3
    hi, lo = max(e.a_in_b, e.b_in_a), min(e.a_in_b, e.b_in_a)
    return e.inliers >= (14 if near else 24) and hi >= (0.85 if near else 0.9) and lo >= (0.3 if near else 0.45)


def group(n: int, runs: list[Run], edges: list[Edge], size: tuple[int, int]) -> list[Board]:
    """Joins views into boards. When two groups meet, all matches between them vote on how they fit, so one wrong
    match can't glue two slides together or bend a board."""
    W, H = size
    E = sorted((e for e in edges if trusted(e, W)), key=lambda e: -e.weight)
    T = {k: (1.0, np.zeros(2)) for k in range(n)}
    cl = {k: k for k in range(n)}
    mem = {k: [k] for k in range(n)}
    corners = np.array([[0, 0], [W, 0], [0, H], [W, H]], float)
    by: dict[int, list[Edge]] = {k: [] for k in range(n)}
    for e in E:
        by[e.i].append(e)
        by[e.j].append(e)

    def implied(e: Edge, a: int) -> tuple[float, np.ndarray]:
        (si, ti), (sj, tj) = T[e.i], T[e.j]
        S = si / (e.s * sj)
        V = ti - si * e.t / e.s - S * tj
        return (S, V) if cl[e.i] == a else (1 / S, -V / S)

    for e in E:
        a, b = cl[e.i], cl[e.j]
        if a == b:
            continue
        small = a if len(mem[a]) < len(mem[b]) else b
        X = {id(f): f for k in mem[small] for f in by[k] if {cl[f.i], cl[f.j]} == {a, b}}
        fits = [(f, implied(f, a)) for f in X.values()]
        best = (0.0, 1.0, np.zeros(2), 0)
        for f, (S, V) in sorted(fits, key=lambda x: -x[0].weight)[:25]:
            k = f.j if cl[f.j] == b else f.i
            sk, tk = T[k]
            P = corners * sk + tk
            ok = [g for g, (S2, V2) in fits if np.abs((S * P + V) - (S2 * P + V2)).max() < 0.03 * W * sk * S]
            w = sum(g.inliers for g in ok)
            if w > best[0]:
                best = (w, S, V, len(ok))
        _, S, V, support = best
        if support < max(1, 0.3 * len(fits)):
            continue
        if support == 1 and e.inliers < 60 and all(f.j - f.i > 3 for f, _ in fits):
            continue
        for k in mem[b]:
            s, t = T[k]
            T[k] = (S * s, S * t + V)
            cl[k] = a
        mem[a] += mem.pop(b)
    return [_refine(sorted(v), T, E, runs) for v in sorted(mem.values(), key=min)]


def _refine(c: list[int], T: dict, E: list[Edge], runs: list[Run]) -> Board:
    """Least squares over all matches of one board: a scale and a shift per view."""
    ix = {v: q for q, v in enumerate(c)}
    m = len(c)
    q0 = max(range(m), key=lambda q: runs[c[q]].n)
    s0, t0 = T[c[q0]]
    X = np.array([[T[k][0] / s0, *((T[k][1] - t0) / s0)] for k in c])
    if m == 1:
        return Board(c, X[:, 0], X[:, 1:])
    I, L, w0 = [], [], []
    for e in E:
        if e.i not in ix or e.j not in ix:
            continue
        i, j = ix[e.i], ix[e.j]
        u = 1 / min(X[i, 0], X[j, 0])
        if np.median(np.abs((e.p * X[i, 0] + X[i, 1:]) - (e.q * X[j, 0] + X[j, 1:]))) * u > 40:
            continue
        o = np.ones(len(e.p))
        for d in (0, 1):
            I.append(np.tile([3 * i, 3 * i + 1 + d, 3 * j, 3 * j + 1 + d], (len(e.p), 1)))
            L.append(np.stack([e.p[:, d], o, -e.q[:, d], -o], 1))
            w0.append(o * u)
    if not I:
        return Board(c, X[:, 0], X[:, 1:])
    I, L, w0 = np.concatenate(I), np.concatenate(L), np.concatenate(w0)
    Z = X.ravel().copy()
    fr = np.setdiff1d(np.arange(3 * m), [3 * q0, 3 * q0 + 1, 3 * q0 + 2])
    for _ in range(6):
        w = w0**2 / (1 + ((L * Z[I]).sum(1) * w0 / 2) ** 2)
        G = np.zeros((3 * m, 3 * m))
        lw = L * w[:, None]
        for u in range(4):
            for v in range(4):
                np.add.at(G, (I[:, u], I[:, v]), lw[:, u] * L[:, v])
        try:
            Z[fr] = np.linalg.solve(G[np.ix_(fr, fr)] + 1e-9 * np.eye(len(fr)), -G[fr, 3 * q0])
        except np.linalg.LinAlgError:
            return Board(c, X[:, 0], X[:, 1:])
    Z = Z.reshape(m, 3)
    if (Z[:, 0] < 0.5 * X[:, 0].min()).any():  # never let the fit collapse
        Z = X
    return Board(c, Z[:, 0], Z[:, 1:])


def align(runs: list[Run], store: ViewStore, size: tuple[int, int], job: Job) -> tuple[list[Board], list[Edge], list[Feat]]:
    F = job.map(lambda r: features(*store.load(r.id)), runs, label="views read")
    pairs = candidates(F, job)
    old = cv2.getNumThreads()
    cv2.setNumThreads(1)
    try:
        found = job.map(lambda p: match(p[0], p[1], F[p[0]], F[p[1]]), pairs, label="pairs compared")
    finally:
        cv2.setNumThreads(old)
    edges = [e for e in found if e]
    return group(len(runs), runs, edges, size), edges, F


def hidden_boxes(edges: list[Edge], F: list[Feat], runs: list[Run], zones: dict[int, np.ndarray], size: tuple[int, int]) -> dict[int, np.ndarray]:
    """Finds opaque things fixed to the screen: a white card behind the presenter, a toolbar.

    If view j shows text at a spot and view i, lined up with it, shows empty paper there, something covers view i.
    One pair proves little. The same spot failing in most pairs does. Returns a full-size mask per layout.
    """
    W, H = size
    out: dict[int, np.ndarray] = {}
    miss: dict[int, np.ndarray] = {}
    seen: dict[int, np.ndarray] = {}
    stuck: dict[int, np.ndarray] = {}
    both: dict[int, np.ndarray] = {}
    moved: dict[int, int] = {}
    use = [e for e in edges if trusted(e, W) and (abs(e.s - 1) > 0.08 or np.abs(e.t).max() > 0.06 * W)]
    per: dict[int, int] = {}
    for e in sorted(use, key=lambda e: -e.weight):
        for i, j, M in ((e.i, e.j, _aff(1 / e.s, -e.t / e.s, F[e.i].f)), (e.j, e.i, _aff(e.s, e.t, F[e.i].f))):
            lay = runs[i].layout
            if per.get(lay, 0) > 160:
                continue
            per[lay] = per.get(lay, 0) + 1
            A, B = F[i], F[j]
            h, w = A.shape
            ag, bg = A.g, B.g
            if lay not in miss:
                miss[lay], seen[lay], stuck[lay], both[lay] = (np.zeros((h, w), np.float32) for _ in range(4))
                moved[lay] = 0
            b = cv2.warpAffine(bg, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
            ok = (cv2.warpAffine(B.ok, M, (w, h), flags=cv2.INTER_NEAREST) > 0) & (A.ok > 0)
            want = (ink(b) > 0) & ok
            flat = cv2.dilate(A.ink, np.ones((9, 9), np.uint8)) == 0
            seen[lay] += want
            miss[lay] += want & flat
            stuck[lay] += (cv2.absdiff(ag, bg) < 9) & (cv2.absdiff(ag, b) > 34) & ok
            both[lay] += ok
            moved[lay] += 1
    cards: dict[int, tuple[int, int, int, int]] = {}
    bars: dict[int, np.ndarray] = {}
    for lay, n in moved.items():
        h, w = miss[lay].shape
        if n >= 6:  # toolbars: same pixels on screen although the board moved underneath
            rate = (stuck[lay] >= 4) & (stuck[lay] > 0.55 * both[lay])
            bar = cv2.morphologyEx(rate.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 41), np.uint8))
            c, _, st, _ = cv2.connectedComponentsWithStats(bar)
            m = np.zeros((h, w), np.uint8)
            for k in range(1, c):
                x, y, bw, bh, a = st[k]
                if a < 0.004 * h * w or a < 0.5 * bw * bh:
                    continue
                if y + bh > h - 16 and bw > 0.3 * w and bh < 0.2 * h:
                    m[y:, :] = 1
                elif y < 12 and bw > 0.3 * w and bh < 0.2 * h:
                    m[: y + bh, :] = 1
                elif (x < 12 or x + bw > w - 12) and bh > 0.3 * h and bw < 0.2 * w:
                    m[:, (0 if x < 12 else x) : (x + bw if x < 12 else w)] = 1
            if m.any():
                bars[lay] = m
        z = zones.get(lay)
        if z is not None and z.any():
            zs = cv2.resize(z.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
            box = _card(miss[lay], seen[lay], zs)
            if box:
                cards[lay] = box
    h, w = next(iter(F)).shape if F else (1, 1)
    for lay, z in zones.items():
        full = np.zeros((h, w), np.uint8)
        # a stretch without scrolling can't prove anything by itself; a neighbour with the same arrangement can
        near = sorted((k for k in {*cards, *bars} if k == lay or (z.any() and zones[k].any() and _same_place(z, zones[k]))), key=lambda k: abs(k - lay))
        card = next((cards[k] for k in near if k in cards and (k == lay or not _writing_in(cards[k], lay, F, runs, z))), None)
        bar = next((bars[k] for k in near if k in bars), None)
        if card:
            full[card[1] : card[3], card[0] : card[2]] = 1
        if bar is not None:
            full |= bar
        if full.any():
            full = cv2.dilate(full, np.ones((3, 3), np.uint8))
            out[lay] = cv2.resize(full, (W, H), interpolation=cv2.INTER_NEAREST) > 0
    return out


def _writing_in(box: tuple[int, int, int, int], lay: int, F: list[Feat], runs: list[Run], zone: np.ndarray) -> bool:
    """Slides of this stretch show writing inside the box, next to the presenter. Then nothing opaque can be there."""
    r = (slice(box[1], box[3]), slice(box[0], box[2]))
    mine = [F[q.id] for q in runs if q.layout == lay and q.steady]
    if not mine:
        return False
    h, w = mine[0].shape
    free = cv2.dilate(cv2.resize(zone.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST), np.ones((w // 40,) * 2, np.uint8))[r] == 0
    if free.sum() < 0.04 * free.size:  # the presenter fills the box; their outline proves nothing
        free = np.ones_like(free)
    hits = [((f.ink[r] > 0) & free).sum() > 0.03 * max(1, ((f.ok[r] > 0) & free).sum()) for f in mine]
    return sum(hits) >= max(1, 0.25 * len(hits))


def _same_place(a: np.ndarray, b: np.ndarray) -> bool:
    return bool((a & b).sum() > 0.7 * min(a.sum(), b.sum()) and 0.35 < a.sum() / b.sum() < 2.9)


def _aff(s: float, t: np.ndarray, f: float) -> np.ndarray:
    return np.float32([[s, 0, t[0] / f], [0, s, t[1] / f]])


def _card(miss: np.ndarray, seen: np.ndarray, zone: np.ndarray) -> tuple[int, int, int, int] | None:
    """The rectangle around the presenter in which text goes missing."""
    h, w = miss.shape
    ys, xs = np.where(zone)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    g = int(0.16 * w)
    X0, Y0, X1, Y1 = max(0, x0 - g), max(0, y0 - g), min(w, x1 + g), min(h, y1 + g)
    m, s = cv2.blur(miss, (5, 5))[Y0:Y1, X0:X1], cv2.blur(seen, (5, 5))[Y0:Y1, X0:X1]
    gone = (s > 0.12) & (m > 0.72 * s) & (miss[Y0:Y1, X0:X1] >= 2)
    inside = ~zone[Y0:Y1, X0:X1]
    if (gone & inside).sum() < 0.0007 * h * w:
        return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx((gone | zone[Y0:Y1, X0:X1]).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8)))
    k = np.bincount(lab[zone[Y0:Y1, X0:X1]], minlength=n)
    k[0] = 0
    if not k.any():
        return None
    x, y, bw, bh, _ = st[int(k.argmax())]
    a = (X0 + int(x), Y0 + int(y), X0 + int(x + bw), Y0 + int(y + bh))
    # text that is visible inside the rectangle proves there is no card
    r = (slice(a[1], a[3]), slice(a[0], a[2]))
    out = ~zone[r]
    total, lost = (seen[r] * out).sum(), (miss[r] * out).sum()
    if total < 20 or lost < 0.6 * total:
        return None
    # snap to the picture edge it sits on
    x0, y0, x1, y1 = a
    return (0 if x0 < 0.03 * w else x0), (0 if y0 < 0.03 * h else y0), (w if x1 > 0.97 * w else x1), (h if y1 > 0.97 * h else y1)
