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


def test_pages_and_files(app):
    assert app.get("/").status_code == 200
    d = app.get("/api/projects/demo").json()
    assert [x["title"] for x in d["list"]] == ["Page 1", "Page 2", "Page 3"]
    assert app.get("/files/demo/p0001.thumb.jpg").headers["content-type"] == "image/jpeg"
    for bad in ("project.json", "..%2Fdemo%2Fproject.json", "p0001.jpg%00", "work/x.jpg"):
        assert app.get(f"/files/demo/{bad}").status_code == 404


def test_other_sites_are_locked_out(app):
    assert app.get("/api/projects", headers={"host": "evil.example"}).status_code == 403
    assert app.post("/api/projects", json={"source": "x"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert app.get("/api/projects", headers={"host": "127.0.0.1:5000"}).status_code == 200


def test_only_the_website_may_ask_if_the_app_runs(app):
    ours = app.get("/api/hello", headers={"origin": "https://mehulkumars.github.io"})
    assert ours.json()["app"] == "boardlift" and ours.headers["access-control-allow-origin"] == "https://mehulkumars.github.io"
    assert "access-control-allow-origin" not in app.get("/api/hello", headers={"origin": "https://example.com"}).headers
    # and it may read or start nothing else
    for path in ("/api/info", "/api/projects", "/api/projects/demo"):
        assert "access-control-allow-origin" not in app.get(path, headers={"origin": "https://mehulkumars.github.io"}).headers
    assert app.post("/api/projects", json={"source": "https://youtu.be/x"}, headers={"origin": "https://mehulkumars.github.io"}).status_code == 403


def test_edit_and_order(app):
    r = app.patch("/api/projects/demo", json={"pages": {"p0002": {"title": " New ", "include": False, "crop": [0.1, 0.1, 0.9, 2]}}, "order": ["p0003", "p0001", "p0002"]}).json()
    assert [x["id"] for x in r["list"]] == ["p0003", "p0001", "p0002"]
    last = r["list"][2]
    assert (last["title"], last["include"], last["reason"], last["crop"]) == ("New", False, "Left out by you", [0.1, 0.1, 0.9, 1.0])
    r = app.patch("/api/projects/demo", json={"order": ["p0001"], "pages": {"p0002": {"crop": [0.5, 0.5, 0.5, 0.5]}}}).json()
    assert len(r["list"]) == 3
    assert r["list"][2]["crop"] is None


def test_export_with_any_title(app):
    titles = {"p0001": {"title": "मौद्रिक नीति", "note": "long " * 180}, "p0002": {"title": "日本語のタイトル 😀"}, "p0003": {"title": "x" * 200}}
    app.patch("/api/projects/demo", json={"title": 'A/B: "C"?', "pages": titles})
    for o in ({}, {"per_page": 4, "paper": "letter"}, {"paper": "screen", "cover": False, "quality": "print"}, {"paper": "nonsense", "per_page": 99}):
        r = app.post("/api/projects/demo/export", json=o)
        assert r.status_code == 200, r.text
        assert app.get(r.json()["url"]).status_code == 200


def test_export(app):
    r = app.post("/api/projects/demo/export", json={"per_page": 2, "search": False})
    assert r.status_code == 200
    assert app.get(r.json()["url"]).content[:5] == b"%PDF-"
    app.patch("/api/projects/demo", json={"pages": {f"p000{i}": {"include": False} for i in (1, 2, 3)}})
    assert "left out" in app.post("/api/projects/demo/export", json={}).json()["error"]


def test_bad_sources(app, tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    assert app.post("/api/projects", json={"source": ""}).status_code == 400
    assert app.post("/api/projects", json={"source": "C:/nope.mp4"}).status_code == 400
    assert "format" in app.post("/api/projects", json={"source": str(tmp_path / "notes.txt")}).json()["error"]
    assert app.put("/api/upload?name=virus.exe", content=b"x").status_code == 400
    assert app.post("/api/projects", content=b"[1]").status_code == 400


def test_a_broken_video_fails_with_a_reason(app):
    pid = app.put("/api/upload?name=my_talk.mp4", content=b"this is not a video").json()["id"]
    for _ in range(100):
        d = app.get(f"/api/projects/{pid}").json()
        if d["status"] == "failed":
            break
        time.sleep(0.1)
    assert d["title"] == "My talk"
    assert "video" in d["error"]
    assert app.delete(f"/api/projects/{pid}").status_code == 204
    assert app.get(f"/api/projects/{pid}").status_code == 404
