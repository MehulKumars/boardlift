"""One clean picture per run: the newest writing, with the presenter voted out."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .job import Job
from .media import Video, bgr, window
from .presenter import Masker
from .segment import Layout, Run, Samples


