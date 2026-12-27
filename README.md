<p align="center"><img src="docs/media/icon.png" width="92" alt=""></p>
<h1 align="center">Boardlift</h1>
<p align="center"><b>Turns a lecture video into a PDF of everything that was on the board.</b><br>Every slide once, the handwriting kept, the teacher gone.</p>
<p align="center">
<a href="https://github.com/MehulKumars/boardlift/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/MehulKumars/boardlift?label=download&color=ffd84d"></a>
<a href="https://github.com/MehulKumars/boardlift/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/MehulKumars/boardlift/actions/workflows/tests.yml/badge.svg"></a>
<a href="https://github.com/MehulKumars/boardlift/actions/workflows/website.yml"><img alt="Website" src="https://github.com/MehulKumars/boardlift/actions/workflows/website.yml/badge.svg"></a>
<a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-5b6475"></a>
</p>

<p align="center"><b><a href="https://mehulkumars.github.io/boardlift/">Open the website</a></b> · <a href="https://github.com/MehulKumars/boardlift/releases/latest">Windows app</a> · <a href="docs/how-it-works.md">How it works</a> · <a href="docs/architecture.md">Architecture</a></p>

[![Watch the 30-second film](docs/media/film.png)](docs/media/boardlift.mp4)

<p align="center"><a href="docs/media/boardlift.mp4">Watch the 30-second film</a></p>

Paste a YouTube link or drop a video file. Boardlift watches the whole lecture and gives you pages you can check, fix and export. It runs on your own PC. There is no account and no upload.

**[Try it in your browser](https://mehulkumars.github.io/boardlift/)**, on a computer or a phone, with nothing to install. The video stays on your device there too.

## What it does

- **Removes the teacher.** Text behind them is filled in from moments when they moved aside.
- **One page per board.** Zooming, scrolling and going back to an old slide all end up on the same page, in its final and sharpest state.
- **Keeps erased notes.** Worked examples that were wiped off become extra pages.
- **Says what it couldn't see.** Text that stays covered for the whole video is marked. Nothing is made up.
- **Makes a usable PDF.** Contents, bookmarks, searchable text, and a time on every page that opens that moment on YouTube.

![Left: the page Boardlift made. Right: the same moment in the video, with the teacher in front](docs/media/compare.png)

## Get it

**In the browser:** [mehulkumars.github.io/boardlift](https://mehulkumars.github.io/boardlift/) opens video files. The Windows app is faster, better for long lectures, and opens links too.

**Windows 10 and 11:** download `Boardlift-windows.zip` from the [latest release](https://github.com/MehulKumars/boardlift/releases/latest), unpack it and start `Boardlift.exe`. Windows may warn about an unknown publisher, because the program isn't signed: choose *More info*, then *Run anyway*.

**macOS, Linux, or with Python 3.11+:**

```
pip install git+https://github.com/MehulKumars/boardlift
boardlift
```

On macOS and Linux, install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) if you want searchable PDFs. The code is tested there automatically, but the app has mostly been used on Windows.

The first lecture with a presenter downloads a 176 MB model once.

### Website or app?

| | Website | App |
|---|---|---|
| Install | Nothing | Unpack and start |
| Works on | Computers, tablets and phones with a current browser | Windows, and macOS or Linux with Python |
| Video files | Yes | Yes |
| YouTube and other links | Passes them on to the app if it is running | Yes |
| Speed | Slower, above all when taking the teacher out | Fast, uses the graphics card |
| Very long lectures | On a computer. On a phone, 20 minutes at a time | Yes |
| Without internet | After the first visit | Yes, except for links and the first download of the presenter model |

![The website: a balloon lifts a blackboard over hills of torn paper, next to the field for the video](docs/media/site-home.webp)

| Working | On a phone |
|---|---|
| ![Pages appear on a sheet of paper while the website works](docs/media/site-working.webp) | <img src="docs/media/site-home-phone.webp" width="220" alt="The website on a phone"> |
| **Looking through the pages** | **Saving the PDF** |
| ![A finished page, with a note that something stayed covered](docs/media/site-review.webp) | ![Paper, pages on each sheet, and what to include](docs/media/site-save.webp) |

## Which videos work

| Video | Result |
|---|---|
| Slides or PDF on screen, teacher in front or in a webcam box | Very good. This is what it was made for |
| Digital whiteboard (OneNote, PDF apps, pen tablets) | Very good, zooming and scrolling included |
| Screen recording without a person | Very good, and faster: switch off *Remove the presenter* |
| Light writing on a dark digital board | Good. Dark pages use a lot of ink when printed |
| Low resolution (360p) | Works, but small text stays as blurred as in the video |
| Camera filming a real blackboard or a room | Not supported. The board has to fill the picture and stand still |
| Talking head, film, animation | Not useful, there is no board to find |
| Live streams | After they have ended |

Any site [yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) can be used as a link. Private, members-only and copy-protected videos can't.

## Limits you should know

- **What is never visible can't be recovered.** If the teacher sits in front of a word for the whole video, the page shows a gap and a note. You can type the missing words into the note.
- **Two slides that differ by only a few words** may be taken for one board. The later version wins, and the earlier one often shows up as an erased-notes page.
- **Handwriting is kept as a picture.** It isn't turned into text, so search finds printed words only, and handwritten pages are named after the video's chapter.
- **Slides shown for less than six seconds** are left out. You can put them back with one click.
- **Boardlift copies the board, mistakes included.** It doesn't check facts.

Please look through the pages marked *To check* before you rely on a PDF.

## How long it takes

Measured on a laptop (Ryzen 7 250, RTX 5050, SSD), *Balanced* setting:

| Lecture | Download | Processing | Pages |
|---|---|---|---|
| 7 h 46 min, 1080p, teacher in front | 4 min | 16 min | 100 boards and 64 erased notes |
| 6 h 20 min, 1080p, teacher in front, then in a webcam box | 4 min | 10 min | 83 boards and 20 erased notes |
| 2 min 20 s demo | – | 26 s | 4 boards and 1 erased note |

It also works without a graphics card, but then videos with a presenter take much longer: the demo needed 1 min 48 s on the processor alone. A long lecture needs about 4 GB of memory and 6 GB of free disk space while it is processed. *Go easy on this PC* runs everything at low priority, so a video call stays smooth, and *Pause* stops all work at once.

## Using it

1. Paste a link or choose a file. Pages land on the table while it works.
2. Look through them. **Compare** slides between the page and the video. Rename, crop, reorder by dragging, or leave pages out.
3. **Export PDF**: paper size, one to four pages per sheet, file size, what to include. The preview shows a sheet as it will be printed.

![A finished board in Boardlift, with the filmstrip of all pages below](docs/media/review.png)

| Start | Progress |
|---|---|
| ![Start page with a field for the link and the settings](docs/media/home.png) | ![Progress page with the steps and the first pages](docs/media/working.png) |
| **An erased note** | **Export** |
| ![A worked example that was wiped off later](docs/media/erased.png) | ![Export settings](docs/media/export.png) |

The app follows the light or dark setting of your system. The button at the top right switches it.

![The same page in the dark theme](docs/media/dark.png)

Keys: <kbd>←</kbd> <kbd>→</kbd> pages, <kbd>C</kbd> compare, <kbd>V</kbd> video, <kbd>Del</kbd> leave out, <kbd>Alt</kbd>+<kbd>←</kbd> <kbd>→</kbd> move a page.

There is a command line too:

```
boardlift lecture.mp4 -o notes.pdf
boardlift "https://youtu.be/..." --detail thorough --per-page 2
boardlift --help
```

In the Windows download, the command is `boardlift-cli.exe`. Lectures are stored in the `Boardlift` folder of your user account; set `BOARDLIFT_HOME` to use another place.

![The finished PDF](docs/media/pdf.png)

## Privacy and copyright

Videos are processed on your own device, on the website too. The app goes online only to fetch the video you asked for and the presenter model, and its local server answers to this PC alone. The website downloads its own parts and nothing else.

Lectures belong to the people who made them. Use the PDFs for your own study, don't share or sell them without permission, and follow the terms of the site you download from. Many teachers offer their slides themselves: ask first.

## How it is built

One Python pipeline does the work. The app runs it directly. The website runs the same code inside the browser, as WebAssembly.

```mermaid
flowchart LR
    V(["Lecture"]) --> A["Read the video"] --> B["Find the views"] --> C["Take the<br/>teacher out"] --> D["Match views of<br/>the same board"] --> E["Paint each board<br/>once"] --> F["Find erased<br/>notes"] --> P(["PDF"])
```

```mermaid
flowchart TB
    APP["Desktop app<br/>window + local server"] --> CORE["src/boardlift/core<br/>Python, OpenCV, NumPy"]
    SITE["Website<br/>two workers in the browser"] --> CORE
    SITE -. "YouTube links" .-> APP
    APP --- N["ffmpeg · yt-dlp · ONNX Runtime"]
    SITE --- W["Pyodide · WebCodecs · WebGPU"]
```

| Read this | To find out |
|---|---|
| [How it works](docs/how-it-works.md) | What each stage does to the video |
| [Architecture](docs/architecture.md) | What calls what, with diagrams, and where data is kept |
| [The website](site/README.md) | How to build and test it |
| [Contributing](CONTRIBUTING.md) | How to set up and what to check |
| [Third-party parts](THIRD_PARTY.md) | Whose work is in here, and the licences |

## For developers

```
git clone https://github.com/MehulKumars/boardlift && cd boardlift
python -m venv .venv && .venv/Scripts/activate      # source .venv/bin/activate on macOS and Linux
pip install -e .[dev]
pytest -m "not slow"                                # seconds
pytest                                              # draws a lecture and converts it, a few minutes
```

The lecture in the pictures is drawn by [`demo/make_demo.py`](demo/make_demo.py), so nobody's real lecture is in this repo. `tools/screenshots.py` takes the pictures of the app, and `tools/film` draws the film from it, music included.

MIT licence.
