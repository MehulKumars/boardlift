"""The part of the website that is Python: site/engine/bridge.py. It changes the core when it is imported, so it runs in a process of its own."""

import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / "site" / "engine"

CODE = """
import ctypes, struct, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
import bridge

got = []

def ask(op, args, data):
    # what JavaScript does: copy the plain memory, whatever order NumPy thinks the values are in
    got.append((op, ctypes.string_at(data.ctypes.data, data.nbytes)))
    return b"{}", np.zeros((320, 320), np.float32).tobytes()

def unpacked(op, args, data):
    head, body = ask(op, args, data)
    return head.decode(), body

bridge.ask = unpacked
picture = np.random.default_rng(1).random((320, 320, 3))
x = picture.transpose(2, 0, 1)[None].astype(np.float32)  # exactly how presenter.py prepares it
bridge.Net().run(None, {"x": x})
sent = np.frombuffer(got[0][1], np.float32).reshape(1, 3, 320, 320)
assert got[0][0] == "mask"
assert (sent == x).all(), "the presenter model gets a scrambled picture"
"""


def test_the_presenter_model_gets_the_picture_in_the_right_order():
    r = subprocess.run([sys.executable, "-c", CODE, str(ENGINE)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
