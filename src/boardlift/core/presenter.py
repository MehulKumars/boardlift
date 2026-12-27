"""Finds the person in front of the board, frame by frame, so the pixels behind them can be filled from other moments."""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .job import Job, UserError
from .rgb import top

MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
MODEL_SHA = "01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"
MODEL_MB = 176


def cache_dir() -> Path:
    base = os.environ.get("BOARDLIFT_CACHE") or (os.path.join(os.environ["LOCALAPPDATA"], "Boardlift") if os.environ.get("LOCALAPPDATA") else os.path.expanduser("~/.cache/boardlift"))
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p


def model_path() -> Path:
    return cache_dir() / "u2net_human_seg.onnx"


def model_ready() -> bool:
    return model_path().is_file()


def fetch_model(job: Job) -> Path:
    """One-time download (176 MB), checked against a known hash before it is ever loaded."""
    p = model_path()
    if p.is_file():
        return p
    tmp = p.with_suffix(".part")
    sha = hashlib.sha256()
    try:
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "boardlift"})
        with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
            total, got = int(r.headers.get("Content-Length") or MODEL_MB * 1_000_000), 0
            while b := r.read(1 << 18):
                f.write(b)
                sha.update(b)
                got += len(b)
                job.progress(got, total, f"{got / 1e6:.0f} of {total / 1e6:.0f} MB")
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise UserError("The presenter model couldn't be downloaded. Check your internet, or switch off \"Remove the presenter\".") from e
    if sha.hexdigest() != MODEL_SHA:
        tmp.unlink(missing_ok=True)
        raise UserError("The presenter model arrived damaged. Please try again.")
    tmp.replace(p)
    return p


class Masker:
    """True where a person (or their chair) hides the board."""

    def __init__(self, threads: int = 4):
        import onnxruntime as ort

        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        have = ort.get_available_providers()
        want = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider") if p in have]
        path = str(model_path())
        try:
            self.net = ort.InferenceSession(path, o, providers=[*want, "CPUExecutionProvider"])
            self.net.run(None, {self.net.get_inputs()[0].name: np.zeros((1, 3, 320, 320), np.float32)})
        except Exception:  # a GPU that looks usable but isn't: the CPU always works
            self.net = ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])
        self.name = self.net.get_inputs()[0].name
        self.gpu = self.net.get_providers()[0] != "CPUExecutionProvider"
        self.lock = threading.Lock()  # DirectML crashes when two threads share a session

    def __call__(self, im: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
        x0, y0, x1, y1 = box
        out = np.zeros(im.shape[:2], bool)
        out[y0:y1, x0:x1] = self.crop(im[y0:y1, x0:x1], (x0, y0), im.shape[:2])
        return out

    def crop(self, c: np.ndarray, origin: tuple[int, int], full: tuple[int, int], strict: bool = False) -> np.ndarray:
        """Mask for a part of the picture. `origin` and `full` tell where it sits, so the picture's edges are known."""
        (x0, y0), (H, W) = origin, full
        y1, x1 = y0 + c.shape[0], x0 + c.shape[1]
        out = np.zeros(c.shape[:2], bool)
        if min(c.shape[:2]) < 24:
            return out
        r = cv2.resize(c, (320, 320), interpolation=cv2.INTER_AREA)[:, :, ::-1].astype(np.float32)
        r = (r / max(float(r.max()), 1.0) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
        x = r.transpose(2, 0, 1)[None].astype(np.float32)
        with self.lock:
            o = self.net.run(None, {self.name: x})[0][0, 0]
        if o.max() < 0.6:  # nobody there; scaling the noise up would invent someone
            return out
        # outlines don't need full resolution: half size is four times faster and looks the same after growing
        k = 2 if W >= 1280 else 1
        h, w = (y1 - y0) // k, (x1 - x0) // k
        small = cv2.resize(c, (w, h), interpolation=cv2.INTER_AREA) if k > 1 else c
        net = cv2.resize((o - o.min()) / (np.ptp(o) + 1e-6), (w, h)) > 0.35
        u = (net | _dark_solids(small, W // k)).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(u)
        hits = np.bincount(lab.ravel(), weights=net.ravel(), minlength=n)
        good = np.zeros(n, np.uint8)
        for i in range(1, n):
            bx, by, bw, bh, a = st[i]
            # a person is cut off by the edge of the picture, or is clearly what the network saw
            touches = (by + bh) * k + y0 >= H - 14 or bx * k + x0 <= 8 or (bx + bw) * k + x0 >= W - 8 or by * k + y0 <= 8
            if a * k * k > 0.0014 * H * W and (touches or hits[i] > 0.6 * a):
                good[i] = 1
        if good.any():  # a waving hand, cut off from the body by the sleeve or the edge of the cut-out
            near = cv2.dilate(good[lab], np.ones((W // k // 12 | 1,) * 2, np.uint8)) > 0
            for i in range(1, n):
                bx, by, bw, bh, a = st[i]
                if not good[i] and a * k * k > 0.00015 * H * W and hits[i] > 0.6 * a and near[by : by + bh, bx : bx + bw].any():
                    good[i] = 1
        keep = good[lab]
        m = max(3, W // k // 62) | 1
        keep = cv2.morphologyEx(keep, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (m, m)))
        ct, _ = cv2.findContours(keep, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        keep[:] = 0
        cv2.drawContours(keep, ct, -1, 1, -1)
        # a hand in front of the body can leave a pocket in the outline. Anything in there that isn't paper belongs to them
        if keep.any() and (keep == 0).any():
            p = W // k // 30 | 1
            pocket = (cv2.morphologyEx(cv2.copyMakeBorder(keep, p, p, p, p, cv2.BORDER_CONSTANT), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (p, p)))[p:-p, p:-p] > 0) & (keep == 0)
            if pocket.any():
                ground = np.median(small[keep == 0].reshape(-1, 3), 0)
                keep |= (pocket & (top(np.abs(cv2.blur(small, (7, 7)).astype(np.float32) - ground)) > 40)).astype(np.uint8)
        g = max(3, W // k // (150 if strict else 90)) | 1
        keep = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (g, g)))
        return cv2.resize(keep, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST) > 0


def _dark_solids(c: np.ndarray, W: int) -> np.ndarray:
    """Chairs and dark clothes. Text strokes are far too thin to survive the opening."""
    g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
    if np.median(g) < 110:  # dark board: everything is dark, leave it to the network
        return np.zeros(g.shape, bool)
    k = max(5, W // 77) | 1
    return cv2.morphologyEx((g < 95).astype(np.uint8), cv2.MORPH_OPEN, np.ones((k, k), np.uint8)) > 0


def static_overlay(frames: list[np.ndarray], zone: np.ndarray, full: tuple[int, int], people: np.ndarray | None = None) -> np.ndarray | None:
    """Parts next to the presenter that stay the same while the slides change: the room behind a webcam picture, a round camera bubble.

    `frames` should show different slides. `people` marks the presenter: their shirt and chair also stay the same.
    """
    if len(frames) < 4:
        return None
    H, W = full
    z = cv2.resize(zone.astype(np.uint8), (W // 4, H // 4), interpolation=cv2.INTER_NEAREST)
    near = cv2.dilate(z, np.ones((max(3, H // 4 // 7),) * 2, np.uint8)) > 0
    st = np.stack([cv2.resize(f, (W // 4, H // 4), interpolation=cv2.INTER_AREA) for f in frames]).astype(np.float32)
    med = np.median(st, 0)
    # a webcam room has noise and texture, so compare with the median and accept small wobble
    same = (np.abs(st - med).max(3) < 16).mean(0) > 0.8
    paper = np.median(st[:, ~near].reshape(-1, 3), 0) if (~near).any() else np.array([255.0] * 3)
    other = top(np.abs(med - paper)) > 26
    m = same & other & near
    if people is not None:
        m &= cv2.dilate(cv2.resize(people.astype(np.uint8), (W // 4, H // 4), interpolation=cv2.INTER_NEAREST), np.ones((5, 5), np.uint8)) == 0
    if m.sum() < 0.003 * m.size:
        return None
    # a frame drawn around the webcam picture, with the person somewhere inside
    n, lab, stt, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    for i in range(1, n):
        x, y, w, h, a = stt[i]
        if a > 60 and (z[y : y + h, x : x + w] > 0).sum() > 0.8 * (z > 0).sum() and w * h < 0.2 * m.size:
            m[y : y + h, x : x + w] = True
    u = cv2.morphologyEx((m | (z > 0)).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, stt, _ = cv2.connectedComponentsWithStats(u)
    out = np.zeros_like(u)
    for i in range(1, n):
        x, y, w, h, a = stt[i]
        part = lab == i
        if not (part & (z > 0)).any() or (part & m).sum() < 0.12 * a:
            continue
        if a > 0.8 * w * h:
            out[y : y + h, x : x + w] = 1  # a webcam rectangle
        else:
            out[part] = 1
    if not out.any():
        return None
    out = cv2.dilate(out, np.ones((3, 3), np.uint8))
    return cv2.resize(out, (W, H), interpolation=cv2.INTER_NEAREST) > 0


def crowd(frames: list[np.ndarray], masker: Masker) -> float:
    """How much of the picture people take up, as a median over a few frames."""
    return float(np.median([masker.crop(f, (0, 0), f.shape[:2]).mean() for f in frames])) if frames else 0.0


def is_webcam(box: tuple[int, int, int, int], frames: list[np.ndarray], masker: Masker) -> bool:
    """Is there a person in this box most of the time, and cut off by its edges?

    A logo has nobody in it. Someone standing in front of the slide reaches beyond any box.
    """
    x0, y0, x1, y1 = box
    good = 0
    for f in frames:
        H, W = f.shape[:2]
        gx, gy = (x1 - x0) // 2, (y1 - y0) // 2
        near = (max(0, x0 - gx), max(0, y0 - gy), min(W, x1 + gx), min(H, y1 + gy))
        inside = masker.crop(f[y0:y1, x0:x1], (0, 0), (y1 - y0, x1 - x0))
        around = masker(f, near)
        e = W // 70
        around[max(0, y0 - e) : y1 + e, max(0, x0 - e) : x1 + e] = False
        good += bool(inside.mean() > 0.1 and around.sum() < 0.1 * inside.sum())
    return len(frames) > 1 and good > 0.6 * len(frames)
