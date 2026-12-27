"""Boardlift inside a web page.

The pipeline is the same Python as in the desktop app. Three things a browser does differently are swapped here:
reading the video, running the presenter model, and reading text. Each becomes a question to the helper (helper.js).
"""

from __future__ import annotations

import concurrent.futures as futures
import json
import os
import sys
import time
from pathlib import Path

os.environ["BOARDLIFT_RESUME"] = "1"
sys.path.insert(0, "/lib/boardlift")


class OneByOne:
    """A pool of one. There are no threads here, so work is simply done when it is handed in."""

    def __init__(self, *_a, **_k): ...
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def submit(self, fn, *a, **k):
        f = futures.Future()
        try:
            f.set_result(fn(*a, **k))
        except BaseException as e:
            f.set_exception(e)
        return f

    def map(self, fn, *its):
        return map(fn, *its)


futures.ThreadPoolExecutor = OneByOne

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from boardlift.core import job as jobs  # noqa: E402
from boardlift.core import media, ocr, pipeline, presenter, register, segment  # noqa: E402
from boardlift.core.job import Job, UserError  # noqa: E402
from boardlift.core.model import Options, Page, Project, Store  # noqa: E402

ask = tell = near = None  # set by engine.js
NOW: dict = {}  # the options of the running job
SEEN: dict = {}  # words already read, so saving the PDF doesn't read every page again


def get(op: str, args: dict | None = None, data=None) -> tuple[dict, bytes]:
    if data is not None:  # JavaScript copies plain memory, so the values have to lie there in reading order
        data = np.ascontiguousarray(data)
    head, body = ask(op, json.dumps(args or {}), data)
    d = json.loads(head)
    if d.get("error"):
        raise Trouble(d["error"], d.get("detail", ""))
    return d, body.to_bytes() if hasattr(body, "to_bytes") else bytes(body)


class Trouble(UserError):
    """A problem the page has its own words for."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code} | {detail}" if detail else code)
        self.code, self.detail = code, detail


_blur = cv2.GaussianBlur


def soft(im, size, sigma, *a, **k):
    """A wide blur has no fine detail left, so it is worked out on a smaller copy. Many times faster here, where the
    ordinary one took a quarter of all the time; pictures differ by a level or two."""
    if tuple(size) != (0, 0) or sigma < 5 or im.dtype != np.uint8 or a or k or min(im.shape[:2]) < 64:
        return _blur(im, size, sigma, *a, **k)
    f = max(2, int(sigma / 3.6))
    h, w = im.shape[:2]
    H, W = -(-h // f) * f, -(-w // f) * f
    if (h, w) != (H, W):
        im = cv2.copyMakeBorder(im, 0, H - h, 0, W - w, cv2.BORDER_REFLECT_101)
    # shrinking and growing blur a little themselves
    left = (sigma**2 - (f * f - 1) / 12 - f * f / 6) ** 0.5 / f
    small = _blur(cv2.resize(im, (W // f, H // f), interpolation=cv2.INTER_AREA), (0, 0), left)
    return cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)[:h, :w]


cv2.GaussianBlur = soft


# ---------------------------------------------------------------------------------------------- the video
def probe(_path) -> media.Video:
    d, _ = get("probe")
    return media.Video("video", d["width"], d["height"], d["duration"], d.get("fps") or 0.0, d.get("codec") or "", d.get("title") or "")


def frames(video, args: dict, job, w: int, h: int):
    size = w * h * 3 // 2
    here = {"id": get("open", args)[0]["id"]}
    try:
        while True:
            d, b = get("next", here)
            for i, t in enumerate(d["times"]):
                yield t, np.frombuffer(b, np.uint8, size, i * size).reshape(h * 3 // 2, w)
                job.tick()
            if d["end"]:
                break
    finally:
        get("close", here)


def place(video) -> dict:
    w, h = video.size
    return {"w": w, "h": h, "crop": video.crop}


def sample(video, step, job):
    n = 0
    for x in frames(video, {**place(video), "kind": "sample", "step": step}, job, *video.size):
        n += 1
        yield x
    if n == 0:
        raise Trouble("no-pictures")


def window(video, start, end, fps, job, crop=None, quick=True):
    w, h = video.size
    x, y, cw, ch = crop or (0, 0, w, h)
    a = {**place(video), "kind": "window", "start": max(0, start), "end": max(start + 0.05, end), "fps": fps, "part": [x, y, cw, ch]}
    for _, f in frames(video, a, job, cw, ch):
        yield f


def still(video, t):
    w, h = video.size
    d, b = get("still", {**place(video), "t": t})
    return media.bgr(np.frombuffer(b, np.uint8).reshape(h * 3 // 2, w)) if d["ok"] else None


def greys(video, times, w, h):
    d, b = get("greys", {"times": [float(t) for t in times], "w": w, "h": h})
    a = np.frombuffer(b, np.uint8)
    return [a[i * w * h : (i + 1) * w * h].reshape(h, w) for i in range(d["n"])]


for name, fn in {"probe": probe, "sample": sample, "window": window, "still": still, "greys": greys}.items():
    setattr(media, name, fn)
segment.sample, segment.window = sample, window
sys.modules["boardlift.core.views"].window = window
sys.modules["boardlift.core.erased"].still = still


# ---------------------------------------------------------------------------------------------- model, text, matching
class Net:
    def run(self, _names, feed):
        x = next(iter(feed.values()))
        _, b = get("mask", None, x)
        return [np.frombuffer(b, np.float32).reshape(1, 1, 320, 320)]


def masker_init(self, threads=4):
    d, _ = get("model")
    self.net, self.name, self.gpu, self.lock = Net(), "x", d["gpu"], jobs.threading.Lock()
    # Without a graphics card one outline can take seconds. Fewer pictures per slide still remove the presenter well;
    # the long search for words they covered would take most of the time and is left out.
    if d["ms"] > 250:
        NOW["options"].recover = False
        segment.KEEP = min(segment.KEEP, 5 if d["ms"] < 1200 else 3)


presenter.Masker.__init__ = masker_init
presenter.fetch_model = lambda job: None

_plain = ocr.read


def read(im):
    key = (im.shape, hash(im[::7, ::5].tobytes()))
    if key not in SEEN:
        SEEN[key] = _plain(im)
    return SEEN[key]


ocr.engine = lambda: "tesseract"
ocr.read = read
ocr._tsv = lambda png, mode: get("text", {"mode": mode}, np.frombuffer(png, np.uint8))[1].decode("utf-8", "replace")


def nearest(a, b):
    r = np.zeros((len(a), 3), np.int32)
    near.best(np.ascontiguousarray(a), np.ascontiguousarray(b), r)
    return r[:, 0], r[:, 1] / register.FINE**2, r[:, 2] / register.FINE**2


register.nearest = nearest


class Index:
    def __init__(self, pick):
        self.pick, self.n = pick, len(pick)
        start = np.concatenate([[0], np.cumsum([len(p) for p in pick])]).astype(np.int32)
        self.look = near.index(np.concatenate(pick), start, int(register.ALIKE * register.FINE**2))

    def votes(self, i):
        out = np.zeros(self.n, np.int32)
        self.look(i, out)
        return out


register.Index = Index


class WebJob(Job):
    """Progress goes to the page. Every now and then the helper is asked whether to wait."""

    def __init__(self, on):
        super().__init__(on)
        self.looked = time.monotonic()

    def tick(self):
        now = time.monotonic()
        if now - self.looked > 0.3:
            get("gate")
            self.looked = time.monotonic()

    @property
    def workers(self):
        return 1


# ---------------------------------------------------------------------------------------------- what the page calls
def run(spec: str) -> str:
    d = json.loads(spec)
    os.environ["BOARDLIFT_HOME"] = "/w"
    if d.get("light"):  # phones and computers with little memory: smaller pictures, fewer of them
        media.MAX_W, segment.KEEP = d.get("width", 960), 5
        sys.modules["boardlift.core.compose"].MAX_AREA = 9e6
    st = Store()
    try:
        p = st.load("job")
    except KeyError:
        (st.root / "job").mkdir(parents=True, exist_ok=True)
        p = Project("job", d["title"], "video", d["created"])
    p.title, p.options = d["title"], Options.of(d["options"])
    NOW["options"] = p.options
    pages = st.dir("job") / "pages"
    sent: set[str] = set()

    def report(e):
        if e["type"] == "page" and e["page"] not in sent:
            sent.add(e["page"])
            tell(json.dumps(e), (pages / f"{e['page']}.thumb.jpg").read_bytes())
        else:
            tell(json.dumps(e), None)

    pipeline.run(p, st, WebJob(report))
    out = p.json()
    for x in p.pages:
        for kind in ("", ".thumb", ".raw"):
            f = pages / f"{x.id}{kind}.jpg"
            if f.is_file():
                tell(json.dumps({"type": "file", "name": f.name}), f.read_bytes())
    return json.dumps(out)


def save_pdf(spec: str) -> bytes:
    from boardlift.core import pdf

    d = json.loads(spec)
    known = Page.__dataclass_fields__
    p = Project("pdf", d["title"], "", 0, pages=[Page(**{k: v for k, v in x.items() if k in known}) for x in d["pages"]])
    root = Path("/pdf")
    out = root / "out.pdf"
    pdf.export(p, root, out, pdf.Layout.of(d["layout"]), WebJob(lambda e: tell(json.dumps(e), None)))
    b = out.read_bytes()
    out.unlink()
    return b


__all__ = ["cv2", "run", "save_pdf"]
