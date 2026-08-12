"""Writes the finished PDF: one page per board, contents, bookmarks, links back to the video and searchable text."""

from __future__ import annotations

import functools
import io
import os
import re
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from . import ocr
from .job import Job, UserError
from .model import Page, Project, replace

FONTS = Path(__file__).resolve().parent.parent / "web" / "fonts"
PAPER = {"a4": (841.89, 595.28), "letter": (792.0, 612.0), "screen": (960.0, 540.0)}


