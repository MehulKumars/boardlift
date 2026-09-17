"""The whole way from a video to a PDF, on a lecture drawn for this test."""

import shutil

import pytest

from boardlift.core import pdf, pipeline, presenter
from boardlift.core.job import Cancelled, Job
from boardlift.core.model import Options, Store

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def lecture(tmp_path_factory):
    import make_demo

    f = tmp_path_factory.mktemp("video") / "plate-tectonics.mp4"
    make_demo.render(f, fps=6, scale=0.6667)
    return f


def convert(lecture, tmp_path, **o):
    st = Store(tmp_path)
    p = st.new("demo", str(lecture), Options(**o))
    return st, pipeline.run(p, st, Job())


def check(st, p):
    slides = [x for x in p.pages if x.include and x.kind == "slide"]
    assert len(slides) == 4
    assert [round(x.t) for x in slides] == sorted(round(x.t) for x in slides)
    assert sum(len(x.visits) > 1 for x in slides) == 2  # two slides were shown again later
    notes = [x for x in p.pages if x.kind == "erased"]
    assert len(notes) == 1
    assert 80 < notes[0].t < 96
    assert any(x.reason == "Title card" for x in p.pages)
    out = pdf.export(p, st.dir(p.id), st.root / "out.pdf", pdf.Layout(), Job())
    assert out.stat().st_size > 50_000
    assert not (st.dir(p.id) / "work").exists()


@pytest.mark.skipif(not presenter.model_ready(), reason="the presenter model isn't downloaded")
def test_presenter_is_removed(lecture, tmp_path):
    st, p = convert(lecture, tmp_path)
    check(st, p)
    assert lecture.is_file()  # the video belongs to the user and is never touched
    assert sum(not x.checked for x in p.pages if x.include) <= 2  # two spots are never visible at this frame rate


def test_cancel_stops_quickly(lecture, tmp_path):
    st = Store(tmp_path)
    p = st.new("demo", str(lecture), Options(presenter=False))
    job = Job(lambda e: job.cancel() if e.get("stage") == "slides" else None)
    with pytest.raises(Cancelled):
        pipeline.run(p, st, job)
    pipeline.clean_up(st.dir(p.id))
    assert not (st.dir(p.id) / "work").exists()


def test_clean_lecture_without_presenter(tmp_path):
    import make_demo

    f = tmp_path / "v.mp4"
    make_demo.render(f, fps=6, scale=0.6667, presenter_on=False)
    st, p = convert(f, tmp_path / "home", presenter=False, detail="balanced")
    check(st, p)
    shutil.rmtree(tmp_path / "home")
