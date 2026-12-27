"""Everything that talks to ffmpeg and yt-dlp."""

from __future__ import annotations

import contextlib
import functools
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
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


def download(url: str, dest: Path, job: Job) -> Video:
    """Gets the picture only (no sound is needed) in up to 1080p."""
    import yt_dlp

    dest.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        job.tick()
        if d["status"] == "downloading":
            got, total = d.get("downloaded_bytes") or 0, d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            fi, fn = d.get("fragment_index"), d.get("fragment_count")
            mb = f"{got / 1e6:,.0f} MB" + (f" of {total / 1e6:,.0f} MB" if total else "")
            job.progress(fi if fn else got, fn or total or 1, mb)

    class Quiet:
        def debug(self, m): ...
        def info(self, m): ...
        def warning(self, m): ...
        def error(self, m): ...

    # Plain downloads are throttled per 10 MB block on YouTube. The segmented stream loads in parallel and is
    # about ten times faster. H.264 decodes fastest everywhere.
    fmt = "/".join(["bv*[height<=1080][vcodec^=avc1][protocol^=m3u8]", "bv*[height<=1080][vcodec^=avc1]", "bv*[height<=1080]", "b[height<=1080]", "bv*", "b"])
    opts = {"format": fmt, "outtmpl": str(dest / "video.%(ext)s"), "concurrent_fragment_downloads": 4 if job.gentle else 12, "progress_hooks": [hook], "logger": Quiet(),
            "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True, "retries": 10, "fragment_retries": 10, "ffmpeg_location": ffmpeg(), "overwrites": True}
    if getattr(sys, "frozen", False):  # the packaged app carries its own JavaScript runtime
        opts["js_runtimes"] = {"deno": {"path": str(Path(sys._MEIPASS) / ("deno.exe" if sys.platform == "win32" else "deno"))}}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                info = next((e for e in info.get("entries") or [] if e), None) or {}
            if info.get("is_live"):
                raise UserError("This is a live stream. Try again when it has ended.")
            if not info.get("formats") and not info.get("url"):
                raise UserError("No video was found at this link.")
            job.emit("meta", title=info.get("title") or "", duration=info.get("duration") or 0)
            y.process_ie_result(info, download=True)
    except (Cancelled, UserError):
        raise
    except Exception as e:
        if isinstance(e.__cause__, Cancelled) or isinstance(e.__context__, Cancelled):
            raise Cancelled from None
        raise UserError(_explain(str(e))) from e
    files = sorted((f for f in dest.glob("video.*") if f.suffix.lower() not in (".part", ".ytdl")), key=lambda f: -f.stat().st_size)
    if not files:
        raise UserError("The download finished without a file. Please try again.")
    v = probe(files[0])
    v.title, v.channel, v.url, v.video_id = info.get("title") or v.title, info.get("channel") or info.get("uploader") or "", info.get("webpage_url") or url, info.get("id") or ""
    v.duration = v.duration or float(info.get("duration") or 0)
    v.chapters = [{"start": float(c["start_time"]), "title": c["title"]} for c in info.get("chapters") or [] if c.get("title")]
    return v


def _explain(msg: str) -> str:
    m = re.sub(r"\x1b\[[0-9;]*m", "", msg).lower()
    for keys, text in (
        (("private video",), "This video is private."),
        (("sign in to confirm your age", "age-restricted"), "This video is age-restricted and can't be downloaded without signing in. Download it yourself and drop the file here."),
        (("not a bot", "confirm you"), "YouTube is asking for a sign-in from your network right now. Wait a while, or download the video yourself and drop the file here."),
        (("members-only", "join this channel"), "This video is for channel members only."),
        (("video unavailable", "has been removed", "not available"), "This video isn't available. It may be removed or blocked in your country."),
        (("unsupported url",), "This site isn't supported. Download the video yourself and drop the file here."),
        (("drm",), "This video is copy-protected (DRM) and can't be processed."),
        (("getaddrinfo", "timed out", "connection", "network", "resolve"), "No connection to the site. Check your internet and try again."),
        (("no space left",), "The disk is full."),
        (("403", "forbidden"), "The site refused the download. Updating Boardlift usually fixes this, because sites change often."),
    ):
        if any(k in m for k in keys):
            return text
    return "The download failed: " + re.sub(r"^error:\s*", "", msg.strip(), flags=re.I)[:200]


# ---------------------------------------------------------------------------------------------- reading frames
def greys(video: Video, times: Iterable[float], w: int, h: int) -> list[np.ndarray]:
    """Small grey pictures of the whole frame, for looking at the layout. Moments that can't be read are left out."""

    def look(t: float) -> np.ndarray | None:
        r = subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{t:.2f}", "-i", video.path, "-frames:v", "1", "-vf", f"scale={w}:{h}:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, creationflags=NO_WINDOW)
        return np.frombuffer(r.stdout, np.uint8).reshape(h, w) if len(r.stdout) == w * h else None

    with ThreadPoolExecutor(6) as ex:
        return [f for f in ex.map(look, times) if f is not None]


def find_bars(video: Video) -> None:
    """Sets `crop` if the picture sits between black bars, like a 4:3 recording in a wide video or the other way round."""
    if video.duration <= 0:
        return
    W, H = video.width, video.height
    w, h = 320, max(2, round(320 * H / W))

    got = greys(video, np.linspace(0.03, 0.97, 24) * video.duration, w, h)
    if len(got) < 6:
        return
    top = np.max(got, 0)
    edge = []
    for line in (top, top[::-1], top.T, top.T[::-1]):
        n = next((i for i, v in enumerate(line.max(1)) if v >= 26), len(line))
        # a bar ends in a sharp line. On a dark board the empty border simply continues, and nothing may be cut off there
        edge.append(n if 0 < n < 0.3 * len(line) and (line[min(n + 1, len(line) - 1)] > 45).mean() > 0.6 else 0)
    y0, y1, x0, x1 = edge
    if max(y0, y1) < 0.015 * h and max(x0, x1) < 0.015 * w:
        return
    fx, fy = W / w, H / h
    a, b = (int((x0 + 0.5) * fx) if x0 else 0), (int((y0 + 0.5) * fy) if y0 else 0)
    c, d = (int((w - x1 - 0.5) * fx) if x1 else W), (int((h - y1 - 0.5) * fy) if y1 else H)
    a, b = (a + 1) // 2 * 2, (b + 1) // 2 * 2
    video.crop = [a, b, (c - a) // 2 * 2, (d - b) // 2 * 2]


def _pump(cmd: list[str], size: int, job: Job, on_err: Callable[[str], None] | None = None) -> Iterator[bytes]:
    """Runs ffmpeg and yields fixed-size chunks of raw video. Always cleans the process up."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=max(size * 2, 1 << 20), creationflags=NO_WINDOW)
    tail: list[str] = []

    def drain() -> None:
        assert p.stderr
        for raw in p.stderr:
            line = raw.decode("utf-8", "replace")
            if on_err:
                on_err(line)
            tail.append(line)
            del tail[:-8]

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    try:
        assert p.stdout
        while True:
            b = p.stdout.read(size)
            if len(b) < size:
                break
            yield b
            job.tick()
        p.wait()
        t.join(2)
        if p.returncode:
            raise OSError("".join(tail).strip() or f"ffmpeg stopped with code {p.returncode}")
    finally:
        if p.poll() is None:
            p.kill()
        with contextlib.suppress(Exception):
            p.stdout.close()  # type: ignore[union-attr]


def sample(video: Video, step: float, job: Job) -> Iterator[tuple[float, np.ndarray]]:
    """Yields (time, YUV420 frame) about every `step` seconds.

    Decoding keyframes alone is 50 times faster than decoding everything, and lecture videos have one every
    2 to 5 seconds. Files with rare keyframes fall back to a full decode.
    """
    gap = keyframe_gap(video, job)
    w, h = video.size
    size = w * h * 3 // 2
    fast = 0 < gap <= max(7.0, step * 1.6)
    ts: list[float] = []

    def err(line: str) -> None:
        m = re.search(r"pts_time:\s*(-?[\d.]+)", line)
        if m:
            ts.append(float(m[1]))

    pick = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t\\,{step * 0.8:.3f})'," if not fast or gap < step * 0.8 else ""
    cmd = [ffmpeg(), "-hide_banner", "-nostats", *(["-skip_frame", "nokey"] if fast else []), "-i", video.path, "-an", "-sn", "-dn",
           "-vf", f"{pick}{video.scale},format=yuv420p,showinfo", "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    i = 0
    for b in _pump(cmd, size, job, err):
        # showinfo prints before the frame leaves the pipe; wait a moment if its line is still on the way
        for _ in range(200):
            if len(ts) > i:
                break
            threading.Event().wait(0.005)
        t = ts[i] if len(ts) > i else (ts[-1] + step if ts else 0.0)
        yield t, np.frombuffer(b, np.uint8).reshape(h * 3 // 2, w)
        i += 1
    if i == 0:
        raise UserError("No pictures could be read from this video. The file may be damaged.")


def keyframe_gap(video: Video, job: Job) -> float:
    """Median seconds between keyframes, measured on a short stretch in the middle. 0 if unknown."""
    start = max(0.0, min(video.duration * 0.4, video.duration - 90))
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostats", "-ss", f"{start:.1f}", "-skip_frame", "nokey", "-i", video.path, "-t", "80", "-an", "-vf", "scale=32:18,showinfo", "-fps_mode", "passthrough", "-f", "null", "-"],
                       capture_output=True, creationflags=NO_WINDOW)
    job.tick()
    t = [float(x) for x in re.findall(r"pts_time:\s*(-?[\d.]+)", r.stderr.decode("utf-8", "replace"))]
    if len(t) < 2:
        return 0.0 if video.duration > 20 else 1.0 if len(t) == 1 and video.duration < 3 else 0.0
    return float(np.median(np.diff(t)))


def window(video: Video, start: float, end: float, fps: float, job: Job, crop: tuple[int, int, int, int] | None = None, quick: bool = True) -> Iterator[np.ndarray]:
    """Dense frames between two times, optionally one region only (x, y, w, h in working pixels, even numbers).

    Frames nothing else depends on are skipped while decoding. That leaves 8 to 15 a second, enough for this job,
    and takes 40 % less time.
    """
    w, h = video.size
    x, y, cw, ch = crop or (0, 0, w, h)
    vf = f"fps={fps:.4f}" + ("" if (w, h) == (video.width, video.height) else f",{video.scale}") + (f",crop={cw}:{ch}:{x}:{y}" if crop else "")
    n = cw * ch * 3 // 2
    cmd = [ffmpeg(), "-hide_banner", "-nostats", "-v", "error", "-threads", "2", *(["-skip_frame", "noref"] if quick else []), "-ss", f"{max(0, start):.3f}", "-t", f"{max(0.05, end - start):.3f}", "-i", video.path,
           "-an", "-sn", "-vf", vf, "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    try:
        for b in _pump(cmd, n, job):
            yield np.frombuffer(b, np.uint8).reshape(ch * 3 // 2, cw)
    except OSError:
        return


def still(video: Video, t: float) -> np.ndarray | None:
    """One full frame at time `t`."""
    w, h = video.size
    for back in (0.0, 0.5, 2.0):
        r = subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{max(0, t - back):.3f}", "-i", video.path, "-frames:v", "1", "-vf", video.scale, "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
                           capture_output=True, creationflags=NO_WINDOW)
        if len(r.stdout) == w * h * 3:
            return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)
    return None


def bgr(yuv: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)
