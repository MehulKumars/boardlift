"""Works on finished boards: cut them into pages, fill covered spots, trim, judge what is still hidden."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


