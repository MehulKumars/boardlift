# How Boardlift works

A lecture video shows the same board thousands of times: half written, zoomed in, scrolled, with someone's head in the way. Boardlift collects all of those views and puts the one complete board back together. The steps below are the stages you see in the app and on the website.

## 1. Read the video

Only keyframes are decoded, one every few seconds, which is about 50 times faster than decoding every frame. Videos with rare keyframes fall back to a full decode. A small grey copy of each sample stays in memory. The full frame goes to disk only if something changed. Black bars around the picture are cut off while decoding, so no later stage sees them.

## 2. Find the presenter's place, then the slides

Writing touches a spot once or twice. A person moves all the time. Counting how often each area changes shows where the presenter sits. A webcam picture whose owner hardly moves is found the other way round: it is a small rectangle in a corner that stays the same on every slide, with a person in it.

The video is then cut wherever the board itself jumps: next slide, scroll, zoom. Each cut gets a second, closer look at four frames a second, so writing added right before a slide change isn't lost and a slide shown for two seconds is still seen.

## 3. Remove the presenter

A segmentation network ([U²-Net](https://github.com/xuebinqin/U-2-Net)) outlines the person in up to ten frames of every view. A second check catches dark chairs, which the network tends to miss. Each pixel is then filled from the newest frame in which it was visible. Close to the person, frames vote, so a hand the network missed in one frame doesn't end up on the page.

## 4. Match views of the same board

Every view is described by local features (SIFT). A shared index suggests pairs that look alike, and each pair is checked properly: the two views are laid over each other, and the ink has to agree in the whole overlap, not just in a logo or a header. This is how two slides from one template stay apart.

Matching pairs are joined into boards. When two groups meet, all matches between them vote on the fit, so one wrong match can't bend a board. A least-squares fit then gives every view an exact scale and position.

The same data reveals things that are fixed to the screen. If text that is visible in one view goes missing at the same screen position in most others, something opaque sits there, like the white card behind a webcam picture. Toolbars show up as pixels that stay put while the board moves.

## 5. Put the boards together

Views are painted in the order they were shown, so the final state of the writing wins. Then closer zooms replace coarser ones wherever both show the same thing. Grey viewer margins and page gaps are cut away. A margin reaches the outer edge and has no writing on it, which is how it differs from a panel on a slide. Boards too large for one sheet are split along an empty gutter.

## 6. Recover hidden text

If lines of text run into a covered area, the app goes back to the video and watches that spot in short stretches spread over the time the board was on screen. People lean away now and then. Whatever never becomes visible is filled with the slide's background and marked **To check**. Boardlift never invents text.

## 7. Find erased notes

Teachers work through an example, wipe it and go on. The finished board doesn't have it any more. Boardlift looks for writing that is on no finished board and on no other erased-notes page, ignores menus, selections and highlighter, and adds that moment as an extra page behind its board.

## 8. Finish

Pages that are completely contained in another page are set aside, and so are title cards and slides shown for less than six seconds. All of them stay under **Left out**. Titles come from text recognition: Windows' own, or Tesseract elsewhere. If the heading can't be read reliably, as with handwriting, the video's chapter name is used.

## Code map

What calls what is drawn in [Architecture](architecture.md).

| File | Job |
|---|---|
| `core/media.py` | ffmpeg and yt-dlp |
| `core/segment.py` | samples, presenter zones, cutting into views |
| `core/presenter.py` | segmentation network, fixed overlays |
| `core/views.py` | one clean picture per view, recovery of hidden text |
| `core/register.py` | matching, placing, hidden boxes |
| `core/compose.py` | painting a board from its views |
| `core/paper.py` | margins, pages, filling, trimming, "is text cut off?" |
| `core/erased.py` | erased notes |
| `core/ocr.py`, `core/pdf.py` | text recognition, PDF |
| `core/pipeline.py` | the order of all of this |
| `core/model.py`, `core/job.py`, `core/rgb.py` | projects and pages, progress and pausing, fast pixel helpers |
| `server/`, `web/` | local app: Starlette, plain JavaScript, no build step |
| `site/` | the website |

To work on the later stages without repeating the early ones, set `BOARDLIFT_KEEP=1`. The working files then stay in the project's `work` folder.
