"""From a video to a list of clean pages."""

from __future__ import annotations

import hashlib
import os
import pickle
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import erased, media, ocr, paper, presenter, register, segment, views
from .compose import Canvas, compose
from .job import Job, UserError
from .model import Page, Project, Store

STAGES = [("download", "Getting the video"), ("read", "Reading the video"), ("model", "Getting the presenter model"), ("slides", "Finding the slides"), ("clean", "Removing the presenter"),
          ("match", "Matching repeated slides"), ("stitch", "Putting the boards together"), ("recover", "Recovering hidden text"), ("erased", "Looking for erased notes"), ("finish", "Naming and sorting pages")]
BRIEF = 6.0  # seconds; slides shown for less are set aside


@dataclass
class Draft:
    """A page on its way: where it sits on which board."""

    board: int
    cut: paper.Cut


def run(p: Project, store: Store, job: Job) -> Project:
    """Runs everything. Raises UserError, Cancelled or an ordinary exception; the caller records the outcome."""
    root = store.dir(p.id)
    work = root / "work"
    again = bool(os.environ.get("BOARDLIFT_RESUME"))  # carry on with finished views and matches of an interrupted run
    if not again:
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    times: dict[str, float] = {}
    mark = [t0, ""]

    def stage(name: str, detail: str = "") -> None:
        now = time.monotonic()
        if mark[1]:
            times[str(mark[1])] = round(now - float(mark[0]), 1)
        mark[0], mark[1] = now, name
        job.start(name, detail)

    o = p.options
    # ---- video
    stage("download")
    if media.is_url(p.source):
        have = Path(p.video.get("path") or "")
        v = media.Video(**p.video) if p.video and have.is_file() else media.download(p.source, root / "video", job)
        p.title = v.title or p.title
    else:
        v = media.probe(p.source)
    if v.duration and v.duration < 2:
        raise UserError("This video is too short to have slides.")
    media.find_bars(v)
    p.video = v.json()
    store.save(p)
    job.emit("meta", title=p.title, duration=v.duration)
    W, H = v.size
    if W < 480:
        job.emit("warn", text="This video is very small. Text may come out blurred.")

    # ---- frames
    stage("read")
    step = max(o.step, v.duration / 9000)  # keeps memory flat on 12-hour streams
    if v.duration < 240:
        step = min(step, 1.5)
    s = segment.ingest(v, step, work / "frames", job)

    # ---- where the presenter sits
    layouts = segment.find_layouts(s.small, job)
    masker = None
    if o.presenter:
        cams = segment.find_cams(s.small, job)
        if cams or any(x.zone.any() for x in layouts):
            stage("model")
            presenter.fetch_model(job)
            masker = presenter.Masker(threads=2 if job.gentle else 4)
            k = W / s.small.shape[2]
            real = []
            for a, b, box in cams:
                have = [i for i in range(a, b + 1) if s.path(i).exists()]
                some = [s.load(have[int(q)]) for q in np.unique(np.linspace(0, len(have) - 1, 8).astype(int))] if have else []
                if presenter.is_webcam(tuple(int(q * k) for q in box), some, masker):  # type: ignore[arg-type]
                    real.append((a, b, box))
            layouts = segment.with_cams(layouts, real, s.small)
            for x in layouts:
                if x.cam:
                    x0, y0, x1, y1 = (int(q * k) for q in x.cam)
                    x.overlay = np.zeros((H, W), bool)
                    x.overlay[y0:y1, x0:x1] = True

    # ---- the views
    stage("slides")
    runs = segment.find_runs(s, layouts, step, job)
    if o.detail != "fast":
        runs = segment.refine(v, runs, s, layouts, job)
    else:
        for r in runs:
            r.steady = r.n >= 2
    shots: list[list[np.ndarray]] = []
    for i in range(len(layouts)):
        mine = [r for r in runs if r.layout == i and r.steady]
        shots.append([s.load(mine[int(k)].frames[-1]) for k in np.unique(np.linspace(0, len(mine) - 1, 9).astype(int))] if mine else [])
    zoned = float(np.mean([x.zone.mean() for x in layouts]))
    if masker:
        some = [f for x in shots for f in x]
        zoned = max(zoned, presenter.crowd(some[:: max(1, len(some) // 7)], masker))
    # the room behind a webcam picture and the like. Someone who is to stay in the picture isn't hiding anything
    for x, f in zip(layouts, shots, strict=True):
        if o.presenter and x.zone.any() and x.overlay is None:
            box = x.box((H, W))
            people = np.logical_or.reduce([masker(im, box) for im in f]) if masker and box and f else None
            x.overlay = presenter.static_overlay(f, x.zone, (H, W), people)
    del shots

    # ---- clean views
    stage("clean")
    if again:
        _check_same(work, repr((v.size, [(r.t0, r.t1, r.frames, r.layout) for r in runs], bool(masker))))
    vs = views.ViewStore(work / "views")
    views.build(runs, s, layouts, masker, vs, job)

    # ---- same board?
    stage("match")
    done = work / "match.pkl"
    if again and done.is_file():
        boards, over = pickle.loads(done.read_bytes())
    else:
        boards, edges, feats = register.align(runs, vs, (W, H), job)
        over = register.hidden_boxes(edges, feats, runs, {i: x.zone if o.presenter else np.zeros_like(x.zone) for i, x in enumerate(layouts)}, (W, H))
        del edges, feats
        if again:
            done.write_bytes(pickle.dumps((boards, over)))
    for i, m in over.items():
        layouts[i].overlay = m if layouts[i].overlay is None else layouts[i].overlay | m
    overlays = {i: x.overlay for i, x in enumerate(layouts) if x.overlay is not None}

    if os.environ.get("BOARDLIFT_KEEP"):  # for working on the later stages without doing the early ones again
        (work / "state.pkl").write_bytes(pickle.dumps((p, s, runs, layouts, boards, over, v)))

    # ---- boards and pages
    stage("stitch")
    maker = Maker(p, root, s, runs, layouts, boards, vs, overlays, v)

    def show(pg: Page) -> None:
        if pg.include:
            job.emit("page", page=pg.id, t=pg.t, erased=pg.kind == "erased", count=sum(x.include for x in maker.pages))

    job.map(lambda q: [show(x) for x in maker.board(q)], range(len(boards)), workers=min(3, job.workers), label="boards")

    # ---- what is still covered?
    if o.recover and masker and o.detail != "fast":
        stage("recover")
        bad = sorted({maker.of[pg.id].board for pg in maker.pages if not pg.checked and pg.include})
        budget = 240.0 if o.detail == "thorough" else 60.0

        def again(q: int) -> tuple[int, int]:
            mine = [runs[k] for k in boards[q].views if runs[k].steady and layouts[runs[k].layout].zone.any()]
            return q, views.recover(v, mine, layouts, masker, vs, job, budget) if mine else 0

        # decoding runs in parallel, the network takes turns
        gained = dict(job.map(again, bad, workers=min(4, job.workers), label="pages with covered text"))
        for q, px in gained.items():
            if px:
                maker.redo(q, px)

    if o.erased:
        stage("erased")
        for m in erased.find(boards, maker.canvas, {maker.of[x.id].board for x in maker.pages if x.include}, runs, s, layouts, vs, v, masker, job):
            job.tick()
            pg = maker.moment(m, masker)
            if pg:
                show(pg)

    # ---- tidy up the list
    stage("finish")
    maker.finish(job)
    p.pages = maker.pages
    times[str(mark[1])] = round(time.monotonic() - float(mark[0]), 1)
    p.stats = {"seconds": round(time.monotonic() - t0, 1), "stages": times, "views": len(runs), "boards": len(boards), "samples": len(s.ts), "gpu": bool(masker and masker.gpu), "presenter": round(zoned, 3), "ocr": ocr.engine()}
    if not any(x.include for x in p.pages):
        for x in p.pages:
            x.include, x.reason = True, ""
    if not p.pages:
        raise UserError("No slides or writing were found. Boardlift needs a video that shows a screen, slides or a digital board for a few seconds at a time.")
    if zoned > 0.25:
        p.stats["warning"] = "People fill a large part of this video. Boardlift works best when slides fill the screen."
    if not os.environ.get("BOARDLIFT_KEEP"):
        shutil.rmtree(work, ignore_errors=True)
    store.save(p)
    return p


def _check_same(work: Path, facts: str) -> None:
    """Earlier results only fit if this run cut the video in the same places."""
    key, f = hashlib.sha256(facts.encode()).hexdigest(), work / "same.txt"
    if not f.is_file() or f.read_text() != key:
        shutil.rmtree(work / "views", ignore_errors=True)
        (work / "match.pkl").unlink(missing_ok=True)
        f.write_text(key)


def clean_up(root: Path) -> None:
    """Throws away half-finished work; the downloaded video stays, so trying again is quick."""
    for d in ("work", "pages"):
        shutil.rmtree(root / d, ignore_errors=True)


class Maker:
    """Turns boards into pages and keeps track of which page came from where."""

    def __init__(self, p: Project, root: Path, s: segment.Samples, runs: list[segment.Run], layouts: list[segment.Layout], boards: list[register.Board], vs: views.ViewStore, overlays: dict[int, np.ndarray], v: media.Video):
        self.p, self.s, self.runs, self.layouts, self.boards, self.vs, self.over, self.v = p, s, runs, layouts, boards, vs, overlays, v
        self.size = v.size
        self.dir = root / "pages"
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True)
        self.tmp = root / "work" / "boards"
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.pages: list[Page] = []
        self.of: dict[str, Draft] = {}
        self.meta: dict[int, tuple[float, float, float]] = {}
        self.n = 0
        self.lock = threading.Lock()

    # -- boards on disk, because all of them together don't fit in memory
    def _keep(self, q: int, c: Canvas) -> None:
        cv2.imwrite(str(self.tmp / f"{q}.jpg"), c.im, [cv2.IMWRITE_JPEG_QUALITY, 95])
        cv2.imwrite(str(self.tmp / f"{q}.png"), c.seen.astype(np.uint8) * 255)
        self.meta[q] = (c.z, c.x0, c.y0)

    def canvas(self, q: int) -> Canvas:
        im, m = cv2.imread(str(self.tmp / f"{q}.jpg")), cv2.imread(str(self.tmp / f"{q}.png"), cv2.IMREAD_GRAYSCALE)
        return Canvas(im, m > 127, *self.meta[q])

    def board(self, q: int) -> list[Page]:
        c = compose(self.boards[q], self.runs, self.vs, self.size, self.over)
        if c is None:
            return []
        made = []
        f = float(np.median([c.place(self.boards[q], k)[0] for k in range(len(self.boards[q].views))]))
        view = (self.size[0] * f, self.size[1] * f)
        c.seen &= ~paper.margins(c.im, c.seen, view)
        for cut in paper.split(c.im, c.seen, view):
            for part in self._parts(c, cut):
                pg = self._page(q, c, part)
                if pg:
                    made.append(pg)
        if made:
            self._keep(q, c)
        return made

    def _parts(self, c: Canvas, cut: paper.Cut) -> list[paper.Cut]:
        im, seen = c.im[cut.y0 : cut.y1, cut.x0 : cut.x1], c.seen[cut.y0 : cut.y1, cut.x0 : cut.x1]
        seen = paper.clean_rim(im, seen)
        t = paper.trim(im, seen)
        if t.w < 40 or t.h < 40:
            return []
        im = im[t.y0 : t.y1, t.x0 : t.x1]
        return [paper.Cut(cut.x0 + t.x0 + k.x0, cut.y0 + t.y0 + k.y0, cut.x0 + t.x0 + k.x1, cut.y0 + t.y0 + k.y1) for k in paper.plates(im)]

    def _page(self, q: int, c: Canvas, cut: paper.Cut, pid: str | None = None) -> Page | None:
        raw, seen = c.im[cut.y0 : cut.y1, cut.x0 : cut.x1], c.seen[cut.y0 : cut.y1, cut.x0 : cut.x1]
        seen = paper.clean_rim(raw, seen)
        ink = paper.content(raw, seen)
        if ink < 0.0007:
            return None
        shown = self._shown(q, c, cut)
        if not shown:
            return None
        im = paper.fill(raw, seen)
        score, spots = paper.cut_text(im, seen)
        im = paper.whiten(im)
        h, w = im.shape[:2]
        pid = pid or self._id()
        visits = _visits([(self.runs[k].t0, self.runs[k].t1) for k, _ in shown])
        secs = sum(self.runs[k].seconds for k, _ in shown)
        self._write(pid, im)
        self._write_raw(pid, q, c, cut, shown)
        pg = Page(pid, "slide", "", _main(visits), visits[-1][1], round(secs, 1), f"{pid}.jpg", w, h, visits=visits, views=len(shown), hidden=round(score, 4), spots=[[round(a / b, 4) for a, b in zip(x, (w, h, w, h), strict=True)] for x in spots])
        calm = sum(self.runs[k].seconds for k, _ in shown if self.runs[k].steady)
        if secs < BRIEF and ink < 0.004:  # an empty screen, a menu, a lone cursor
            return None
        if self._is_card(raw, seen, ink, max(b - a for a, b in visits)):
            pg.include, pg.reason = False, "Title card"
        elif secs < BRIEF and calm < BRIEF:
            pg.include, pg.reason = False, f"Only on screen for {max(1, round(secs))} s"
        elif min(cut.w / self.size[0], cut.h / self.size[1]) < 0.09 * c.place(self.boards[q], 0)[0]:
            pg.include, pg.reason = False, "Only a narrow strip"
        with self.lock:
            self.of[pid] = Draft(q, cut)
            old = next((i for i, x in enumerate(self.pages) if x.id == pid), None)
            if old is None:
                self.pages.append(pg)
            else:
                self.pages[old] = pg
        return pg

    def _is_card(self, im: np.ndarray, seen: np.ndarray, ink: float, secs: float) -> bool:
        """A chapter title: few, huge letters for a few seconds."""
        if secs > 12:
            return False
        small = cv2.resize(im, (960, max(2, round(960 * im.shape[0] / im.shape[1]))), interpolation=cv2.INTER_AREA)
        _, _, st, _ = cv2.connectedComponentsWithStats(paper.strokes(small).astype(np.uint8))
        tall = st[1:, 3][st[1:, 3] >= 6]
        t = paper.text_height(small)
        return len(st) < 60 and (t == 0 or t > 24 or (len(tall) > 0 and float(np.percentile(tall, 80)) > 45))

    def _shown(self, q: int, c: Canvas, cut: paper.Cut) -> list[tuple[int, float]]:
        """Views in which a good part of this page was on screen."""
        b = self.boards[q]
        W, H = self.size
        out = []
        for k, v in enumerate(b.views):
            f, x, y = c.place(b, k)
            w, h = min(cut.x1, x + W * f) - max(cut.x0, x), min(cut.y1, y + H * f) - max(cut.y0, y)
            if w <= 0 or h <= 0:
                continue
            share = w * h / min(cut.w * cut.h, W * H * f * f)
            if share > 0.4:
                out.append((v, w * h / (cut.w * cut.h)))
        return out

    def _write(self, pid: str, im: np.ndarray) -> None:
        cv2.imwrite(str(self.dir / f"{pid}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 92])
        h, w = im.shape[:2]
        f = 640 / w
        cv2.imwrite(str(self.dir / f"{pid}.thumb.jpg"), cv2.resize(im, (640, max(2, round(h * f))), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR), [cv2.IMWRITE_JPEG_QUALITY, 84])

    def _write_raw(self, pid: str, q: int, c: Canvas, cut: paper.Cut, shown: list[tuple[int, float]]) -> None:
        """The untouched video picture, moved to the same place as the page, for the before/after slider."""
        b = self.boards[q]
        v = max(shown, key=lambda x: (round(x[1], 1), self.runs[x[0]].n))[0]
        r = self.runs[v]
        f, x, y = c.place(b, b.views.index(v))
        k = min(1.0, 1600 / cut.w)
        M = np.float32([[f * k, 0, (x - cut.x0) * k], [0, f * k, (y - cut.y0) * k]])
        im = cv2.warpAffine(self.s.load(r.frames[-1]), M, (max(2, int(cut.w * k)), max(2, int(cut.h * k))), flags=cv2.INTER_AREA if f * k < 0.7 else cv2.INTER_LINEAR, borderValue=(58, 52, 48))
        cv2.imwrite(str(self.dir / f"{pid}.raw.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 86])

    def redo(self, q: int, gained: int) -> None:
        """Rebuilds the pages of one board after text was recovered."""
        c = compose(self.boards[q], self.runs, self.vs, self.size, self.over)
        if c is None:
            return
        f = float(np.median([c.place(self.boards[q], k)[0] for k in range(len(self.boards[q].views))]))
        c.seen &= ~paper.margins(c.im, c.seen, (self.size[0] * f, self.size[1] * f))
        self._keep(q, c)
        for pid in [pid for pid, d in self.of.items() if d.board == q]:
            before = next(x for x in self.pages if x.id == pid)
            pg = self._page(q, c, self.of[pid].cut, pid)
            if pg:
                pg.recovered = gained if before.hidden > pg.hidden else 0

    def moment(self, m: erased.Moment, masker: presenter.Masker | None) -> Page | None:
        """A page for something that was wiped off: the picture as it was at its fullest."""
        im = media.still(self.v, m.t)
        if im is None:
            return None
        r = self.runs[m.run]
        lay = self.layouts[r.layout]
        H, W = im.shape[:2]
        seen = np.ones((H, W), bool)
        box = lay.box((H, W))
        if box and masker:
            seen &= ~masker(im, box)
        if lay.overlay is not None:
            seen &= ~lay.overlay
        # where the presenter stood, the clean view of the same moment usually knows more
        vim, vseen = self.vs.load(r.id)
        use = ~seen & vseen
        if lay.overlay is not None:
            use &= ~lay.overlay
        im = im.copy()
        im[use] = vim[use]
        seen |= use
        e = max(4, W // 210)
        seen[:e], seen[-e:], seen[:, :e], seen[:, -e:] = False, False, False, False
        seen &= ~paper.margins(im, seen)
        cuts = paper.split(im, seen)
        x0, y0, x1, y1 = (int(a * b) for a, b in zip(m.box, (W, H, W, H), strict=True))
        cut = max(cuts, key=lambda c: max(0, min(c.x1, x1) - max(c.x0, x0)) * max(0, min(c.y1, y1) - max(c.y0, y0)))
        part, ps = im[cut.y0 : cut.y1, cut.x0 : cut.x1], paper.clean_rim(im[cut.y0 : cut.y1, cut.x0 : cut.x1], seen[cut.y0 : cut.y1, cut.x0 : cut.x1])
        t = paper.trim(part, ps)
        part, ps = part[t.y0 : t.y1, t.x0 : t.x1], ps[t.y0 : t.y1, t.x0 : t.x1]
        if min(part.shape[:2]) < 60:
            return None
        out = paper.fill(part, ps)
        score, spots = paper.cut_text(out, ps)
        out = paper.whiten(out)
        pid = self._id()
        self._write(pid, out)
        full = media.still(self.v, m.t)
        assert full is not None
        cv2.imwrite(str(self.dir / f"{pid}.raw.jpg"), full[cut.y0 + t.y0 : cut.y0 + t.y1, cut.x0 + t.x0 : cut.x0 + t.x1], [cv2.IMWRITE_JPEG_QUALITY, 86])
        h, w = out.shape[:2]
        pg = Page(pid, "erased", "", m.t, r.t1, 0, f"{pid}.jpg", w, h, visits=[[m.t, r.t1]], hidden=round(score, 4), spots=[[round(a / b, 4) for a, b in zip(x, (w, h, w, h), strict=True)] for x in spots])
        self.of[pid] = Draft(m.board, paper.Cut(0, 0, w, h))
        self.pages.append(pg)
        return pg

    def _id(self) -> str:
        with self.lock:
            self.n += 1
            return f"p{self.n:04d}"

    # -- the finished list
    def finish(self, job: Job) -> None:
        self._drop_doubles(job)
        chapters = sorted(self.v.chapters, key=lambda c: c["start"])

        def name(pg: Page) -> None:
            im = cv2.imread(str(self.dir / pg.file))
            lines = ocr.read(im if im.shape[1] <= 2600 else cv2.resize(im, (2600, round(im.shape[0] * 2600 / im.shape[1])), interpolation=cv2.INTER_AREA))
            k = min(1.0, 2600 / im.shape[1])
            pg.title = ocr.title(lines, int(im.shape[1] * k), int(im.shape[0] * k))
            pg.text = "\n".join(" ".join(w.text for w in ln) for ln in lines)[:6000]

        job.map(name, self.pages, workers=min(4, job.workers), label="pages")
        for pg in self.pages:
            mine = [c for c in chapters if c["start"] <= pg.t + 1]
            pg.section = mine[-1]["title"] if mine else ""
        parent = {d.board: next((x for x in self.pages if x.kind == "slide" and self.of[x.id].board == d.board), None) for d in self.of.values()}
        for pg in sorted(self.pages, key=lambda x: x.t):
            if pg.kind == "erased":
                up = parent.get(self.of[pg.id].board)
                pg.title = f"Erased notes: {up.title}" if up and up.title else "Erased notes"
            elif not pg.title:
                pg.title = pg.section or f"Board at {segment.clock(pg.t)}"
        # an erased note belongs right behind the page it was on
        def place(pg: Page) -> tuple[float, int, float]:
            up = parent.get(self.of[pg.id].board) if pg.kind == "erased" else None
            return (up.t, 1, pg.t) if up else (pg.t, 0, pg.t)
        self.pages.sort(key=place)

    def _drop_doubles(self, job: Job) -> None:
        """Pages whose content is completely on another page, e.g. the first half of a board or a header peeking in."""
        pg = [x for x in self.pages if x.kind == "slide"]
        if len(pg) < 2:
            return

        def feat(x: Page) -> register.Feat:
            im = cv2.imread(str(self.dir / x.file))
            return register.features(im, np.ones(im.shape[:2], bool), 1500)
        F = job.map(feat, pg)
        gone: set[str] = set()
        for i, j in register.candidates(F, job, top=6, near=0):
            a, b = pg[i], pg[j]
            if a.id in gone or b.id in gone:
                continue
            e = register.match(i, j, F[i], F[j])
            if not e or e.inliers < 18:
                continue
            ab = self._inside(F[i], F[j], e, True)
            ba = self._inside(F[i], F[j], e, False)
            if max(ab, ba) < 0.93:
                continue
            small, big = (a, b) if ab >= ba else (b, a)
            small.include, small.reason = False, "Already on another page"
            gone.add(small.id)
            big.visits = _visits([tuple(x) for x in [*big.visits, *small.visits]])
            big.t, big.until = _main(big.visits), big.visits[-1][1]

    @staticmethod
    def _inside(A: register.Feat, B: register.Feat, e: register.Edge, first: bool) -> float:
        """How much of one page's ink is also on the other, counting everything, not just the overlap."""
        s, t = e.s, e.t
        if first:  # page i drawn into page j
            src, dst, M = A, B, np.float32([[s * A.f / B.f, 0, t[0] / B.f], [0, s * A.f / B.f, t[1] / B.f]])
            total = A.ink.sum()
            back = cv2.warpAffine(cv2.dilate(dst.ink, np.ones((5, 5), np.uint8)), M, src.shape[::-1], flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP)
            return float((src.ink & back).sum() / max(1, total))
        src, dst = B, A
        M = np.float32([[A.f / B.f * s, 0, t[0] / B.f], [0, A.f / B.f * s, t[1] / B.f]])
        back = cv2.warpAffine(cv2.dilate(dst.ink, np.ones((5, 5), np.uint8)), M, src.shape[::-1], flags=cv2.INTER_NEAREST)
        return float((src.ink & back).sum() / max(1, src.ink.sum()))


def _main(visits: list[list[float]]) -> float:
    """When a page is really taught. Teachers flash slides in the introduction; that shouldn't decide the order."""
    longest = max(b - a for a, b in visits)
    return next(a for a, b in visits if b - a >= min(0.3 * longest, 20))


def _visits(spans: list[tuple[float, float]], gap: float = 6.0) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [[round(a, 2), round(b, 2)] for a, b in out]
