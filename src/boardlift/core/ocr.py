"""Reads text from pages so the PDF can be searched. Uses what the PC already has: Windows OCR, or Tesseract."""

from __future__ import annotations

import csv
import functools
import io
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass

import cv2
import numpy as np

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_lock = threading.Lock()  # the Windows engine returns nothing when two threads use it at once


@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float


Line = list[Word]


@functools.cache
def engine() -> str:
    if sys.platform == "win32":
        try:
            if _windows() is not None:
                return "windows"
        except Exception:
            pass
    return "tesseract" if shutil.which("tesseract") else "none"


@functools.cache
def _windows():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    return OcrEngine.try_create_from_user_profile_languages() or OcrEngine.try_create_from_language(Language("en-US"))


def read(im: np.ndarray) -> list[Line]:
    """Lines of words with their boxes in pixels of `im`. Empty when no engine is available."""
    try:
        e = engine()
        if e == "windows":
            with _lock:
                return _read_windows(im)
        if e == "tesseract":
            return _read_tesseract(im)
    except Exception:  # text search is a bonus; never lose a PDF over it
        return []
    return []
