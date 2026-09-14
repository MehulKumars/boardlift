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
