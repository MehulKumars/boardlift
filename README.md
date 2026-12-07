<p align="center"><img src="docs/media/icon.png" width="92" alt=""></p>
<h1 align="center">Boardlift</h1>
<p align="center"><b>Turns a lecture video into a PDF of everything that was on the board.</b><br>Every slide once, the handwriting kept, the teacher gone.</p>
<p align="center">
<a href="https://github.com/MehulKumars/boardlift/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/MehulKumars/boardlift?label=download&color=ffd84d"></a>
<a href="https://github.com/MehulKumars/boardlift/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/MehulKumars/boardlift/actions/workflows/tests.yml/badge.svg"></a>
<a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-5b6475"></a>
</p>

![A finished board in Boardlift, with the filmstrip of all pages below](docs/media/review.png)

Paste a YouTube link or drop a video file. Boardlift watches the whole lecture and gives you pages you can check, fix and export. It runs on your own PC. There is no account and no upload.

## What it does

- **Removes the teacher.** Text behind them is filled in from moments when they moved aside.
- **One page per board.** Zooming, scrolling and going back to an old slide all end up on the same page, in its final and sharpest state.
- **Keeps erased notes.** Worked examples that were wiped off become extra pages.
- **Says what it couldn't see.** Text that stays covered for the whole video is marked. Nothing is made up.
- **Makes a usable PDF.** Contents, bookmarks, searchable text, and a time on every page that opens that moment on YouTube.

![Left: the page Boardlift made. Right: the same moment in the video, with the teacher in front](docs/media/compare.png)

## Get it

**Windows 10 and 11:** download `Boardlift-windows.zip` from the [latest release](https://github.com/MehulKumars/boardlift/releases/latest), unpack it and start `Boardlift.exe`. Windows may warn about an unknown publisher, because the program isn't signed: choose *More info*, then *Run anyway*.

**macOS, Linux, or with Python 3.11+:**

```
pip install git+https://github.com/MehulKumars/boardlift
boardlift
```

On macOS and Linux, install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) if you want searchable PDFs. The code is tested there automatically, but the app has mostly been used on Windows.

The first lecture with a presenter downloads a 176 MB model once.

