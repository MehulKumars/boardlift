#!/usr/bin/env bash
# Draws the short lecture the website is tried with. Needs ffmpeg and: pip install -e .[dev]
#   bash scripts/lecture.sh lecture.webm
set -euo pipefail
cd "$(dirname "$0")/.."
# On Windows, python3 can be an advert for the Microsoft Store instead of Python.
python=${PYTHON:-$(python3 -c "print('python3')" 2>/dev/null || echo python)}
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
"$python" demo/make_demo.py "$temp/lecture.mp4" --fps 8 --scale 0.5 --length 100
# As VP9, because the test browsers come without H.264.
ffmpeg -v error -y -i "$temp/lecture.mp4" -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -b:v 1500k -g 24 -an "$1"
