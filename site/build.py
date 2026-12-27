"""Puts the website together in site/dist: this folder, the Python engine, and the libraries it needs.

    pip install onnx numpy
    npm ci --prefix site
    python site/build.py

Everything is served from the site itself. Nothing is loaded from another server while someone uses it.
Set BOARDLIFT_VENDOR to a folder with Pyodide's packages or the model to work without downloading them.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, OUT, MODS = HERE.parent, HERE / "dist", HERE / "node_modules"
CACHE = Path(os.environ.get("BOARDLIFT_VENDOR") or HERE / ".cache")
MODEL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
MODEL_SHA = "01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"
WHEELS = ["numpy", "opencv-python", "pillow", "charset-normalizer"]
REPORTLAB = ("reportlab", "5.2.0")


def fetch(url: str, name: str, sha: str) -> bytes:
    f = CACHE / name
    if not f.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            f.write_bytes(r.read())
    b = f.read_bytes()
    if hashlib.sha256(b).hexdigest() != sha:
        f.unlink()
        raise SystemExit(f"{name} isn't the file it should be. Run this again.")
    return b


def small_model(src: bytes, to: Path) -> None:
    """Stores the weights in 8 bits. A quarter of the size, and outlines overlap by 99.9 % with the original's."""
    import numpy as np
    import onnx
    from onnx import helper, numpy_helper, version_converter

    g = version_converter.convert_version(onnx.load_from_string(src), 13)
    conv = {n.input[1] for n in g.graph.node if n.op_type == "Conv"}
    keep, nodes = [], []
    for t in g.graph.initializer:
        a = numpy_helper.to_array(t)
        if t.name not in conv or a.size < 2000:
            keep.append(t)
            continue
        s = np.maximum(np.abs(a).reshape(len(a), -1).max(1) / 127, 1e-9).astype(np.float32)
        q = np.clip(np.rint(a / s.reshape(-1, 1, 1, 1)), -127, 127).astype(np.int8)
        keep += [numpy_helper.from_array(q, t.name + "_q"), numpy_helper.from_array(s, t.name + "_s"), numpy_helper.from_array(np.zeros(len(a), np.int8), t.name + "_z")]
        nodes.append(helper.make_node("DequantizeLinear", [t.name + "_q", t.name + "_s", t.name + "_z"], [t.name], axis=0))
    names = {t.name for t in g.graph.initializer}
    nodes += g.graph.node
    first = g.graph.output[0]
    inputs = [i for i in g.graph.input if i.name not in names]
    for field, new in (("initializer", keep), ("node", nodes), ("output", [first]), ("input", inputs)):
        new = [type(x).FromString(x.SerializeToString()) for x in new]
        g.graph.ClearField(field)
        getattr(g.graph, field).extend(new)
    onnx.save(g, str(to))


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(HERE, OUT, ignore=lambda d, names: [n for n in names if (Path(d) == HERE and n in {"node_modules", "dist", ".cache", "build.py", "package.json", "package-lock.json", "tests", "tools", "README.md"}) or n.endswith(".ts")])
    v = OUT / "vendor"
    py = v / "pyodide"
    py.mkdir(parents=True)

    # Python itself, and the packages it needs
    src = MODS / "pyodide"
    for n in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"):
        shutil.copy(src / n, py / n)
    lock = json.loads((src / "pyodide-lock.json").read_text())
    version = json.loads((src / "package.json").read_text())["version"]
    files = {}
    for n in WHEELS:
        p = lock["packages"][n]
        (py / p["file_name"]).write_bytes(fetch(f"https://cdn.jsdelivr.net/pyodide/v{version}/full/{p['file_name']}", p["file_name"], p["sha256"]))
        files[n.split("-")[0]] = p["file_name"]
    name, ver = REPORTLAB
    wheel = f"{name}-{ver}-py3-none-any.whl"
    if not (CACHE / wheel).is_file():
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{ver}/json", timeout=60) as r:
            hit = next(x for x in json.load(r)["urls"] if x["filename"] == wheel)
        fetch(hit["url"], wheel, hit["digests"]["sha256"])
    shutil.copy(CACHE / wheel, py / wheel)
    files[name] = wheel

    # the same Python as in the desktop app
    with zipfile.ZipFile(v / "boardlift.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((ROOT / "src/boardlift/core").glob("*.py")):
            z.write(f, f"boardlift/core/{f.name}")
        z.write(ROOT / "src/boardlift/__init__.py", "boardlift/__init__.py")
        for f in ("Figtree-Regular.ttf", "Figtree-Bold.ttf", "NotoSansDevanagari-Regular.ttf"):
            z.write(ROOT / "src/boardlift/web/fonts" / f, f"boardlift/web/fonts/{f}")
        z.write(HERE / "engine/bridge.py", "bridge.py")

    shutil.copy(MODS / "mediabunny/dist/bundles/mediabunny.min.mjs", v / "mediabunny.mjs")
    ort = v / "ort"
    ort.mkdir()
    for n in ("ort.webgpu.min.mjs", "ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.asyncify.mjs", "ort-wasm-simd-threaded.asyncify.wasm"):
        shutil.copy(MODS / "onnxruntime-web/dist" / n, ort / n)
    t = v / "tesseract"
    (t / "core").mkdir(parents=True)
    (t / "lang").mkdir()
    for n in ("tesseract.esm.min.js", "worker.min.js"):
        shutil.copy(MODS / "tesseract.js/dist" / n, t / n)
    for f in (MODS / "tesseract.js-core").glob("*lstm.wasm.js"):
        shutil.copy(f, t / "core" / f.name)
    shutil.copy(MODS / "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz", t / "lang/eng.traineddata.gz")

    ready = CACHE / f"people-{MODEL_SHA[:8]}.onnx"
    if not ready.is_file():
        small_model(fetch(MODEL, "u2net_human_seg.onnx", MODEL_SHA), ready)
    shutil.copy(ready, v / "people.onnx")

    # what the page has to know: sizes for the progress bar, and one name for this version of everything
    size = {str(f.relative_to(OUT)): f.stat().st_size for f in sorted(v.rglob("*")) if f.is_file()}
    h = hashlib.sha256()
    for f in sorted(OUT.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(OUT).as_posix().encode() + hashlib.sha256(f.read_bytes()).digest())
    big = hashlib.sha256(json.dumps({k: hashlib.sha256((OUT / k).read_bytes()).hexdigest() for k in size if k != "vendor/boardlift.zip"}).encode()).hexdigest()[:10]
    app = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/boardlift/__init__.py").read_text())[1]
    (OUT / "app/version.js").write_text(f"// written by build.py\nexport default {json.dumps({'app': app, 'build': h.hexdigest()[:10], 'files': files, 'size': size})};\n")
    sw = OUT / "sw.js"
    sw.write_text(sw.read_text().replace("__BUILD__", h.hexdigest()[:10]).replace("__BIG__", big))
    total = sum(len(gzip.compress(f.read_bytes(), 6)) if f.suffix in (".wasm", ".js", ".mjs") else f.stat().st_size for f in v.rglob("*") if f.is_file())
    print(f"site/dist is ready: {sum(size.values()) / 1e6:.0f} MB of libraries, {total / 1e6:.0f} MB packed")


if __name__ == "__main__":
    main()
