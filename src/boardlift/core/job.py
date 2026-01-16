"""Progress, pause, cancel and "gentle mode" for long-running work."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")


class Cancelled(Exception):
    """The user stopped the job."""


class UserError(Exception):
    """Something the user can act on. The message is shown as it is."""
