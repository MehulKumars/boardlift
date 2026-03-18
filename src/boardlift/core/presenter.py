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
