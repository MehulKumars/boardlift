import cv2
import numpy as np
import pytest

from boardlift.core import media, ocr, pdf, pipeline, register, segment, views
from boardlift.core.job import Cancelled, Job
from boardlift.core.model import Options, Page, Store, pretty, slug


def test_stats_match_numpy():
    r = np.random.default_rng(1)
    part, hide = r.integers(0, 256, (7, 70, 40, 3), np.uint8), r.random((7, 70, 40)) < 0.4
    hide[:, 3, 3] = True
    med, lo, hi = views._stats(part, hide)
    p = part.astype(float)
    p[hide] = np.nan
    ok = ~hide.all(0)
    assert (lo[ok] == np.nanmin(p, 0)[ok]).all()
    assert (hi[ok] == np.nanmax(p, 0)[ok]).all()
    odd = ok & ((~hide).sum(0) % 2 == 1)
    assert (med[odd] == np.nanmedian(p, 0)[odd]).all()
    assert (med[3, 3] == 255).all()


def edge(i, j, s, t, n=60, inl=60):
    p = np.random.default_rng(i * 7 + j).random((n, 2)) * (1800, 1000) + 40
    return register.Edge(i, j, inl, s, np.array(t, float), 0.97, 0.95, 0.6, p, p * s + t)


def runs(n):
    return [segment.Run(i, i, i + 3, i, i + 3) for i in range(n)]


def test_views_of_one_board_are_placed_exactly():
    E = [edge(0, 1, 2.0, (-300, -100)), edge(1, 2, 0.5, (40, 30)), edge(3, 4, 1.0, (0, -400))]
    b = register.group(5, runs(5), E, (1920, 1080))
    assert [x.views for x in b] == [[0, 1, 2], [3, 4]]
    for e in E[:2]:
        a, c = b[0].views.index(e.i), b[0].views.index(e.j)
        assert np.abs((e.p * b[0].s[a] + b[0].t[a]) - (e.q * b[0].s[c] + b[0].t[c])).max() < 0.5


def test_one_wrong_match_does_not_bend_a_board():
    good = [edge(0, 1, 1.0, (0, -200), inl=90), edge(0, 2, 1.0, (0, -420), inl=90), edge(1, 2, 1.0, (0, -220), inl=90)]
    b = register.group(3, runs(3), [*good, edge(0, 2, 1.9, (500, 300), inl=25)], (1920, 1080))
    assert len(b) == 1
    assert np.allclose(b[0].s / b[0].s[0], 1, atol=0.02)


def test_visits_join_short_gaps():
    assert pipeline._visits([(0, 10), (12, 20), (100, 130)]) == [[0, 20], [100, 130]]
    assert pipeline._main([[5, 6], [400, 900]]) == 400  # a glimpse in the introduction doesn't decide the order


def test_stretches_cover_the_time_evenly():
    s = views._stretches(100, 700, 60)
    assert len(s) == 12
    assert all(100 <= a < b <= 700 for a, b in s)
    assert views._stretches(0, 20, 60) == [(0, 20)]


def lecture(n=80, cam=None, bar=False):
    """Small grey frames: a new slide every four samples, perhaps a webcam picture in the corner."""
    r = np.random.default_rng(3)
    f = np.full((n, 270, 480), 250, np.uint8)
    wall = r.integers(90, 150, (60, 80)).astype(np.uint8)
    for i in range(n):
        k = np.random.default_rng(i // 4)
        for y in range(20, 230, 16):
            f[i, y : y + 5, 20 : 20 + int(k.integers(100, 400))] = 40
        if cam and cam[0] <= i < cam[1]:
            f[i, 200:260, 400:480] = wall
            f[i, 222:260, 425 + i % 3 : 455 + i % 3] = 30 + 20 * (i % 2)
        if bar:
            f[i, 260:] = 25
    return f


@pytest.mark.parametrize("bar", [False, True])
def test_a_webcam_picture_is_found_with_its_start_and_end(bar):
    (s, e, box), *more = segment.find_cams(lecture(cam=(24, 70), bar=bar), Job())
    assert not more
    assert abs(s - 24) <= 1
    assert abs(e - 69) <= 1
    assert np.abs(np.array(box) - (400, 200, 480, 260)).max() <= 8


def test_slides_without_a_webcam_give_none():
    assert segment.find_cams(lecture(), Job()) == []
    assert segment.find_cams(lecture(bar=True), Job()) == []
    assert segment.find_cams(np.full((50, 270, 480), 250, np.uint8), Job()) == []


def line(text, y=10, h=20):
    return [ocr.Word(w, 10 + i * 50, y, 45, h) for i, w in enumerate(text.split())]


def test_titles():
    body = [line("the crust is broken into large pieces that move slowly", 200 + i * 30, 12) for i in range(4)]
    assert ocr.title([line("2. Three kinds of plate boundary", 12, 26), *body], 900, 500) == "2. Three kinds of plate boundary"
    assert ocr.title([line("UNION BUDGET OF INDIA", 12, 26), *body], 900, 500) == "Union Budget of India"


def test_misread_handwriting_gives_no_title():
    junk = [line("Cnmoss VaLue Mu.u;plieh pndue.&) Ac±ivity"), line("lQanh t dhoQ inbbuMenfr teuoFq")]
    assert not ocr.readable(junk)
    assert ocr.title(junk, 900, 500) == ""


def test_heading_bars_are_found_for_tesseract():
    im = np.full((900, 1600, 3), 250, np.uint8)
    im[40:110, 50:1550] = (110, 74, 32)
    cv2.putText(im, "Inside the Earth", (80, 92), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 3, cv2.LINE_AA)
    im[300:360, 50:1550] = (110, 74, 32)  # a bar without text is decoration
    bars = ocr._bars(im)
    assert len(bars) == 1
    assert abs(bars[0][1] - 40) < 8
    assert ocr._bars(255 - im) == []  # a dark board is read as it is


@pytest.mark.parametrize("msg,want", [("ERROR: [youtube] Private video. Sign in", "private"), ("Sign in to confirm you're not a bot", "sign-in"), ("<urlopen error timed out>", "internet"), ("HTTP Error 403: Forbidden", "refused")])
def test_download_errors_are_explained(msg, want):
    assert want in media._explain(msg)


def test_job_map_keeps_order_and_cancels():
    j = Job()
    assert j.map(lambda x: x * 2, range(50)) == list(range(0, 100, 2))
    j.cancel()
    with pytest.raises(Cancelled):
        j.map(lambda x: x, range(5))


def test_job_map_passes_errors_on():
    with pytest.raises(ZeroDivisionError):
        Job().map(lambda x: 1 // x, [1, 0, 2])


def test_store_survives_unknown_fields_and_bad_ids(tmp_path):
    st = Store(tmp_path)
    p = st.new("Läcture / one", "x.mp4", Options())
    p.pages = [Page("p0001", "slide", "A", 1, 2, 1, "p0001.jpg", 10, 10)]
    st.save(p)
    f = tmp_path / p.id / "project.json"
    f.write_text(f.read_text("utf-8").replace('"title": "A"', '"title": "A", "new_field": 1'), "utf-8")
    assert st.load(p.id).pages[0].title == "A"
    for bad in ("../x", "", "a/b", "C:"):
        with pytest.raises(KeyError):
            st.load(bad)


def test_names():
    assert slug("Économie & Finance: one shot!") == "economie-finance-one-shot"
    assert pretty("plate-tectonics_01") == "Plate tectonics 01"
    assert Options.of({"detail": "nonsense", "x": 1}).detail == "balanced"
    assert pdf.moment("https://youtu.be/abcdefghijk?si=1", 75.9) == "https://www.youtube.com/watch?v=abcdefghijk&t=75s"
    assert pdf.clock(3725) == "1:02:05"
