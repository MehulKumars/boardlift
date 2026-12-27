# Architecture

Boardlift is one Python pipeline with two homes: a desktop app and a website. This page shows what the parts are, what calls what, and where data is kept. What each stage of the pipeline does to a video is described in [How Boardlift works](how-it-works.md).

- [The big picture](#the-big-picture)
- [Inside the core](#inside-the-core)
- [The desktop app](#the-desktop-app)
- [The website](#the-website)
- [From the website to the app](#from-the-website-to-the-app)
- [Where data is kept](#where-data-is-kept)
- [Security](#security)
- [Tests and releases](#tests-and-releases)

## The big picture

```mermaid
flowchart TB
    subgraph PC["Desktop app and command line"]
        UI["web/<br/>window or browser tab"] <--> SRV["server/<br/>Starlette, on this PC only"]
        CLI["cli.py"]
        N["ffmpeg · yt-dlp<br/>ONNX Runtime · Windows OCR or Tesseract"]
    end
    subgraph CORE["src/boardlift/core: the same Python in both"]
        P["pipeline.py<br/>video in, pages out"]
        E["pdf.py<br/>pages in, PDF out"]
    end
    subgraph WEB["Website, inside the visitor's browser"]
        APP["site/app/<br/>pages"] <--> ENG["engine.js + bridge.py<br/>Python as WebAssembly"]
        ENG <--> HLP["helper.js<br/>WebCodecs · WebGPU · Tesseract.js"]
    end
    SRV --> CORE
    CLI --> CORE
    CORE --> N
    ENG --> CORE
    APP -. "passes on a YouTube link" .-> SRV
```

The core knows nothing about either home. It reports progress through a `Job` object and reads video, finds people and reads text through a few functions. The app uses the native tools behind them. The website swaps those functions for browser ones and changes nothing else, so an improvement to the core reaches both.

| Folder | What is in it |
|---|---|
| `src/boardlift/core/` | The pipeline and the PDF writer |
| `src/boardlift/server/` | Local web server and the queue of lectures |
| `src/boardlift/web/` | The app's pages: plain JavaScript, no build step |
| `site/` | The website: pages, engine, build script, browser test |
| `tests/`, `demo/` | Tests, and the script that draws the lecture they use |
| `packaging/`, `tools/` | Windows build, screenshots, film |

## Inside the core

`pipeline.run()` calls the stages in order. Arrows show who hands what to whom.

```mermaid
flowchart TB
    V(["Video file<br/>or link"]) --> ME["media.py<br/>download, probe, decode"]
    ME -- "one frame every<br/>few seconds" --> SE["segment.py<br/>presenter zones, cuts"]
    SE -- "views" --> VI["views.py<br/>one clean picture per view"]
    PR["presenter.py<br/>U²-Net masks"] --> VI
    VI --> RE["register.py<br/>which views show<br/>the same board, and where"]
    RE -- "boards" --> CO["compose.py<br/>paint the board"]
    CO --> PA["paper.py<br/>margins, page breaks"]
    CO --> ER["erased.py<br/>wiped-off notes"]
    PA --> OC["ocr.py<br/>titles"]
    ER --> OC
    OC --> PG(["Pages"])
    PG --> PD["pdf.py"] --> F(["PDF"])
    PA -. "text still covered:<br/>look at the video again" .-> VI
```

Three small modules are used everywhere: `model.py` (projects, pages and options, saved as JSON), `job.py` (progress, pause, cancel, worker threads) and `rgb.py` (fast per-pixel helpers).

| Object | Made by | Means |
|---|---|---|
| `Video` | `media` | Path, size, length, chapters |
| `Samples` | `segment` | Small grey copies of all sampled frames, full frames on disk |
| `Layout` | `segment` | A stretch of the video in which the presenter sits in the same place |
| `Run` | `segment` | A view: a stretch in which the board stands still |
| `Board` | `register` | Views of one board, each with a scale and a position |
| `Page` | `pipeline` | What you see in the app: picture, title, times, notes |

## The desktop app

The server runs in the same process as the window. Lectures are worked on one at a time in a thread of their own, so the pages stay responsive.

```mermaid
sequenceDiagram
    actor You
    participant W as web/app.js
    participant S as server/app.py
    participant Q as server/queue.py
    participant C as core/pipeline.py
    W->>S: GET /api/events (stays open)
    You->>W: link or file, Make pages
    W->>S: POST /api/projects
    S->>Q: Runner.add(id)
    Q->>C: run(project, store, job)
    loop while it works
        C-->>Q: stage, progress, page
        Q-->>W: event
        W-->>You: bar moves, page appears
    end
    C-->>Q: done, or a UserError in plain words
    Q-->>W: status
    You->>W: rename, crop, reorder
    W->>S: PATCH /api/projects/{id}
    You->>W: Export PDF
    W->>S: POST /api/projects/{id}/export
    S-->>W: the PDF
```

Pause and cancel set a flag on the `Job`. The core looks at it between small pieces of work, through `job.tick()`.

## The website

GitHub Pages only hands out files. All the work happens on the visitor's device, in two workers next to the page.

```mermaid
flowchart TB
    subgraph PAGE["Page"]
        A["app.js<br/>screens"] --> R["run.js<br/>starts and stops the engine"]
        A --> ST["store.js"]
        A --> RV["review.js · save.js"]
        A --> WO["words.js<br/>every problem, explained"]
    end
    subgraph BRAIN["Worker 1: engine.js"]
        PY["Pyodide"] --> BR["bridge.py"] --> CORE["boardlift.core"]
        BR --> NW["near.wasm<br/>fast matching"]
    end
    subgraph HANDS["Worker 2: helper.js"]
        MB["Mediabunny + WebCodecs<br/>decode video"]
        OR["ONNX Runtime Web<br/>find the presenter"]
        TE["Tesseract.js<br/>read text"]
    end
    SW["sw.js<br/>offline, cached parts,<br/>headers for shared memory"]
    R -- "job" --> PY
    BR -- "progress, pages" --> R
    BR <-- "question / answer" --> HANDS
    CORE --> PK["pack.js<br/>files on disk"]
    SW -.- PAGE
```

### Why two workers

Python code expects `read a frame` to return a frame. In a browser, decoding only works asynchronously. So Python asks a question and its whole worker sleeps, while the other worker does the job and wakes it up.

```mermaid
sequenceDiagram
    participant P as core (Python)
    participant B as bridge.py
    participant E as engine.js
    participant H as helper.js
    P->>B: next frame, please
    B->>E: ask("next", …)
    E->>H: message
    Note over E: sleeps in Atomics.wait
    H->>H: decode, scale, convert
    H-->>E: answer in shared memory, Atomics.notify
    E-->>B: bytes
    B-->>P: NumPy array
```

| Question | Answered with |
|---|---|
| `probe`, `open`, `next`, `close`, `still`, `greys` | Frames of the video, in the size Python needs |
| `model`, `mask` | Outline of the presenter, on the graphics card if there is one |
| `text` | Words and where they are |
| `gate` | Nothing. It only comes back late while the lecture is paused |

Shared memory needs two headers that GitHub Pages can't send. `sw.js` adds them, which takes effect after one quick reload on the first visit. If the page isn't reloaded, Chrome and Edge can pause Python by themselves (stack switching), and the same questions go through ordinary messages.

### What happens to a lecture

```mermaid
stateDiagram-v2
    state "Home" as H
    state "Ready: length, options, time needed" as R
    state "Working" as W
    state "Problem, in plain words" as T
    state "Look through the pages" as L
    state "Save the PDF" as S
    [*] --> H
    H --> R: video chosen, or an unfinished one again
    R --> W: start
    R --> T: can't be read
    W --> L: finished
    W --> T: something went wrong
    W --> H: tab closed, finished stages are kept
    T --> R: try again, with the suggested change
    L --> S
    S --> L
    L --> H: kept on this device
```

### Keeping long lectures small

- The video is never loaded as a whole. A few seconds are read at a time from where it lies on the disk.
- `pack.js` gives Python a file system in the browser's private storage. Frames and clean views live there and not in memory.
- Memory holds a small grey copy of each sample, and compressed pictures for matching.
- Phones and computers with little memory get smaller pictures and fewer frames per view. The site also suggests doing 20 minutes at a time on a phone.

A lecture of three and a half hours peaked at 2.3 GB in a test on a computer, with the presenter left in.

## From the website to the app

A website can't open YouTube videos, but the app can. If the app is running on the same computer, the site hands the link over.

```mermaid
sequenceDiagram
    actor You
    participant S as Website
    participant A as App, 127.0.0.1:47123
    You->>S: paste a link
    S->>A: GET /api/hello
    alt the app is running
        A-->>S: app and version, nothing else
        You->>S: Send it to the app
        S->>A: opens a tab with ?link=…
        A-->>You: link is filled in
        You->>A: Make pages
    else no answer
        S-->>You: how to get the app, or choose a file instead
    end
```

The app needs version 1.2 or newer. It always tries port 47123 first, so the site knows where to look.

## Where data is kept

| | App | Website |
|---|---|---|
| Finished lectures | `Boardlift` folder of the user account, one folder each | IndexedDB, in this browser |
| While it works | `work/` in that folder, deleted at the end | Private storage (OPFS), kept until the lecture is done so it can carry on |
| Settings | With the lecture | `localStorage` |
| Models and engine | Downloaded once: 176 MB | Downloaded once: an 8-bit version of the model, 44 MB, and the engine |

Nothing is sent anywhere. There is no server of ours, no account and no statistics.

## Security

- The app listens on `127.0.0.1` and refuses requests with another host name, and changes that come from another origin. That stops other websites from reaching it through the browser.
- The website may read `/api/hello` and nothing else. A link that comes in is only filled in; a person has to start it.
- The website loads nothing from other servers. Its content security policy allows its own files and the local app.
- The presenter model is checked by SHA-256 before use.

## Tests and releases

```mermaid
flowchart TB
    PR["Pull request"] --> T["tests.yml<br/>Windows, Linux, macOS"]
    PR --> WB["website.yml<br/>build the site"] --> TR["use it in Chromium,<br/>Firefox and WebKit"]
    TR -- "on main" --> PUB["publish to<br/>GitHub Pages"] --> LV["use the real site<br/>once more"]
    TAG["Tag v*"] --> RL["release.yml<br/>build and try the<br/>Windows app"] --> REL["GitHub release"]
```

`tests.yml` also draws a lecture with [`demo/make_demo.py`](../demo/make_demo.py) and converts it with the presenter model. The website's test adds a video, waits for the pages, compares, saves a PDF and checks that broken files are explained.
