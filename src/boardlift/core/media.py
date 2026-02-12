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


@dataclass
class Video:
    path: str
    width: int
    height: int
    duration: float
    fps: float = 0.0
    codec: str = ""
    title: str = ""
    channel: str = ""
    url: str = ""
    video_id: str = ""
    chapters: list[dict] = field(default_factory=list)
    crop: list[int] | None = None  # x, y, width, height of the picture between black bars

    @property
    def size(self) -> tuple[int, int]:
        """Working size: at most 1920 wide, even numbers."""
        w, h = self.crop[2:] if self.crop else (self.width, self.height)
        f = min(1.0, MAX_W / w)
        return int(w * f) // 2 * 2, int(h * f) // 2 * 2

    @property
    def scale(self) -> str:
        """The ffmpeg filter that turns a decoded frame into a working frame."""
        w, h = self.size
        cut = "crop={2}:{3}:{0}:{1},".format(*self.crop) if self.crop else ""
        return f"{cut}scale={w}:{h}:flags=area"

    def json(self) -> dict:
        return asdict(self)


def probe(path: str | Path) -> Video:
    """Reads size and length from ffmpeg's own banner, so ffprobe isn't needed."""
    p = Path(path)
    if not p.is_file():
        raise UserError(f"File not found: {p}")
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(p)], capture_output=True, creationflags=NO_WINDOW)
    s = r.stderr.decode("utf-8", "replace")
    v = re.search(r"Stream #.*?Video: (\w+).*?, (\d{2,5})x(\d{2,5})", s)
    if not v:
        raise UserError("This file has no video track that can be read." if "Audio:" in s else "This doesn't look like a video file, or it is damaged.")
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", s)
    dur = int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else 0.0
    w, h = int(v[2]), int(v[3])
    if re.search(r"rotation of -?(90|270)", s):
        w, h = h, w
    f = re.search(r"([\d.]+) fps", s)
    ch = [{"start": float(a), "title": t.strip()} for a, t in re.findall(r"Chapter #\S+ start ([\d.]+), end [\d.]+\s+(?:Metadata:\s+title\s+: (.*))?", s)]
    return Video(str(p), w, h, dur, float(f[1]) if f else 0.0, v[1], p.stem, chapters=[c for c in ch if c["title"]])


def is_url(s: str) -> bool:
    u = urlparse(s.strip())
    return u.scheme in ("http", "https") and bool(u.netloc)
