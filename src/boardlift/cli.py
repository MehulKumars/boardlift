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
