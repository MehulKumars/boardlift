"""Draws the product film from the real app: python tools/film/render.py --home <folder with the converted demo lecture>

    python demo/make_demo.py && BOARDLIFT_HOME=/tmp/film boardlift demo/plate-tectonics.mp4
    python tools/film/music.py out
    python tools/film/render.py --home /tmp/film --music out/mix.wav --out out/boardlift.mp4
"""

from __future__ import annotations

import argparse
import inspect
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "demo")]
FPS, PORT, PROJECT = 30, 8790, "plate-tectonics"
# cuts sit on the picture's own cuts, so a changed scene can be drawn again alone
SCENES = [0, 5, 10, 12.5, 17.4, 20, 22.5, 26.2, 30]
HEAD = """
(() => {
  if (window === top || !location.pathname.match(/^\\/$/)) return;
  performance.now = () => window.__now || 0;
  window.EventSource = class { constructor() { window.__es = this; } };
  const real = window.fetch;
  window.fetch = (u, o) => String(u).endsWith('/api/projects/film') ? Promise.resolve(new Response(JSON.stringify(top.__film), { headers: { 'Content-Type': 'application/json' } })) : real(u, o);
  document.startViewTransition = undefined;
})();
"""


def serve(home: Path, assets: Path):
    os.environ["BOARDLIFT_HOME"] = str(home)
    import uvicorn

    from boardlift.server.app import create_app

    app = create_app()

    async def film(scope, receive, send):
        """The app itself, plus the film's files. The app forbids being shown in a frame; here that is what we want."""
        path = scope.get("path", "")
        if scope["type"] == "http" and path.startswith("/film/"):
            rel = path.removeprefix("/film/")
            f = assets / rel.removeprefix("assets/") if rel.startswith("assets/") else HERE / rel
            body = f.read_bytes() if f.is_file() else b""
            kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            await send({"type": "http.response.start", "status": 200 if body else 404, "headers": [(b"content-type", kind.encode())]})
            return await send({"type": "http.response.body", "body": body})
        if path.startswith("/files/film/"):  # the replayed progress page shows the same pages
            scope = {**scope, "path": path.replace("/files/film/", f"/files/{PROJECT}/"), "raw_path": None}

        async def out(m):
            if m["type"] == "http.response.start":
                m = {**m, "headers": [(k, v) for k, v in m["headers"] if k.lower() != b"content-security-policy"]}
            await send(m)

        await app(scope, receive, out)

    s = uvicorn.Server(uvicorn.Config(film, port=PORT, log_level="error", timeout_graceful_shutdown=1))
    threading.Thread(target=s.run, daemon=True).start()
    while not s.started:
        time.sleep(0.05)
    return s


def make_assets(home: Path, to: Path, n: int = 312) -> None:
    """The lecture in high resolution, the teacher as single pictures, and the pages of the finished PDF."""
    import cv2
    import make_demo as demo
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image

    (to / "teacher").mkdir(parents=True, exist_ok=True)
    project = json.loads((home / PROJECT / "project.json").read_text())
    pg = next(p for p in project["pages"] if p["include"] and 20 < p["t"] < 40)
    slide = demo.page_boundaries().im
    slide.save(to / "slide.jpg", quality=95)
    if not (to / "teacher" / f"{n - 1:03d}.webp").exists():
        src = inspect.getsource(demo.presenter).replace("    s = 2\n", "    s = 4\n").replace("resize((620, 600)", "resize((1240, 1200)")
        ns = dict(vars(demo))
        exec(src, ns)  # the demo's own teacher, twice as sharp
        for i in range(n):
            t = 38 + i / FPS
            a = ns["presenter"](t, 0, 0.32 + 0.26 * np.sin(t * 1.9) + 0.1 * np.sin(t * 4.3))
            Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(to / "teacher" / f"{i:03d}.webp", quality=90)
    # lay the page the app made exactly over the frame it came from
    page = cv2.imread(str(home / PROJECT / "pages" / pg["file"]))
    base = cv2.cvtColor(np.asarray(slide.resize((1920, 1080), Image.LANCZOS)), cv2.COLOR_RGB2BGR)
    sift = cv2.SIFT_create(4000)
    (ka, da), (kb, db) = (sift.detectAndCompute(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), None) for x in (page, base))
    good = [m for m, k in cv2.BFMatcher().knnMatch(da, db, k=2) if m.distance < 0.7 * k.distance]
    M, ok = cv2.estimateAffinePartial2D(np.float32([ka[m.queryIdx].pt for m in good]), np.float32([kb[m.trainIdx].pt for m in good]), ransacReprojThreshold=2)
    print("page fits the frame with", int(ok.sum()), "of", len(good), "points", M.round(4).tolist())
    M2 = M * 2
    big = cv2.warpAffine(page, M2, (3840, 2160), flags=cv2.INTER_AREA if M[0, 0] < 0.5 else cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    cv2.imwrite(str(to / "clean.jpg"), big, [cv2.IMWRITE_JPEG_QUALITY, 95])
    pdf = pdfium.PdfDocument(next((home / PROJECT).glob("*.pdf")))
    for i in range(len(pdf)):
        pdf[i].render(scale=1.7).to_pil().convert("RGB").save(to / f"pdf{i}.jpg", quality=93)
    print("pdf", len(pdf), "pages")


def draw(home: Path, assets: Path, times: list[float], sink) -> None:
    """Calls `sink(jpeg)` for every time, in order. Everything before is played through first, because the app keeps state."""
    from playwright.sync_api import sync_playwright

    s = serve(home, assets)
    project = json.loads((home / PROJECT / "project.json").read_text())
    inc = [p for p in project["pages"] if p["include"]]
    pdfs = sorted(assets.glob("pdf*.jpg"), key=lambda f: int(f.stem[3:]))
    pick = [f.name for f in pdfs if f.stem != "pdf1"]  # cover and boards, not the list of contents
    fan = [pick[1], pick[2], pick[3], pick[-1], pick[0]]
    data = {"pages": [{k: p[k] for k in ("id", "t", "kind")} for p in inc], "cells": [2], "sprites": len(list((assets / "teacher").glob("*.webp"))), "fan": fan, "project": PROJECT}
    fake = {"id": "film", "title": "Plate tectonics", "status": "working", "options": {"gentle": False}, "progress": None, "local": False, "list": [], "duration": 140}
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb"])
        c = b.new_context(viewport={"width": 1920, "height": 1080}, color_scheme="light")
        c.add_init_script(HEAD)
        g = c.new_page()
        g.on("console", lambda m: print("page:", m.text) if m.type in ("error", "warning") else None)
        g.on("pageerror", lambda e: print("page error:", e))
        g.goto(f"http://127.0.0.1:{PORT}/film/film.html")
        g.evaluate("f => { window.__film = f; }", fake)
        g.evaluate("d => window.ready(d)", data)
        g.wait_for_timeout(1200)
        last = -1.0
        for t in times:
            for k in range(round((last + 1 / FPS) * FPS), round(t * FPS)):  # what is skipped still has to happen
                if k >= 9.9 * FPS:
                    g.evaluate("t => window.seek(t)", k / FPS)
            g.evaluate("t => { window.seek(t); return Promise.all([...document.querySelectorAll('iframe')].map(f => Promise.all([...f.contentDocument.images].filter(i => i.src && f.style.opacity !== '0').map(i => i.decode().catch(() => {}))))); }", t)
            sink(t, g.screenshot(type="jpeg", quality=92))
            last = t
        b.close()
    s.should_exit = True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", type=Path, required=True)
    ap.add_argument("--work", type=Path, default=Path("film-work"))
    ap.add_argument("--music", type=Path)
    ap.add_argument("--out", type=Path, default=Path("boardlift.mp4"))
    ap.add_argument("--still", type=float, nargs="*", help="only draw these moments, as pictures")
    ap.add_argument("--scenes", type=int, nargs="*", help="only draw these scenes")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    globals()["PORT"] = a.port
    assets = a.work / "assets"
    if not (assets / "clean.jpg").exists():
        make_assets(a.home, assets)
    if a.still:
        draw(a.home, assets, sorted(a.still), lambda t, j: (a.work / f"still-{t:06.3f}.jpg").write_bytes(j))
        return
    for n in a.scenes if a.scenes is not None else range(len(SCENES) - 1):
        t0, t1 = SCENES[n], SCENES[n + 1]
        tmp, done = a.work / f"scene{n}.part.mp4", a.work / f"scene{n}.mp4"
        px = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-", "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
                               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-video_track_timescale", "15360", str(tmp)], stdin=subprocess.PIPE)
        clock = time.time()
        draw(a.home, assets, [k / FPS for k in range(round(t0 * FPS), round(t1 * FPS))], lambda _t, j, to=px.stdin: to.write(j))
        px.stdin.close()
        if px.wait():
            raise SystemExit("ffmpeg failed")
        tmp.replace(done)
        print(f"scene {n}: {t0} to {t1} s in {time.time() - clock:.0f} s", flush=True)
        globals()["PORT"] += 1
    parts = [a.work / f"scene{n}.mp4" for n in range(len(SCENES) - 1)]
    if a.music and all(p.exists() for p in parts):
        (a.work / "list.txt").write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(a.work / "list.txt"), "-i", str(a.music), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-t", "30", "-movflags", "+faststart", str(a.out)], check=True)
        print(a.out, a.out.stat().st_size // 1000, "KB")


if __name__ == "__main__":
    main()
