"""Splits a video into runs: stretches where the board stands still apart from writing and the presenter."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, sample, window

SMALL_W = 480
KEEP = 10  # full-size frames kept per run


