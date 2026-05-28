import cv2
import numpy as np
import pytest

from boardlift.core import paper


def slide(w=900, h=500, bg=255, lines=8, text="Plates move a few centimetres a year"):
    im = np.full((h, w, 3), bg, np.uint8)
    for i in range(lines):
        cv2.putText(im, text, (40, 60 + i * 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (30, 30, 30), 2, cv2.LINE_AA)
    return im


def seen(im):
    return np.ones(im.shape[:2], bool)
