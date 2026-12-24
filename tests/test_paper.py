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


def test_one_slide_stays_one_page():
    im = slide()
    cuts = paper.split(im, seen(im))
    assert len(cuts) == 1
    assert cuts[0].w > 800


def test_viewer_margins_are_removed_and_pages_separated():
    a, b = slide(), slide(text="Second page of the same document")
    gap = np.full((14, 900, 3), 30, np.uint8)
    doc = cv2.copyMakeBorder(np.vstack([a, gap, b]), 0, 0, 160, 160, cv2.BORDER_CONSTANT, value=(34, 28, 24))
    ok = seen(doc)
    m = paper.margins(doc, ok, (1220, 500))
    assert m[:, :150].all()
    assert not m[20:480, 200:1000].any()
    cuts = paper.split(doc, ok & ~m, (1220, 500))
    assert len(cuts) == 2
    assert all(abs(c.x0 - 160) < 12 and abs(c.x1 - 1060) < 12 for c in cuts)


def test_a_gap_mostly_hidden_by_the_teacher_still_splits():
    a, b = slide(), slide(text="Second page of the same document")
    doc = np.vstack([a, np.full((40, 900, 3), (58, 50, 46), np.uint8), b])
    ok = seen(doc)
    ok[495:545, 240:] = False  # only the left quarter of the gap was ever visible
    assert len(paper.split(doc, ok, (900, 500))) == 2


def test_dark_title_bar_is_not_a_page_gap():
    im = slide()
    im[10:60, 30:870] = (60, 84, 60)
    cv2.putText(im, "Three kinds of plate boundary", (50, 46), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    cuts = paper.split(im, seen(im))
    assert len(cuts) == 1
    assert cuts[0].y0 == 0
    assert paper.clean_rim(im, seen(im))[15:55, 100:800].all()


def test_coloured_panels_are_not_split_into_pages():
    im = np.full((700, 1200, 3), 255, np.uint8)
    for i, c in enumerate(((216, 236, 252), (220, 242, 226), (250, 236, 218), (214, 240, 252))):
        x, y = 30 + (i % 2) * 590, 30 + (i // 2) * 330
        im[y : y + 300, x : x + 560] = c
        for k in range(5):
            cv2.putText(im, "Text on a panel", (x + 20, y + 50 + k * 45), cv2.FONT_HERSHEY_SIMPLEX, 1, (20, 20, 20), 2)
    assert not paper.margins(im, seen(im)).any()
    assert len(paper.split(im, seen(im))) == 1


def test_a_thick_gap_splits_and_a_time_line_does_not():
    gap = np.full((36, 900, 3), (52, 44, 40), np.uint8)
    doc = np.vstack([slide(), gap, slide(text="The next slide comes into view")])
    assert len(paper.split(doc, seen(doc), (900, 1000))) == 2
    im = slide()
    im[240:243, 20:880] = (90, 60, 92)
    assert len(paper.split(im, seen(im))) == 1


def test_a_cream_background_is_no_margin():
    im = np.full((720, 1280, 3), (238, 248, 252), np.uint8)
    cv2.circle(im, (640, 380), 260, (170, 150, 60), -1)
    cv2.putText(im, "Sustainable Development", (30, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3)
    assert not paper.margins(im, seen(im)).any()


def test_a_light_panel_next_to_the_webcam_is_no_margin():
    im = slide(1280, 720)
    im[290:690, 40:610] = (247, 240, 244)
    for k in range(7):
        cv2.putText(im, "Matching rock layers on both sides", (60, 330 + k * 50), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 40, 40), 1, cv2.LINE_AA)
    ok = seen(im)
    ok[466:, :333] = False  # a webcam picture in the corner
    assert not paper.margins(im, ok).any()


def test_fill_continues_panels_and_leaves_visible_pixels_alone():
    im = np.full((400, 800, 3), 255, np.uint8)
    im[100:300, 50:750] = (200, 230, 250)
    ok = seen(im)
    ok[150:380, 300:420] = False
    im[~ok] = 0
    out = paper.fill(im, ok)
    assert abs(out[200, 360].astype(int) - (200, 230, 250)).max() < 6
    assert out[350, 360].min() > 248
    assert (out[20:80, 20:200] == im[20:80, 20:200]).all()


def test_cut_text_only_reports_covered_writing():
    im = slide()
    ok = seen(im)
    assert paper.cut_text(im, ok)[0] == 0
    ok[430:, 700:] = False  # empty corner
    assert paper.cut_text(im, ok)[0] == 0
    ok[150:330, 300:420] = False  # right through three lines
    score, spots = paper.cut_text(paper.fill(im, ok), ok)
    assert score > 0.012
    assert len(spots) == 1


@pytest.mark.parametrize("w,h", [(5200, 2600), (2600, 5200)])
def test_huge_boards_are_split_at_an_empty_gutter(w, h):
    im = np.full((h, w, 3), 255, np.uint8)
    for y in range(80, h - 40, 60):
        for x in (60, w // 2 + 120):
            cv2.putText(im, "small writing on a big board", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    parts = paper.plates(im)
    assert len(parts) >= 2
    assert sum(p.w * p.h for p in parts) == w * h


def test_empty_input():
    im = np.full((100, 200, 3), 255, np.uint8)
    assert paper.split(im, np.zeros((100, 200), bool)) == []
    assert paper.text_height(im) == 0
