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
