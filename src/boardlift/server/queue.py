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

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        # a project that was running when the app closed can't continue by itself
        for p in self.store.all():
            if p.status in ("working", "paused", "new"):
                p.status, p.error = "cancelled", "Boardlift was closed while this was running."
                self.store.save(p)
        self.thread.start()

    # ---- events
    def send(self, pid: str, e: dict[str, Any]) -> None:
        st = self.state.setdefault(pid, {"stage": "", "value": 0.0, "detail": "", "count": 0, "done": [], "pages": []})
        if e["type"] == "stage":
            if st["stage"] and st["stage"] != e["stage"]:
                st["done"].append(st["stage"])
            st.update(stage=e["stage"], value=0.0, detail=e.get("detail", ""))
        elif e["type"] == "progress":
            st.update(value=e["value"], detail=e.get("detail", ""))
        elif e["type"] == "page":
            st["count"] = e["count"]
            st["pages"].append(e)
        msg = {"project": pid, **e}
        if self.loop and not self.loop.is_closed():
            with contextlib.suppress(RuntimeError):
                self.loop.call_soon_threadsafe(self._fan, msg)

    def _fan(self, msg: dict[str, Any]) -> None:
        for q in list(self.listeners):
            if q.full():  # a sleeping tab; it reloads the state when it wakes up
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(msg)

    # ---- control
    def add(self, pid: str) -> None:
        with self.lock:
            if pid != self.now and pid not in self.waiting:
                self.waiting.append(pid)
        self.state.pop(pid, None)
        self.wake.set()

    def cancel(self, pid: str) -> None:
        with self.lock:
            if pid in self.waiting:
                self.waiting.remove(pid)
                p = self.store.load(pid)
                p.status = "cancelled"
                self.store.save(p)
                self.send(pid, {"type": "status", "status": "cancelled"})
                return
            job = self.job if self.now == pid else None
        if job:
            job.cancel()

    def pause(self, pid: str, on: bool) -> bool:
        job = self.job if self.now == pid else None
        if not job:
            return False
        job.pause() if on else job.resume()
        self.send(pid, {"type": "status", "status": "paused" if on else "working"})
        return True

    def gentle(self, pid: str, on: bool) -> bool:
        job = self.job if self.now == pid else None
        if not job:
            return False
        job.gentle = on
        return True

    def status(self, pid: str) -> str | None:
        if pid == self.now:
            return "paused" if self.job and self.job.paused else "working"
        return "queued" if pid in self.waiting else None

    def close(self) -> None:
        self.stop = True
        if self.job:
            self.job.cancel()
        self.wake.set()
        self.thread.join(8)

    # ---- the worker thread
    def _work(self) -> None:
        while not self.stop:
            self.wake.wait()
            self.wake.clear()
            while self.waiting and not self.stop:
                with self.lock:
                    pid = self.waiting.popleft()
                    self.now = pid
                try:
                    self._one(self.store.load(pid))
                except KeyError:  # deleted while waiting
                    pass
                except Exception:
                    log.exception("worker")
                finally:
                    self.now, self.job = None, None

    def _one(self, p: Project) -> None:
        self.job = Job(lambda e: self.send(p.id, e), gentle=p.options.gentle)
        p.status, p.error, p.pages = "working", "", []
        self.store.save(p)
        self.send(p.id, {"type": "status", "status": "working"})
        t = time.monotonic()
        try:
            pipeline.run(p, self.store, self.job)
            p.status = "done"
        except Cancelled:
            p.status = "cancelled"
        except UserError as e:
            p.status, p.error = "failed", str(e)
        except MemoryError:
            p.status, p.error = "failed", "The PC ran out of memory. Close other programs, or choose the Fast setting."
        except OSError as e:
            log.exception("job %s", p.id)
            full = getattr(e, "errno", 0) == 28 or getattr(e, "winerror", 0) == 112
            p.status, p.error = "failed", "The disk is full." if full else "A file couldn't be read or written. Details are in boardlift.log."
        except Exception:
            log.exception("job %s", p.id)
            p.status, p.error = "failed", "Something went wrong inside Boardlift. Details are in boardlift.log."
        finally:
            set_priority(False)
        if p.status != "done":
            pipeline.clean_up(self.store.dir(p.id))
        self.store.save(p)
        self.send(p.id, {"type": "status", "status": p.status, "error": p.error, "pages": len(p.pages), "seconds": round(time.monotonic() - t)})
