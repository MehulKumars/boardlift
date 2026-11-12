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


