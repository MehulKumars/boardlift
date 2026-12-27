# Third-party parts

Boardlift's own code is MIT licensed. It uses these parts, which keep their own licences.

| Part | Used for | Licence |
|---|---|---|
| [FFmpeg](https://ffmpeg.org), through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Reading video | GPL v3 for the bundled program, BSD-2 for the wrapper |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Downloading from a link | Unlicense |
| [Deno](https://deno.com), [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | Run by yt-dlp for YouTube links | MIT; Unlicense, with MIT and ISC parts |
| [U²-Net human segmentation](https://github.com/xuebinqin/U-2-Net), ONNX file from [rembg](https://github.com/danielgatis/rembg) | Finding the presenter. Downloaded on first use, checked by SHA-256 | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Running that model on GPU or CPU | MIT |
| [OpenCV](https://opencv.org) | Image processing | Apache-2.0 |
| [NumPy](https://numpy.org) | Arrays | BSD-3 |
| [ReportLab](https://www.reportlab.com/opensource/) | Writing the PDF | BSD |
| [Starlette](https://www.starlette.io), [Uvicorn](https://www.uvicorn.org) | The local server | BSD-3 |
| [pywebview](https://pywebview.flowrl.com) | The app window | BSD-3 |
| Windows.Media.Ocr through [PyWinRT](https://github.com/pywinrt/pywinrt) | Reading text | Part of Windows; MIT for the bindings |
| Schibsted Grotesk, Figtree, Noto Sans Devanagari, Kalam | Interface, PDF and demo lettering | SIL Open Font License 1.1 |
| [Salamander Grand Piano](https://archive.org/details/SalamanderGrandPianoV3) by Alexander Holm | The piano in the film's music. Not part of the app | CC BY 3.0 |

The website runs the same code in the browser, with these parts besides:

| Part | Used for | Licence |
|---|---|---|
| [Pyodide](https://pyodide.org) | Python in the browser | MPL-2.0 |
| [Mediabunny](https://mediabunny.dev) | Reading video files | MPL-2.0 |
| [ONNX Runtime Web](https://github.com/microsoft/onnxruntime) | Finding the presenter | MIT |
| [Tesseract.js](https://github.com/naptha/tesseract.js) | Reading text | Apache-2.0 |
| Libre Caslon | Headings | SIL Open Font License 1.1 |

FFmpeg runs as a separate program. Its source code is at https://ffmpeg.org/download.html.
