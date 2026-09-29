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


