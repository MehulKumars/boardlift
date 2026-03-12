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
