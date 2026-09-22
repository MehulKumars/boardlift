"""Runs one project at a time and tells the browser what is happening."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections import deque
from typing import Any

from ..core import pipeline
from ..core.job import Cancelled, Job, UserError, set_priority
from ..core.model import Project, Store

log = logging.getLogger("boardlift")


class Runner:
    def __init__(self, store: Store):
        self.store = store
        self.waiting: deque[str] = deque()
        self.now: str | None = None
        self.job: Job | None = None
        self.state: dict[str, dict[str, Any]] = {}  # last known progress per project, for a page that is opened later
        self.listeners: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.stop = False
        self.thread = threading.Thread(target=self._work, name="boardlift-worker", daemon=True)
