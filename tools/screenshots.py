"""Runs the demo lecture through the real app and takes the pictures for the README.

    python demo/make_demo.py            # once, draws the lecture
    python tools/screenshots.py         # needs Edge or Chrome and `pip install playwright`
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
W, H = 1440, 900


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, default=ROOT / "demo" / "plate-tectonics.mp4")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "media")
    ap.add_argument("--home", type=Path, help="keep projects here, to skip processing next time")
    ap.add_argument("--channel", default="msedge")
    a = ap.parse_args()
    home = a.home or Path(tempfile.mkdtemp(prefix="boardlift-shots-"))
    os.environ["BOARDLIFT_HOME"] = str(home)

    import uvicorn
    from playwright.sync_api import sync_playwright

    from boardlift.server.app import create_app

    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="error", timeout_graceful_shutdown=1))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    a.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel=a.channel)
        g = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        bad: list[str] = []
        g.on("console", lambda m: bad.append(m.text) if m.type == "error" else None)
        g.on("pageerror", lambda e: bad.append(str(e)))

        def shot(name: str) -> None:
            g.wait_for_timeout(700)
            g.screenshot(path=a.out / f"{name}.png")
            print(name)

        g.goto("http://127.0.0.1:8765/")
        g.wait_for_selector(".start")
        if not app.state.store.all():
            g.fill("[name=src]", str(a.video))
            g.click(".ask .btn")
            g.wait_for_selector(".leaf:nth-child(3)", timeout=600_000)
            shot("working")
            g.wait_for_selector(".stage .sheet", timeout=900_000)
            g.goto("http://127.0.0.1:8765/")
        g.wait_for_selector(".proj img")
        g.wait_for_timeout(5500)  # the picture has played once
        shot("home")
        g.click(".proj")
        g.wait_for_selector(".sheet img")
        g.wait_for_timeout(500)
        n = g.locator(".cell").count()
        g.click(f".cell:nth-child({n})")
        shot("review")
        g.click(".cell:nth-child(2)")
        g.click("[data-mode=split]")
        shot("compare")
        g.click(".cell:has(.era)")
        g.click("[data-mode=page]")
        shot("erased")
        g.click("#export")
        g.wait_for_selector("#make")
        shot("export")
        g.click("#make")
        g.wait_for_selector(".ready", timeout=120_000)
        g.keyboard.press("Escape")
        g.click("[data-theme-switch]")
        g.click(".cell:nth-child(2)")
        shot("dark")
        pdf = next(home.glob("*/*.pdf"))
        b.close()
    _sheets(pdf, a.out / "pdf.png")
    if bad:
        print("console:", *bad, sep="\n  ")
    server.should_exit = True


def _sheets(pdf: Path, out: Path) -> None:
    """The finished PDF as one picture."""
    import pypdfium2 as pdfium
    from PIL import Image

    d = pdfium.PdfDocument(pdf)
    ims = [d[i].render(scale=1.5).to_pil().convert("RGB") for i in range(min(6, len(d)))]
    w, h, g = *ims[0].size, 36
    s = Image.new("RGB", (3 * w + 4 * g, 2 * h + 3 * g), (233, 237, 242))
    for i, m in enumerate(ims):
        s.paste(m, (g + (i % 3) * (w + g), g + (i // 3) * (h + g)))
    s.resize((s.width // 2, s.height // 2), Image.LANCZOS).save(out)
    print("pdf", len(d), "pages")


if __name__ == "__main__":
    main()
