"""Finds views that show the same board at another zoom or scroll position, and places them on one canvas."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .job import Job
from .segment import Run
from .views import ViewStore

FW = 960  # features are taken at this width


