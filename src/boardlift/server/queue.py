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


