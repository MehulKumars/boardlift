"""From a video to a list of clean pages."""

from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import erased, media, ocr, paper, presenter, register, segment, views
from .compose import Canvas, compose
from .job import Job, UserError
from .model import Page, Project, Store

STAGES = [("download", "Getting the video"), ("read", "Reading the video"), ("model", "Getting the presenter model"), ("slides", "Finding the slides"), ("clean", "Removing the presenter"),
          ("match", "Matching repeated slides"), ("stitch", "Putting the boards together"), ("recover", "Recovering hidden text"), ("erased", "Looking for erased notes"), ("finish", "Naming and sorting pages")]
BRIEF = 6.0  # seconds; slides shown for less are set aside


@dataclass
class Draft:
    """A page on its way: where it sits on which board."""

    board: int
    cut: paper.Cut
