# The website

The same Boardlift, running inside a web browser. Nothing is uploaded: the video is opened where it is, and all the work happens on the visitor's device.

## How it fits together

| File | What it does |
|---|---|
| `index.html`, `app.css`, `app/` | The pages people see. Every problem has its own explanation in `app/words.js` |
| `engine/engine.js` | Runs `src/boardlift/core`, the same Python as in the app, with Pyodide |
| `engine/helper.js` | What Python can't do in a browser: decode video, find the presenter on the graphics card, read text |
| `sw.js` | Keeps the big parts so they download once, makes the site work offline, and allows shared memory |
| `build.py` | Puts everything into `dist/` |

[Architecture](../docs/architecture.md#the-website) has diagrams of all this.

The two workers in `engine/` talk through shared memory. The video is read a few seconds at a time, and pictures go to disk, so a long lecture doesn't fill the memory. When a tab is closed halfway, the finished steps are kept and the work carries on from there.

A website can't open YouTube videos. A pasted link is passed to the Windows app if it is running on the same computer (`/api/hello` in `server/app.py`).

## Build and try it

```
npm ci --prefix site
pip install onnx numpy
python site/build.py
python -m http.server -d site/dist
```

`tests/site.mjs` uses the site like a visitor. The *website* workflow runs it in Chromium, Firefox and WebKit, and publishes only if all three work:

```
bash scripts/lecture.sh lecture.webm   # needs ffmpeg and: pip install -e .[dev]
cd site && VIDEO=../lecture.webm node tests/site.mjs chromium
```
