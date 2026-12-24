"""Writes the finished PDF: one page per board, contents, bookmarks, links back to the video and searchable text."""

from __future__ import annotations

import functools
import io
import os
import re
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from . import ocr
from .job import Job, UserError
from .model import Page, Project, replace

FONTS = Path(__file__).resolve().parent.parent / "web" / "fonts"
PAPER = {"a4": (841.89, 595.28), "letter": (792.0, 612.0), "screen": (960.0, 540.0)}


@dataclass
class Layout:
    paper: str = "a4"  # a4 | letter | screen
    per_page: int = 1  # 1 | 2 | 4
    cover: bool = True
    contents: bool = True
    times: bool = True
    notes: bool = True  # say where text stayed covered
    search: bool = True
    quality: str = "normal"  # small | normal | print

    @classmethod
    def of(cls, d: dict[str, Any] | None) -> Layout:
        ok = {f.name for f in fields(cls)}
        o = cls(**{k: v for k, v in (d or {}).items() if k in ok})
        o.paper = o.paper if o.paper in PAPER else "a4"
        o.per_page = o.per_page if o.per_page in (1, 2, 4) else 1
        o.quality = o.quality if o.quality in ("small", "normal", "print") else "normal"
        return o


def clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def moment(url: str, t: float) -> str:
    """A link that opens the video at this second, where the site supports it."""
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([\w-]{11})", url)
    if m:
        return f"https://www.youtube.com/watch?v={m[1]}&t={int(t)}s"
    if "vimeo.com" in url:
        return f"{url.split('#')[0]}#t={int(t)}s"
    return ""


def picture(root: Path, pg: Page) -> np.ndarray:
    im = cv2.imread(str(root / "pages" / pg.file))
    if im is None:
        raise UserError(f'The picture for "{pg.title}" is missing. Run this video again.')
    if pg.crop:
        h, w = im.shape[:2]
        x0, y0, x1, y1 = pg.crop
        im = im[int(y0 * h) : max(int(y0 * h) + 8, int(y1 * h)), int(x0 * w) : max(int(x0 * w) + 8, int(x1 * w))]
    return im


OWN_FONTS = {"BL": "Figtree-Regular.ttf", "BL-B": "Figtree-Bold.ttf", "BL-X": "NotoSansDevanagari-Regular.ttf"}
# For all other scripts a font of the system is used; carrying fonts for every language would double the download
SYSTEM_FONTS = [
    *(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / x for x in ("segoeui.ttf", "YuGothR.ttc", "msyh.ttc", "msjh.ttc", "malgun.ttf", "Nirmala.ttc")),
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    *(Path("/usr/share/fonts/truetype") / x for x in ("dejavu/DejaVuSans.ttf", "wqy/wqy-microhei.ttc", "droid/DroidSansFallbackFull.ttf", "nanum/NanumGothic.ttf")),
]


@functools.lru_cache(4096)
def font_for(text: str, first: str) -> str:
    """The first registered font that has every character of `text`, or the one that has most of them."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont

    need = {ord(c) for c in text if not c.isspace() and c.isprintable()}

    def lacks(name: str) -> int:
        return len(need - pdfmetrics.getFont(name).face.charToGlyph.keys())

    best = min((first, "BL-X"), key=lacks)
    if not lacks(best):
        return best
    for f in SYSTEM_FONTS:
        name = f"SYS-{f.stem}"
        if name not in pdfmetrics.getRegisteredFontNames():
            if not f.is_file():
                continue
            try:
                pdfmetrics.registerFont(TTFont(name, str(f)))
            except (TTFError, OSError):  # a kind of font ReportLab can't embed
                continue
        if lacks(name) < lacks(best):
            best = name
        if not lacks(best):
            break
    return best


def export(p: Project, root: Path, out: Path, o: Layout, job: Job) -> Path:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader, simpleSplit
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pages = [x for x in p.pages if x.include]
    if not pages:
        raise UserError("Every page is left out. Add at least one page first.")
    for name, file in OWN_FONTS.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))

    W, H = PAPER[o.paper]
    M, head, foot = 22.0, 42.0, 24.0
    ink, soft, line, accent = HexColor("#1b1e25"), HexColor("#626a78"), HexColor("#dcdfe5"), HexColor("#9a6b00")
    url = p.video.get("url") or ""
    linked = bool(url and moment(url, 0))
    max_px, jpg = {"small": (1500, 72), "normal": (2400, 84), "print": (3600, 92)}[o.quality]

    sheets: list[list[Page]] = []
    for pg in pages:
        # two or four to a sheet, but never across a chapter, so the contents stay true
        if sheets and len(sheets[-1]) < o.per_page and sheets[-1][-1].section == pg.section:
            sheets[-1].append(pg)
        else:
            sheets.append([pg])
    groups: list[tuple[str, int]] = []  # chapter (or page title) -> first sheet
    has_sections = len({x.section for x in pages}) > 1
    for i, s in enumerate(sheets):
        for pg in s:
            name = pg.section if has_sections else pg.title
            if has_sections and groups and groups[-1][0] == name:
                continue
            if not has_sections and pg.kind == "erased":
                continue
            groups.append((name, i))
    rows = int((H - 130) // 22)
    toc = max(1, -(-len(groups) // (rows * 2))) if o.contents and len(groups) > 1 else 0
    first = int(o.cover) + toc + 1

    def face(s: str, bold: bool = False) -> str:
        return font_for(s, "BL-B" if bold else "BL")

    def short(s: str, font: str, size: float, width: float) -> str:
        if pdfmetrics.stringWidth(s, font, size) <= width:
            return s
        while s and pdfmetrics.stringWidth(s + "…", font, size) > width:
            s = s[:-1]
        return s.rstrip() + "…"

    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".part")
    os.close(fd)
    try:
        c = canvas.Canvas(tmp, pagesize=(W, H), pageCompression=1)
        c.setTitle(p.title)
        c.setCreator("Boardlift")
        if p.video.get("channel"):
            c.setSubject(f"Boards from a lecture by {p.video['channel']}")

        if o.cover:
            f, size, x = face(p.title, True), 36, 52
            lines = simpleSplit(p.title, f, size, W - 2 * x)[:3]
            y = H - 82
            for q in lines:  # the title under a highlighter, like in the app
                c.setFillColor(HexColor("#ffd84d"))
                c.roundRect(x - 7, y - 10, pdfmetrics.stringWidth(q, f, size) + 14, size + 6, 4, fill=1, stroke=0)
                c.setFillColor(ink)
                c.setFont(f, size)
                c.drawString(x, y, q)
                y -= size + 11
            who = p.video.get("channel") or ""
            info = [f"{len(pages)} pages" + (f" from a {clock(p.video['duration'])} lecture" if p.video.get("duration") else "") + (f" by {who}" if who else "")]
            if who:
                info.append(f"The content belongs to {who}. For personal study.")
            if linked:
                info.append("Tap the time on a page to open that moment in the video.")
            c.setFillColor(soft)
            for q in info:
                c.setFont(face(q), 13)
                c.drawString(x, y, short(q, face(q), 13, W - 2 * x))
                y -= 20
            # the first board runs off the bottom of the page
            im = picture(root, next((q for q in pages if q.kind != "erased"), pages[0]))
            ih, iw = im.shape[:2]
            dw = W - 2 * x
            dh, top = dw * ih / iw, y - 8
            small = im if iw <= max_px else cv2.resize(im, (max_px, max(1, round(ih * max_px / iw))), interpolation=cv2.INTER_AREA)
            _ok, b = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, jpg, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
            c.drawImage(ImageReader(io.BytesIO(b.tobytes())), x, top - dh, dw, dh)
            c.setStrokeColor(line)
            c.setLineWidth(1)
            c.rect(x, top - dh, dw, dh, fill=0, stroke=1)
            c.bookmarkPage("cover")
            c.addOutlineEntry("Cover", "cover", 0)
            c.showPage()

        for k in range(toc):
            c.setFillColor(ink)
            c.setFont("BL-B", 22)
            c.drawString(M + 18, H - 56, "Contents")
            if k == 0:
                c.bookmarkPage("toc")
                c.addOutlineEntry("Contents", "toc", 0)
            cw = (W - 2 * M - 70) / 2
            for j, (name, sheet) in enumerate(groups[k * rows * 2 : (k + 1) * rows * 2]):
                x, y = M + 18 + (j // rows) * (cw + 34), H - 92 - (j % rows) * 22
                f = face(name)
                c.setFillColor(ink)
                c.setFont(f, 11)
                c.drawString(x, y, short(name, f, 11, cw - 40))
                c.setFillColor(soft)
                c.setFont("BL", 10)
                c.drawRightString(x + cw, y, str(first + sheet))
                c.setStrokeColor(line)
                c.setLineWidth(0.5)
                c.line(x, y - 6, x + cw, y - 6)
                c.linkRect("", f"s{sheet}", (x, y - 6, x + cw, y + 13), relative=0, Border="[0 0 0]")
            c.showPage()

        seen: set[str] = set()
        for i, s in enumerate(sheets):
            job.progress(i, len(sheets), f"page {i + 1} of {len(sheets)}")
            c.bookmarkPage(f"s{i}")
            for pg in s:
                if has_sections and pg.section not in seen:
                    c.addOutlineEntry(pg.section or "Start", f"s{i}", 0, closed=True)
                    seen.add(pg.section)
                c.addOutlineEntry(pg.title, f"s{i}", int(has_sections))
            lead = s[0]
            c.setFillColor(soft)
            if lead.section and lead.section != lead.title:
                f = face(lead.section)
                c.setFont(f, 8.5)
                c.drawString(M, H - 15, short(lead.section, f, 8.5, W * 0.6))
            if o.per_page == 1:
                f = face(lead.title, True)
                c.setFillColor(ink)
                c.setFont(f, 13)
                c.drawString(M, H - 31, short(lead.title, f, 13, W - 2 * M - 110))
                if o.times:
                    _time(c, lead, url, W - M, H - 29, 9.5, accent)
            c.setStrokeColor(line)
            c.setLineWidth(0.6)
            c.line(M, H - 37, W - M, H - 37)
            c.setFillColor(soft)
            c.setFont("BL", 8.5)
            c.drawCentredString(W / 2, 10, str(first + i))
            low = foot
            notes = [x for x in s if o.notes and (x.note or not x.checked)]
            if notes:
                text = "  ".join((f"{x.title}: " if len(s) > 1 else "") + (x.note or "Part of this page stays covered by the presenter for the whole video.") for x in notes)
                f = face(text)
                rowsn = simpleSplit(text, f, 9, W - 2 * M - 18)[:4]
                hh = 12 * len(rowsn) + 9
                c.setFillColor(HexColor("#fff7dd"))
                c.setStrokeColor(HexColor("#e6cd7a"))
                c.roundRect(M, low - 2, W - 2 * M, hh, 4, fill=1, stroke=1)
                c.setFillColor(HexColor("#4d3c00"))
                c.setFont(f, 9)
                for k, q in enumerate(rowsn):
                    c.drawString(M + 9, low + hh - 14 - 12 * k, q)
                low += hh + 5
            for (x, y, w, h), pg in zip(_cells(o.per_page, len(s), M, low, W - 2 * M, H - head - low), s, strict=False):
                cap = 14.0 if o.per_page > 1 else 0.0
                im = picture(root, pg)
                ih, iw = im.shape[:2]
                z = min(w / iw, (h - cap) / ih)
                dw, dh = iw * z, ih * z
                px, py = x + (w - dw) / 2, y + (h - cap - dh) / 2 if o.per_page == 1 else y + h - cap - dh
                limit = max_px if o.per_page == 1 else int(max_px * 0.62)
                small = im if iw <= limit else cv2.resize(im, (limit, max(1, round(ih * limit / iw))), interpolation=cv2.INTER_AREA)
                _ok, b = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, jpg, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
                c.drawImage(ImageReader(io.BytesIO(b.tobytes())), px, py, dw, dh)
                if cap:
                    c.setStrokeColor(line)
                    c.rect(px, py, dw, dh, fill=0, stroke=1)
                    f = face(pg.title, True)
                    c.setFillColor(ink)
                    c.setFont(f, 9)
                    c.drawString(px, y + h - 10, short(pg.title, f, 9, dw - 60))
                    if o.times:
                        _time(c, pg, url, px + dw, y + h - 10, 8.5, accent)
                if o.search:
                    _text_layer(c, im, px, py, dh, z, pdfmetrics)
            c.showPage()
        c.save()
        replace(tmp, out)
    except PermissionError as e:
        raise UserError(f"{out.name} is open in another program. Close it and try again.") from e
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    job.progress(1, 1)
    return out


def _time(c: Any, pg: Page, url: str, right: float, y: float, size: float, color: Any) -> None:
    s = clock(pg.t)
    c.setFillColor(color)
    c.setFont("BL-B", size)
    c.drawRightString(right, y, s)
    to = moment(url, pg.t) if url else ""
    if to:
        w = c.stringWidth(s, "BL-B", size)
        c.linkURL(to, (right - w - 6, y - 5, right + 4, y + size + 3))


def _cells(per: int, n: int, x: float, y: float, w: float, h: float) -> list[tuple[float, float, float, float]]:
    g = 12.0
    if per == 1:
        return [(x, y, w, h)]
    if per == 2:  # stacked: slides are wide, so this is larger than side by side
        hh = (h - g) / 2
        return [(x, y + hh + g, w, hh), (x, y, w, hh)]
    ww, hh = (w - g) / 2, (h - g) / 2
    return [(x + (k % 2) * (ww + g), y + (1 - k // 2) * (hh + g), ww, hh) for k in range(4)]


def _text_layer(c: Any, im: np.ndarray, px: float, py: float, dh: float, z: float, pm: Any) -> None:
    """Invisible words on top of the picture, so search and copy work."""
    lines = ocr.read(im)
    if not lines:
        return
    c.saveState()  # or everything drawn afterwards would be invisible too
    t = c.beginText()
    t.setTextRenderMode(3)
    for ln in lines:
        for w in ln:
            size = max(2.0, w.h * z)
            f = font_for(w.text, "BL")
            tw = pm.stringWidth(w.text, f, size)
            if tw <= 0:
                continue
            t.setFont(f, size)
            t.setHorizScale(100 * w.w * z / tw)
            t.setTextOrigin(px + w.x * z, py + dh - (w.y + w.h * 0.85) * z)
            t.textOut(w.text + " ")
    c.drawText(t)
    c.restoreState()
