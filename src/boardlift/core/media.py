"""Everything that talks to ffmpeg and yt-dlp."""

from __future__ import annotations

import contextlib
import functools
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import cv2
import numpy as np

from .job import Cancelled, Job, UserError

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
MAX_W = 1920  # 4K lectures gain nothing after stitching, they only cost memory
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".wmv", ".ts", ".mpg", ".mpeg"}


@functools.cache
def ffmpeg() -> str:
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise UserError("ffmpeg was not found. Install it, or run: pip install imageio-ffmpeg") from None
