"""Command line: `boardlift` opens the app, `boardlift lecture.mp4` writes a PDF without any window."""

from __future__ import annotations

import argparse
import contextlib
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            s.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(prog="boardlift", description="Turns lecture videos into a clean PDF of everything that was on the board.")
    ap.add_argument("video", nargs="?", help="a video file or a link; leave it out to open the app")
    ap.add_argument("-o", "--out", type=Path, help="where to write the PDF")
    ap.add_argument("--detail", choices=["fast", "balanced", "thorough"], default="balanced")
    ap.add_argument("--keep-presenter", action="store_true", help="don't remove the person in front of the board")
    ap.add_argument("--no-erased", action="store_true", help="skip notes that were wiped off again")
    ap.add_argument("--gentle", action="store_true", help="low priority, few threads: for using the PC meanwhile")
    ap.add_argument("--paper", choices=["a4", "letter", "screen"], default="a4")
    ap.add_argument("--per-page", type=int, choices=[1, 2, 4], default=1)
    ap.add_argument("--browser", action="store_true", help="open the app in the browser instead of a window")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--version", action="version", version=f"Boardlift {__version__}")
    a = ap.parse_args(argv)
    return _convert(a) if a.video else _app(a.port, a.browser)


def _convert(a: argparse.Namespace) -> int:
    from .core import media, pdf, pipeline
    from .core.job import Cancelled, Job, UserError
    from .core.model import Options, Store, pretty

    names = dict(pipeline.STAGES)
    tty = sys.stderr.isatty()
    shown = [""]

    def report(e: dict) -> None:
        if e["type"] == "stage":
            print(("\n" if shown[0] and tty else "") + names[e["stage"]], file=sys.stderr, flush=True)
            shown[0] = e["stage"]
        elif e["type"] == "progress" and tty:
            n = int(e["value"] * 30)
            print(f"\r  [{'#' * n}{'.' * (30 - n)}] {e['value']:4.0%}  {e.get('detail', '')[:40]:40}", end="", file=sys.stderr, flush=True)
        elif e["type"] == "warn":
            print("  " + e["text"], file=sys.stderr)

    st = Store()
    src = a.video if media.is_url(a.video) else str(Path(a.video).expanduser().resolve())
    p = st.new(pretty(Path(a.video).stem) if not media.is_url(a.video) else "lecture", src, Options(presenter=not a.keep_presenter, erased=not a.no_erased, detail=a.detail, gentle=a.gentle))
    job = Job(report, gentle=a.gentle)
    try:
        pipeline.run(p, st, job)
        p.status = "done"
        st.save(p)
        out = (a.out or Path(f"{p.title}.pdf".translate({ord(c): " " for c in '<>:"/\\|?*'}))).resolve()
        pdf.export(p, st.dir(p.id), out, pdf.Layout.of({"paper": a.paper, "per_page": a.per_page}), Job())
    except (KeyboardInterrupt, Cancelled):
        pipeline.clean_up(st.dir(p.id))
        print("\nStopped.", file=sys.stderr)
        return 130
    except UserError as e:
        p.status, p.error = "failed", str(e)
        st.save(p)
        pipeline.clean_up(st.dir(p.id))
        print(f"\n{e}", file=sys.stderr)
        return 1
    inc = [x for x in p.pages if x.include]
    left = sum(not x.checked for x in inc)
    print(f"\n{len(inc)} pages" + (f", {left} with covered text to check" if left else "") + f" in {p.stats['seconds']:.0f} s", file=sys.stderr)
    print(out)
    return 0


def _app(port: int, browser: bool) -> int:
    import uvicorn

    from .server.app import PORT, create_app

    view = None
    if not browser:
        with contextlib.suppress(Exception):
            import webview as view  # type: ignore[no-redef]
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port or PORT))
        except OSError:
            if port:
                raise
            s.bind(("127.0.0.1", 0))  # another Boardlift is open already
        port = s.getsockname()[1]
    if view:
        os.environ["BOARDLIFT_WINDOW"] = "1"
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error", timeout_graceful_shutdown=2, log_config=None))
    url = f"http://127.0.0.1:{port}/"
    if view is None:
        print(f"Boardlift is running at {url}\nPress Ctrl+C to stop.")
        threading.Timer(0.8, webbrowser.open, (url,)).start()
        server.run()
        return 0
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started and t.is_alive():
        time.sleep(0.02)

    class Bridge:
        """What a web page can't do by itself: a real file dialog that gives a path instead of a copy."""

        def pick(self) -> str | None:
            from .core.media import VIDEO_EXT

            r = win.create_file_dialog(view.FileDialog.OPEN, file_types=(f"Videos ({';'.join('*' + x for x in sorted(VIDEO_EXT))})", "All files (*.*)"))
            return r[0] if r else None

        def save(self, path: str, name: str) -> str | None:
            import shutil

            r = win.create_file_dialog(view.FileDialog.SAVE, save_filename=name)
            to = r if isinstance(r, str) else r[0] if r else None
            if not to:
                return None
            shutil.copyfile(path, to)
            return to

    win = view.create_window("Boardlift", url, js_api=Bridge(), width=1360, height=880, min_size=(880, 600), background_color="#16181d", text_select=True)
    try:
        view.start(private_mode=False, storage_path=str(Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "Boardlift" / "window"))
    except Exception as e:  # no window toolkit, common on Linux; the browser does the same job
        print(f"No window could be opened ({e}).\nBoardlift is running at {url}\nPress Ctrl+C to stop.")
        webbrowser.open(url)
        with contextlib.suppress(KeyboardInterrupt):
            while t.is_alive():
                t.join(1)
    server.should_exit = True
    t.join(10)
    return 0
