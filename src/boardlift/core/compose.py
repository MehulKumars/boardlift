"""Paints all views of a board onto one canvas: final writing, sharpest zoom, nobody in front."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .register import Board
from .segment import Run
from .views import ViewStore, tidy

MAX_AREA = 45e6  # pixels per canvas; about 135 MB
MAX_SIDE = 16000


