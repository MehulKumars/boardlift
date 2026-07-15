"""What the app remembers about a project: one JSON file next to the pictures."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class Options:
    presenter: bool = True  # remove the person in front of the board
    recover: bool = True  # look closer for text they cover
    erased: bool = True  # keep notes that were wiped off again
    detail: str = "balanced"  # "fast" | "balanced" | "thorough"
    gentle: bool = False  # low priority, few threads

    @classmethod
    def of(cls, d: dict[str, Any] | None) -> Options:
        ok = {f.name: f.type for f in fields(cls)}
        o = cls(**{k: v for k, v in (d or {}).items() if k in ok})
        if o.detail not in ("fast", "balanced", "thorough"):
            o.detail = "balanced"
        return o

    @property
    def step(self) -> float:
        return {"fast": 6.0, "balanced": 4.0, "thorough": 2.0}[self.detail]


@dataclass
class Page:
    id: str
    kind: str  # "slide" | "erased"
    title: str
    t: float  # first time on screen
    until: float
    seconds: float
    file: str
    w: int
    h: int
    section: str = ""
    visits: list[list[float]] = field(default_factory=list)
    views: int = 1
    hidden: float = 0.0  # 0 = nothing cut off
    spots: list[list[float]] = field(default_factory=list)  # covered places, 0..1
    recovered: int = 0  # pixels that came back from behind the presenter
    include: bool = True
    reason: str = ""  # why it was left out
    note: str = ""
    crop: list[float] | None = None  # user crop, 0..1
    text: str = ""

    @property
    def checked(self) -> bool:
        return self.hidden < 0.012


@dataclass
class Project:
    id: str
    title: str
    source: str
    created: float
    status: str = "new"  # new | working | paused | done | failed | cancelled
    error: str = ""
    options: Options = field(default_factory=Options)
    video: dict = field(default_factory=dict)
    pages: list[Page] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    gaps: list[dict] = field(default_factory=list)  # moments that aren't on any page

    def json(self) -> dict:
        return asdict(self)


class Store:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or os.environ.get("BOARDLIFT_HOME") or Path.home() / "Boardlift")
        self.root.mkdir(parents=True, exist_ok=True)

    def dir(self, pid: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", pid):
            raise KeyError(pid)
        return self.root / pid

    def new(self, title: str, source: str, options: Options) -> Project:
        base = slug(title) or "lecture"
        pid, n = base, 2
        while (self.root / pid).exists():
            pid, n = f"{base}-{n}", n + 1
        (self.root / pid).mkdir(parents=True)
        p = Project(pid, title, source, time.time(), options=options)
        self.save(p)
        return p

    def save(self, p: Project) -> None:
        d = self.dir(p.id)
        d.mkdir(parents=True, exist_ok=True)
        # write to a side file first: a crash must not leave half a project
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(p.json(), f, ensure_ascii=False, indent=1)
        replace(tmp, d / "project.json")

    def load(self, pid: str) -> Project:
        f = self.dir(pid) / "project.json"
        if not f.is_file():
            raise KeyError(pid)
        d = json.loads(f.read_text("utf-8"))
        known = {x.name for x in fields(Project)}
        pk = {x.name for x in fields(Page)}
        d = {k: v for k, v in d.items() if k in known}
        d["options"] = Options.of(d.get("options"))
        d["pages"] = [Page(**{k: v for k, v in x.items() if k in pk}) for x in d.get("pages", [])]
        return Project(**d)

    def all(self) -> list[Project]:
        out = []
        for f in self.root.glob("*/project.json"):
            try:
                out.append(self.load(f.parent.name))
            except (KeyError, ValueError, TypeError, OSError):
                continue
        return sorted(out, key=lambda p: -p.created)


def replace(src: str | Path, dst: str | Path) -> None:
    """os.replace with patience: a virus scanner or the search index may hold a new file for a moment."""
    for i in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    os.replace(src, dst)


def pretty(name: str) -> str:
    """A readable title from a file name: "plate-tectonics_01" becomes "Plate tectonics 01"."""
    s = re.sub(r"[_-]+", " ", name) if " " not in name else name
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1].upper() + s[1:] if s else "Lecture"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48].strip("-")
