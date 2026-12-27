"""The local web app: a small JSON API plus the files of the interface. Listens on this PC only."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlparse

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .. import __version__
from ..core import media, ocr, pdf, presenter
from ..core.job import Job, UserError
from ..core.model import Options, Page, Project, Store, pretty
from .queue import Runner

WEB = Path(__file__).resolve().parent.parent / "web"
MAX_JSON = 2_000_000
PORT = 47123  # always tried first, so that Boardlift's website can find the app
WEBSITE = "https://mehulkumars.github.io"


class LocalOnly(BaseHTTPMiddleware):
    """Other websites must not be able to talk to the app through the user's browser (DNS rebinding, CSRF)."""

    async def dispatch(self, request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ("127.0.0.1", "localhost", "::1", "testserver"):
            return JSONResponse({"error": "Boardlift only answers on this PC."}, 403)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "Request from another site refused."}, 403)
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        return r


def create_app(store: Store | None = None) -> Starlette:
    store = store or Store()
    logging.basicConfig(filename=store.root / "boardlift.log", level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    run = Runner(store)
    edits: dict[str, asyncio.Lock] = {}

    def load(request: Request) -> Project:
        try:
            return store.load(request.path_params["pid"])
        except (KeyError, ValueError):
            raise HTTPException(404, "This project doesn't exist any more.") from None

    async def body(request: Request) -> dict:
        raw = await request.body()
        if len(raw) > MAX_JSON:
            raise HTTPException(413, "Too much data.")
        try:
            d = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "This isn't valid JSON.") from None
        if not isinstance(d, dict):
            raise HTTPException(400, "An object was expected.")
        return d

    def brief(p: Project) -> dict:
        inc = [x for x in p.pages if x.include]
        return {"id": p.id, "title": p.title, "created": p.created, "status": run.status(p.id) or p.status, "error": p.error, "pages": len(inc), "check": sum(not x.checked for x in inc),
                "duration": p.video.get("duration") or 0, "channel": p.video.get("channel") or "", "cover": (inc or p.pages)[0].file if p.pages else "", "progress": run.state.get(p.id)}

    def detail(p: Project) -> dict:
        d = brief(p)
        src = p.video.get("url") or ""
        d.update(url=src, options=p.options.__dict__, stats=p.stats, video=Path(p.video.get("path") or "").is_file(), local=not media.is_url(p.source),
                 list=[{**x.__dict__, "checked": x.checked, "text": "", "link": pdf.moment(src, x.t) if src else ""} for x in p.pages])
        return d

    # ---- routes
    async def hello(request: Request) -> JSONResponse:
        """The only thing our website may read: that the app is running. It then opens the app with a link filled in,
        and nothing happens until someone presses the button there."""
        r = JSONResponse({"app": "boardlift", "version": __version__}, headers={"Cache-Control": "no-store", "Vary": "Origin"})
        if request.headers.get("origin") == WEBSITE:
            r.headers["Access-Control-Allow-Origin"] = WEBSITE
        return r

    async def info(_: Request) -> JSONResponse:
        try:
            ff = bool(media.ffmpeg())
        except UserError:
            ff = False
        free = shutil.disk_usage(store.root).free
        return JSONResponse({"version": __version__, "ffmpeg": ff, "ocr": ocr.engine(), "model": presenter.model_ready(), "modelMb": presenter.MODEL_MB, "folder": str(store.root), "freeGb": round(free / 1e9, 1), "desktop": bool(os.environ.get("BOARDLIFT_WINDOW"))})

    async def index(_: Request) -> JSONResponse:
        return JSONResponse([brief(p) for p in await asyncio.to_thread(store.all)])

    async def create(request: Request) -> JSONResponse:
        d = await body(request)
        src = str(d.get("source") or "").strip().strip('"')
        if not src:
            raise HTTPException(400, "Paste a link or choose a video first.")
        o = Options.of(d.get("options"))
        if media.is_url(src):
            title = urlparse(src).netloc.removeprefix("www.")
        else:
            f = Path(src).expanduser()
            if not f.is_file():
                raise HTTPException(400, "This isn't a link, and no file with this name exists.")
            if f.suffix.lower() not in media.VIDEO_EXT:
                raise HTTPException(400, f"{f.suffix or 'This file'} isn't a video format Boardlift knows.")
            src, title = str(f), pretty(f.stem)
        p = store.new(title, src, o)
        run.add(p.id)
        return JSONResponse(brief(p), 201)

    async def upload(request: Request) -> JSONResponse:
        """The browser can't hand over a path, so a dropped file is streamed in. Never held in memory."""
        name = Path(request.query_params.get("name") or "video.mp4").name
        if Path(name).suffix.lower() not in media.VIDEO_EXT:
            raise HTTPException(400, "This isn't a video format Boardlift knows.")
        size = int(request.headers.get("content-length") or 0)
        if size and size > shutil.disk_usage(store.root).free - 2_000_000_000:
            raise HTTPException(507, "There isn't enough free disk space for this video.")
        try:
            o = Options.of(json.loads(request.query_params.get("options") or "{}"))
        except ValueError:
            o = Options()
        p = store.new(pretty(Path(name).stem), "", o)
        dest = store.dir(p.id) / "video" / ("video" + Path(name).suffix.lower())
        dest.parent.mkdir(parents=True, exist_ok=True)
        got = 0
        try:
            with open(dest, "wb") as f:
                async for chunk in request.stream():
                    await asyncio.to_thread(f.write, chunk)
                    got += len(chunk)
        except BaseException:
            shutil.rmtree(store.dir(p.id), ignore_errors=True)
            raise
        if got == 0 or (size and got < size):
            shutil.rmtree(store.dir(p.id), ignore_errors=True)
            raise HTTPException(400, "The file didn't arrive completely. Please try again.")
        p.source = str(dest)
        store.save(p)
        run.add(p.id)
        return JSONResponse(brief(p), 201)

    async def show(request: Request) -> JSONResponse:
        return JSONResponse(detail(load(request)))

    async def change(request: Request) -> JSONResponse:
        pid = request.path_params["pid"]
        async with edits.setdefault(pid, asyncio.Lock()):
            p, d = load(request), await body(request)
            if run.status(pid):
                raise HTTPException(409, "This video is still being processed.")
            if isinstance(d.get("title"), str) and d["title"].strip():
                p.title = d["title"].strip()[:200]
            by = {x.id: x for x in p.pages}
            for pgid, new in (d.get("pages") or {}).items():
                if pgid in by and isinstance(new, dict):
                    _edit(by[pgid], new)
            order = d.get("order")
            if isinstance(order, list) and sorted(order) == sorted(by):
                p.pages = [by[x] for x in order]
            await asyncio.to_thread(store.save, p)
            return JSONResponse(detail(p))

    async def delete(request: Request) -> Response:
        p = load(request)
        run.cancel(p.id)
        for _ in range(60):
            if run.now != p.id:
                break
            await asyncio.sleep(0.1)
        shutil.rmtree(store.dir(p.id), ignore_errors=True)
        run.state.pop(p.id, None)
        return Response(status_code=204)

    async def action(request: Request) -> JSONResponse:
        p, what = load(request), request.path_params["what"]
        if what == "cancel":
            run.cancel(p.id)
        elif what in ("pause", "resume"):
            run.pause(p.id, what == "pause")
        elif what == "gentle":
            run.gentle(p.id, bool((await body(request)).get("on")))
        elif what == "retry":
            if run.status(p.id):
                raise HTTPException(409, "This video is already being processed.")
            d = await body(request)
            if d.get("options"):
                p.options = Options.of(d["options"])
            if not media.is_url(p.source) and not Path(p.source).is_file():
                raise HTTPException(400, "The video file isn't there any more.")
            p.status = "new"
            store.save(p)
            run.add(p.id)
        else:
            raise HTTPException(404, "Unknown action.")
        return JSONResponse(brief(p))

    async def export(request: Request) -> JSONResponse:
        p, d = load(request), await body(request)
        if run.status(p.id):
            raise HTTPException(409, "This video is still being processed.")
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", p.title).strip(" .")[:90] or "Boards"
        out = store.dir(p.id) / f"{name}.pdf"
        job = Job(lambda e: run.send(p.id, {**e, "type": "export"}) if e["type"] == "progress" else None)
        try:
            await asyncio.to_thread(pdf.export, p, store.dir(p.id), out, pdf.Layout.of(d), job)
        except UserError as e:
            raise HTTPException(400, str(e)) from e
        return JSONResponse({"url": f"/files/{p.id}/{quote(out.name)}", "name": out.name, "size": out.stat().st_size, "path": str(out)})

    async def reveal(request: Request) -> Response:
        """Shows the project folder (or one file in it) in the file manager."""
        d = store.dir(load(request).id)
        name = (await body(request)).get("name")
        f = (d / str(name)).resolve() if name else d
        if d.resolve() not in (f, *f.parents) or not f.exists():
            raise HTTPException(404, "This file doesn't exist any more.")
        if sys.platform == "win32":
            # Explorer wants quotes around the path only, not around "/select,path" as a list would give it
            subprocess.Popen(f'explorer /select,"{f}"' if f.is_file() else f'explorer "{f}"')
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(f.parent if f.is_file() else f)])
        return Response(status_code=204)

    async def free(request: Request) -> JSONResponse:
        """Deletes the downloaded video, keeps pages and PDF."""
        p = load(request)
        if run.status(p.id):
            raise HTTPException(409, "This video is still being processed.")
        shutil.rmtree(store.dir(p.id) / "video", ignore_errors=True)
        return JSONResponse(detail(p))

    async def files(request: Request) -> Response:
        p, name = load(request), request.path_params["name"]
        root = store.dir(p.id)
        if name.lower().endswith(".pdf") and "/" not in name:
            f = root / name
            return FileResponse(f, filename=name) if f.is_file() else Response(status_code=404)
        if not re.fullmatch(r"p\d{4,}(\.thumb|\.raw)?\.jpg", name):
            return Response(status_code=404)
        f = root / "pages" / name
        return FileResponse(f, headers={"Cache-Control": "private, max-age=3600"}) if f.is_file() else Response(status_code=404)

    async def events(request: Request) -> StreamingResponse:
        q: asyncio.Queue = asyncio.Queue(400)
        run.listeners.add(q)

        async def stream():
            try:
                yield ": hello\n\n"
                while not run.stop:
                    try:
                        e = await asyncio.wait_for(q.get(), 15)
                        yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"
                    except TimeoutError:
                        yield ": still here\n\n"
            finally:
                run.listeners.discard(q)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def home(_: Request) -> FileResponse:
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    async def problem(_: Request, e: Exception) -> JSONResponse:
        if isinstance(e, HTTPException):
            return JSONResponse({"error": e.detail}, e.status_code)
        logging.getLogger("boardlift").exception("request", exc_info=e)
        return JSONResponse({"error": "Something went wrong. Details are in boardlift.log."}, 500)

    @contextlib.asynccontextmanager
    async def life(_: Starlette):
        run.start(asyncio.get_running_loop())
        yield
        await asyncio.to_thread(run.close)

    p = "/api/projects/{pid}"
    app = Starlette(
        routes=[
            Route("/", home),
            Route("/api/hello", hello),
            Route("/api/info", info),
            Route("/api/events", events),
            Route("/api/projects", index),
            Route("/api/projects", create, methods=["POST"]),
            Route("/api/upload", upload, methods=["PUT"]),
            Route(p, show),
            Route(p, change, methods=["PATCH"]),
            Route(p, delete, methods=["DELETE"]),
            Route(p + "/export", export, methods=["POST"]),
            Route(p + "/reveal", reveal, methods=["POST"]),
            Route(p + "/free", free, methods=["POST"]),
            Route(p + "/do/{what}", action, methods=["POST"]),
            Route("/files/{pid}/{name:path}", files),
            Mount("/", StaticFiles(directory=WEB)),
        ],
        middleware=[Middleware(LocalOnly)],
        exception_handlers={HTTPException: problem, Exception: problem},
        lifespan=life,
    )
    app.state.runner, app.state.store = run, store
    return app


def _edit(pg: Page, d: dict) -> None:
    if isinstance(d.get("title"), str):
        pg.title = d["title"].strip()[:200] or pg.title
    if isinstance(d.get("note"), str):
        pg.note = d["note"].strip()[:1000]
    if isinstance(d.get("include"), bool):
        pg.include = d["include"]
        if pg.include:
            pg.reason = ""
        elif not pg.reason:
            pg.reason = "Left out by you"
    if "crop" in d:
        c = d["crop"]
        if c is None:
            pg.crop = None
        elif isinstance(c, list) and len(c) == 4 and all(isinstance(x, int | float) for x in c):
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(x))) for x in c)
            pg.crop = [x0, y0, x1, y1] if x1 - x0 > 0.03 and y1 - y0 > 0.03 else None
