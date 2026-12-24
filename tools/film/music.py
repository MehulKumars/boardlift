"""The film's sound: python tools/film/music.py out/   (needs ffmpeg, npm, pip install scipy pedalboard soundfile)

An original piece, 96 beats a minute, 12 bars in D major, so every cut of the film falls on a beat. The piano is the
Salamander Grand by Alexander Holm (CC BY 3.0); everything else is made here. Writes mix.wav and music-only.wav.
"""

import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from pedalboard import Compressor, HighpassFilter, HighShelfFilter, LowpassFilter, LowShelfFilter, Pedalboard, Reverb
from scipy.signal import butter, sosfilt

SR = 48000
EVENTS = dict(wipe=(5, 5.8), mark=(8.2, 8.62), mark2=(26.7, 27.1), clicks=(12.53, 22.81, 23.75), pages=(14.4, 15.03, 15.65, 16.28, 16.9), drags=((18.15, 18.95),), fan=(24.42, 24.5, 24.62))  # the same moments as in film.js
BEAT = 60 / 96
BAR = 4 * BEAT
N = int(30.0 * SR)
rng = np.random.default_rng(7)
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
OUT.mkdir(parents=True, exist_ok=True)
P = Path(tempfile.gettempdir()) / "boardlift-piano"
if not P.exists():
    P.mkdir()
    subprocess.run(["npm", "pack", "--silent", "@audio-samples/piano-mp3-velocity6@1.0.5"], cwd=P, check=True)
    with tarfile.open(next(P.glob("*.tgz"))) as tar:
        tar.extractall(P, filter="data")
P = P / "package" / "audio"
names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def midi(n):
    p = n[:-1]
    return names.index(p) + 12 * (int(n[-1]) + 1)


S = {}
for f in P.glob("*.mp3"):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)
    e = np.abs(a).max(1)
    i = int(np.argmax(e > e.max() * 0.04))
    S[midi(f.stem[:-2])] = a[max(0, i - 60) :]


def mix(buf, x, t, g=1.0):
    i = int(round(t * SR))
    if i < 0:
        x = x[-i:]
        i = 0
    n = min(len(x), len(buf) - i)
    if n > 0:
        buf[i : i + n] += x[:n] * g


def env(n, a, r):
    e = np.ones(n)
    A = max(1, int(a * SR))
    R = min(n, max(1, int(r * SR)))
    e[:A] = np.linspace(0, 1, A) ** 0.7
    e[-R:] *= np.cos(np.linspace(0, np.pi / 2, R)) ** 2
    return e


def lp(x, f, o=2):
    return sosfilt(butter(o, f, "low", fs=SR, output="sos"), x, axis=0)


def hp(x, f, o=2):
    return sosfilt(butter(o, f, "high", fs=SR, output="sos"), x, axis=0)


def bp(x, a, b, o=2):
    return sosfilt(butter(o, [a, b], "band", fs=SR, output="sos"), x, axis=0)


def pan(m, p):
    a = (p + 1) * np.pi / 4
    return np.stack([m * np.cos(a), m * np.sin(a)], 1) * 1.2


def piano(n, dur, vel=0.6, soft=2600):
    m = midi(n) if isinstance(n, str) else n
    k = min(S, key=lambda q: abs(q - m))
    r = 2 ** ((m - k) / 12)
    src = S[k]
    L = int(min(dur + 1.2, len(src) / SR / r - 0.01) * SR)
    pos = np.arange(L) * r
    i = pos.astype(int)
    f = (pos - i)[:, None]
    y = src[i] * (1 - f) + src[i + 1] * f
    return lp(y, soft * 1.9 + vel * 5000, 1) * env(L, 0.002, 1.1)[:, None] * vel


def mallet(n, vel=0.5, p=0.0, dec=0.55):  # soft wooden bar: fundamental, the 4th partial and a short knock
    f = 440 * 2 ** ((midi(n) - 69) / 12)
    L = int(1.6 * SR)
    t = np.arange(L) / SR
    y = (
        np.sin(2 * np.pi * f * t) * np.exp(-t / dec)
        + 0.12 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t / 0.22)
        + 0.30 * min(1, (520 / f) ** 1.3) * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t / 0.13)
        + 0.08 * np.sin(2 * np.pi * f * 9.6 * t) * np.exp(-t / 0.03)
    )
    k = lp(rng.standard_normal(L), 1800) * np.exp(-t / 0.006) * 0.5
    return pan((y + k) * env(L, 0.0015, 0.3) * vel, p)


def pad(ns, dur, vel=0.1, cut=1100, a=0.7, r=1.2):
    L = int((dur + r) * SR)
    t = np.arange(L) / SR
    out = np.zeros((L, 2))
    for j, n in enumerate(ns):
        f = 440 * 2 ** ((midi(n) - 69) / 12)
        for d, p in ((-0.06, -0.7), (0.05, 0.7), (0.0, 0.0)):
            ph = 2 * np.pi * f * 2 ** (d / 12) * t + rng.uniform(0, 6.28) + 0.25 * np.sin(2 * np.pi * 0.23 * t + j)
            y = sum(np.sin(h * ph) / h**1.7 for h in range(1, 9))
            out += pan(y, p) * 0.33
    return lp(out, cut) * env(L, a, r)[:, None] * vel


def bass(n, dur, vel=0.4):
    f = 440 * 2 ** ((midi(n) - 69) / 12)
    L = int((dur + 0.15) * SR)
    t = np.arange(L) / SR
    y = np.sin(2 * np.pi * f * t) + 0.28 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.5) + 0.1 * np.sin(6 * np.pi * f * t) * np.exp(-t / 0.2)
    return pan(y * env(L, 0.008, 0.14) * np.exp(-t / 2.2) * vel, 0)


def kick(vel=0.6):
    L = int(0.38 * SR)
    t = np.arange(L) / SR
    ph = 2 * np.pi * (47 * t + (95 / 28) * (1 - np.exp(-t * 28)))
    return pan(np.sin(ph) * np.exp(-t / 0.105) * env(L, 0.001, 0.08) * vel, 0)


def shake(vel=0.05, p=0.3, d=0.035):
    L = int(0.16 * SR)
    t = np.arange(L) / SR
    e = np.minimum(t / 0.008, 1) * np.exp(-t / d)
    return pan(bp(rng.standard_normal(L), 5200, 11000) * e * vel, p)


def rim(vel=0.1, p=-0.2):
    L = int(0.2 * SR)
    t = np.arange(L) / SR
    return pan((np.sin(2 * np.pi * 820 * t) * np.exp(-t / 0.018) + 0.6 * bp(rng.standard_normal(L), 1200, 4200) * np.exp(-t / 0.022)) * vel, p)


keys, mal, pads, low, drm, fx = [np.zeros((N + SR * 4, 2)) for _ in range(6)]
B = lambda bar, beat=0.0: (bar - 1) * BAR + beat * BEAT
hum = lambda: rng.normal(0, 0.004)
# --- bars 1-2: a lecture that goes on. Few notes, a clock.
for b, ns in ((1, ["B2", "F#3", "A3", "D4"]), (2, ["G2", "D3", "B3", "F#4"])):
    mix(pads, pad(ns[:3], BAR * (1 if b == 1 else 0.72), 0.075, 700, 0.5, 0.35), B(b))
    mix(keys, piano(ns[0], 2, 0.42, 1500), B(b))
for t, n, v in ((0, "D5", 0.34), (0.75, "C#5", 0.27), (1.5, "A4", 0.3), (2.5, "F#4", 0.25), (4, "B4", 0.32), (4.75, "A4", 0.26), (5.5, "F#4", 0.3)):
    mix(keys, piano(n, 1.8, v, 2000), t * BEAT + hum())
for i in range(13):
    mix(drm, rim(0.028 if i % 2 else 0.04, -0.35 if i % 2 else 0.35), i * BEAT / 2 + 0)  # tick tock, then nothing on the last beat
# --- bar 3: the wipe lands, everything opens
prog = {
    3: ["D2", "A2", "F#3", "A3", "E4"],
    4: ["B1", "F#2", "D3", "A3", "C#4"],
    5: ["G2", "D3", "B3", "D4", "F#4"],
    6: ["A2", "E3", "B3", "D4", "E4"],
    7: ["D2", "A2", "F#3", "C#4", "E4"],
    8: ["B1", "F#2", "D3", "A3", "D4"],
    9: ["G2", "D3", "B3", "F#4", "A4"],
    10: ["A2", "E3", "A3", "C#4", "E4"],
}
for b, ns in prog.items():
    mix(pads, pad(ns[2:], BAR, 0.062, 1500 if b > 3 else 1300, 0.12 if b == 3 else 0.4, 0.7), B(b))
    for q, n in enumerate(ns[1:]):
        mix(keys, piano(n, 2.2, (0.5 if b == 3 else 0.36) - 0.03 * q, 2600), B(b) + q * 0.012)
    r = ns[0]
    oct_ = lambda n: n
    for bt, du, v in ((0, 1.4, 0.30), (1.5, 0.45, 0.19), (2.5, 1.2, 0.25)):
        mix(low, bass(r, du * BEAT, v), B(b, bt))
arp = {3: ["A4", "D5", "E5", "F#5", "A5", "F#5", "E5", "D5"], 4: ["F#4", "A4", "C#5", "D5", "F#5", "D5", "C#5", "A4"], 5: ["G4", "B4", "D5", "F#5", "A5", "F#5", "D5", "B4"], 6: ["A4", "B4", "D5", "E5", "A5", "E5", "D5", "B4"]}
for b in range(3, 11):
    a = arp[3 + (b - 3) % 4]
    for i, n in enumerate(a):
        if b == 3 and i < 2:
            continue
        if b >= 8 and i in (3, 6):
            continue  # leave room, this is under the main shot
        v = (0.20 if i % 4 == 0 else 0.135) * (1 if b not in (8, 9) else 0.85)
        mix(mal, mallet(n, v, -0.45 if i % 2 else 0.45), B(b, i / 2) + hum())
    if b >= 4:
        for bt in (0, 2, 2.75) if b % 2 else (0, 2):
            mix(drm, kick(0.42 if bt != 2.75 else 0.22), B(b, bt))
        for i in range(8):
            mix(drm, shake(0.075 if i % 2 else 0.042, 0.35 if i % 2 else -0.25, 0.03), B(b, i / 2) + hum())
        if b >= 5:
            for bt in (1, 3):
                mix(drm, rim(0.052, -0.15), B(b, bt))
mix(drm, kick(0.5), B(3))
mel = [
    (5, 0, "F#5", 0.36),
    (5, 1.5, "E5", 0.3),
    (5, 2.5, "D5", 0.32),
    (6, 0, "E5", 0.34),
    (6, 2, "B4", 0.3),
    (7, 0, "A5", 0.38),
    (7, 1.5, "F#5", 0.3),
    (7, 3, "E5", 0.3),
    (8, 0, "D5", 0.36),
    (8, 2.5, "F#5", 0.3),
    (9, 0, "B5", 0.38),
    (9, 1.5, "A5", 0.32),
    (9, 3, "F#5", 0.3),
    (10, 0, "E5", 0.36),
    (10, 1.5, "C#5", 0.3),
    (10, 2.5, "A4", 0.3),
]
for b, bt, n, v in mel:
    mix(keys, piano(n, 2, v * 1.15, 3400), B(b, bt) + hum())
# --- bars 11-12: the answer
for t, ns, v in ((B(11, -1), ["G2", "D3", "B3", "D4", "A4"], 0.42), (B(11, 2), ["D2", "A2", "D3", "F#3", "A3", "E4"], 0.52)):
    for q, n in enumerate(ns):
        mix(keys, piano(n, 4.5, v - 0.02 * q, 2800), t + q * 0.02)
mix(pads, pad(["B3", "D4", "A4"], 3 * BEAT, 0.055, 1500, 0.3, 0.6), B(11, -1))
mix(pads, pad(["F#3", "A3", "E4"], 3.0, 0.06, 1300, 0.3, 1.8), B(11, 2))
mix(low, bass("G2", 2.8 * BEAT, 0.26), B(11, -1))
mix(low, bass("D2", 3.0, 0.34), B(11, 2))
mix(drm, kick(0.42), B(11, -1))
mix(drm, kick(0.46), B(11, 2))
for i, n in enumerate(["D5", "F#5", "A5", "D6"]):
    mix(mal, mallet(n, 0.15 - 0.015 * i, -0.4 + 0.27 * i, 0.8), B(11, 2) + i * BEAT / 2)
mix(keys, piano("A5", 3, 0.3, 3400), B(12, 1))
mix(keys, piano("F#5", 3, 0.26, 3000), B(12, 2))


# --- the few sounds that belong to the picture
def swipe(d=0.8, vel=0.16):  # a felt marker drawn across paper, left to right
    L = int(d * SR)
    t = np.arange(L) / L
    x = rng.standard_normal(L)
    y = bp(x, 1500, 5200) * 0.8 + bp(x, 350, 1100) * 0.7
    e = np.sin(np.pi * np.clip(t, 0, 1) ** 0.75) ** 1.2 * (1 + 0.25 * np.sin(2 * np.pi * 31 * t * d))
    a = (t * 1.5 - 0.75 + 1) * np.pi / 4
    return np.stack([y * e * np.cos(a), y * e * np.sin(a)], 1) * vel


def click(vel=0.2):
    L = int(0.09 * SR)
    t = np.arange(L) / SR
    y = np.sin(2 * np.pi * (260 * t)) * np.exp(-t / 0.012) + 0.35 * bp(rng.standard_normal(L), 1800, 5000) * np.exp(-t / 0.004)
    return pan(y * vel, 0)


def paper(vel=0.09, p=0.0):  # one sheet put down
    L = int(0.22 * SR)
    t = np.arange(L) / SR
    y = bp(rng.standard_normal(L), 500, 3200) * np.minimum(t / 0.02, 1) * np.exp(-t / 0.035) + 0.8 * np.sin(2 * np.pi * 130 * t) * np.exp(-t / 0.03)
    return pan(y * vel, p)


ev = EVENTS
mix(fx, swipe(ev["wipe"][1] - ev["wipe"][0] + 0.15, 0.15), ev["wipe"][0] - 0.04)
for t in ev["clicks"]:
    mix(fx, click(0.17), t)
for i, t in enumerate(ev["pages"]):
    mix(fx, paper(0.075, -0.3 + 0.15 * i), t)
for t in ev["drags"]:
    mix(fx, swipe(t[1] - t[0], 0.045), t[0])
mix(fx, swipe(ev["mark"][1] - ev["mark"][0] + 0.1, 0.075), ev["mark"][0])
mix(fx, swipe(ev["mark2"][1] - ev["mark2"][0] + 0.1, 0.05), ev["mark2"][0])
for t in ev.get("fan", []):
    mix(fx, paper(0.05, rng.uniform(-0.4, 0.4)), t)


def run(x, *b):
    return Pedalboard(list(b))(x.T.astype(np.float32), SR).T.astype(np.float64)


room = lambda w, s=0.62: Reverb(room_size=s, damping=0.55, wet_level=w, dry_level=1 - w * 0.35, width=1)
keys = run(keys, HighpassFilter(95), LowShelfFilter(260, -3), HighShelfFilter(1700, 4.5), room(0.24, 0.7))
mal = run(mal, HighpassFilter(180), room(0.26))
pads = run(pads, HighpassFilter(240), HighShelfFilter(900, 4), room(0.2, 0.8))
low = run(low, LowpassFilter(700))
drm = run(drm, HighpassFilter(38), room(0.06, 0.3))
fx = run(fx, HighpassFilter(110), room(0.12, 0.35))
music = keys * 2.0 + mal * 0.5 + pads * 1.05 + low * 0.42 + drm * 0.95
# the music breathes out for one beat before the wipe
g = np.ones(len(music))
a, b = int((B(3) - BEAT * 0.95) * SR), int(B(3) * SR)
g[a:b] = np.linspace(1, 0.0, b - a) ** 1.6
g[:b] *= 0.72
music *= g[:, None]  # quiet until the picture opens


def master(x):
    x = x[:N]
    f = int(0.9 * SR)
    x = x.copy()
    x[-f:] *= np.cos(np.linspace(0, np.pi / 2, f))[:, None] ** 1.5
    x = run(x, HighpassFilter(34), LowShelfFilter(130, -2), HighShelfFilter(2200, 3), Compressor(threshold_db=-20, ratio=1.8, attack_ms=25, release_ms=180))
    return x


TMP = Path(tempfile.mkdtemp())


def lufs(x):
    sf.write(str(TMP / "l.wav"), x, SR)
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(TMP / "l.wav"), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr.split("Summary")[-1]
    return float(r.split("I:")[1].split("LUFS")[0]), float(r.split("Peak:")[1].split("dBFS")[0])


def limit(x):
    sf.write(str(TMP / "a.wav"), x, SR, subtype="FLOAT")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(TMP / "a.wav"), "-af", "aresample=192000,alimiter=limit=0.80:attack=4:release=90:level=false,aresample=48000", "-c:a", "pcm_f32le", str(TMP / "b.wav")], check=True)
    return sf.read(str(TMP / "b.wav"))[0][:N]


def level(x, target):
    g = 1.0
    for _ in range(5):
        y = limit(x * g)
        I, _p = lufs(y)
        g *= 10 ** ((target - I) / 20)
    return limit(x * g)


full = level(master(music + fx), -14.5)
sf.write(OUT / "mix.wav", full, SR, subtype="PCM_24")
print("mix", lufs(full))
only = level(master(music), -14.5)
sf.write(OUT / "music-only.wav", only, SR, subtype="PCM_24")
print("music", lufs(only))
