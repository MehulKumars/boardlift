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


class Job:
    """Handed through the whole pipeline. Every loop calls `tick()`, so pause and cancel are quick."""

    def __init__(self, report: Callable[[dict[str, Any]], None] | None = None, gentle: bool = False):
        self._report = report or (lambda _: None)
        self._cancel = threading.Event()
        self._go = threading.Event()
        self._go.set()
        self._gentle = gentle
        self.stage = ""
        self._last = 0.0
        if gentle:
            set_priority(True)

    # -- control, called from the UI thread
    def cancel(self) -> None:
        self._cancel.set()
        self._go.set()

    def pause(self) -> None:
        self._go.clear()

    def resume(self) -> None:
        self._go.set()

    @property
    def paused(self) -> bool:
        return not self._go.is_set()

    @property
    def gentle(self) -> bool:
        return self._gentle

    @gentle.setter
    def gentle(self, on: bool) -> None:
        self._gentle = on
        set_priority(on)

    # -- called by the pipeline
    def tick(self) -> None:
        if self._cancel.is_set():
            raise Cancelled
        if not self._go.is_set():
            self._go.wait()
            if self._cancel.is_set():
                raise Cancelled
        if self._gentle:
            time.sleep(0.004)

    def start(self, stage: str, detail: str = "") -> None:
        self.tick()
        self.stage = stage
        self._last = 0.0
        self._report({"type": "stage", "stage": stage, "detail": detail})

    def progress(self, done: float, total: float, detail: str = "") -> None:
        self.tick()
        now = time.monotonic()
        if now - self._last < 0.15 and done < total:
            return
        self._last = now
        self._report({"type": "progress", "stage": self.stage, "value": min(done / total, 1.0) if total else 0.0, "detail": detail})

    def emit(self, kind: str, /, **data: Any) -> None:
        self._report({"type": kind, **data})

    @property
    def workers(self) -> int:
        n = os.cpu_count() or 4
        return max(1, min(2, n // 4)) if self._gentle else max(2, min(12, n - 2))

    def map(self, fn: Callable[[T], R], items: Iterable[T], workers: int | None = None, label: str = "") -> list[R]:
        """Like ThreadPoolExecutor.map, but bounded, cancellable and with progress."""
        todo = list(items)
        say = lambda k: f"{k} of {len(todo)} {label}" if label else ""
        out: list[R] = [None] * len(todo)  # type: ignore[list-item]
        if not todo:
            return out
        n = max(1, workers or self.workers)
        with ThreadPoolExecutor(n) as pool:
            live: dict[Future[R], int] = {}
            it: Iterator[tuple[int, T]] = iter(enumerate(todo))
            done = 0
            try:
                for i, x in it:
                    live[pool.submit(fn, x)] = i
                    if len(live) >= n * 2:
                        done += self._drain(live, out)
                        self.progress(done, len(todo), say(done))
                while live:
                    done += self._drain(live, out)
                    self.progress(done, len(todo), say(done))
            except BaseException:
                for f in live:
                    f.cancel()
                raise
        return out

    @staticmethod
    def _drain(live: dict, out: list) -> int:
        ready, _ = wait(live, return_when=FIRST_COMPLETED)
        for f in ready:
            out[live.pop(f)] = f.result()
        return len(ready)


def set_priority(low: bool) -> None:
    """Keep the PC responsive (video calls!) while a job runs. ffmpeg inherits the class on Windows."""
    try:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000 if low else 0x20)
        elif low:
            os.setpriority(os.PRIO_PROCESS, 0, 10)  # an unprivileged process can't raise it again
    except (OSError, AttributeError):
        pass
