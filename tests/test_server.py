import time

import cv2
import numpy as np
import pytest
from starlette.testclient import TestClient

from boardlift.core.model import Options, Page, Store
from boardlift.server.app import create_app


@pytest.fixture
def app(tmp_path):
    st = Store(tmp_path)
    p = st.new("Demo", "demo.mp4", Options())
    (tmp_path / p.id / "pages").mkdir()
    for i in range(1, 4):
        for k in ("", ".thumb", ".raw"):
            cv2.imwrite(str(tmp_path / p.id / "pages" / f"p000{i}{k}.jpg"), np.full((300, 500, 3), 255, np.uint8))
        p.pages.append(Page(f"p000{i}", "slide", f"Page {i}", i * 10, i * 10 + 9, 9, f"p000{i}.jpg", 500, 300, visits=[[i * 10, i * 10 + 9]]))
    p.status = "done"
    st.save(p)
    with TestClient(create_app(st)) as c:
        yield c
