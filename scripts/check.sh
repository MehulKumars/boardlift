#!/usr/bin/env bash
# The one check: lint and the quick tests. GitHub and the push guard run exactly this.
#   bash scripts/check.sh          does nothing when only documents differ from origin/main
#   bash scripts/check.sh --all    also the slow tests and, when the website is touched, the website in Chromium
set -euo pipefail
cd "$(dirname "$0")/.."
all=false
[[ "${1:-}" == --all ]] && all=true
# On GitHub, tests.yml decides this before the machines start, and the nightly run always checks everything.
if [[ -z "${CI:-}" ]] && ! $all && [[ "$(bash scripts/changed.sh "$(git merge-base origin/main HEAD 2>/dev/null)")" == docs ]]; then
  echo "Only documents changed: nothing to check."
  exit 0
fi
# On Windows, python3 can be an advert for the Microsoft Store instead of Python.
python=${PYTHON:-$(python3 -c "print('python3')" 2>/dev/null || echo python)}
# On GitHub the machine is new, so everything goes straight in. Elsewhere it goes into .venv.
if [[ -z "${CI:-}" ]]; then
  [[ -d .venv ]] || "$python" -m venv .venv
  python=.venv/bin/python
  [[ -x $python ]] || python=.venv/Scripts/python
fi
"$python" -m pip install --quiet -e ".[dev]"
"$python" -m ruff check .
# Mistakes in workflows and scripts, wherever these tools are installed. To have actionlint: pip install -r scripts/lint.txt
if command -v actionlint >/dev/null; then actionlint; fi
if [[ "${RUNNER_OS:-}" != Windows ]] && command -v shellcheck >/dev/null; then shellcheck scripts/*.sh .githooks/pre-push; fi
if ! $all; then
  "$python" -m pytest -q -m "not slow"
  exit 0
fi
"$python" -m pytest -q

# The website has its own workflow on GitHub. It is tried when the site or the engine it runs differs from origin/main.
base="$(git merge-base origin/main HEAD)"
paths=(site src/boardlift/core src/boardlift/__init__.py demo/make_demo.py scripts/lecture.sh)
# A new file that isn't committed yet shows only in the second command.
if git diff --quiet "$base" -- "${paths[@]}" && [[ -z "$(git ls-files --others --exclude-standard -- "${paths[@]}")" ]]; then exit 0; fi
video="$(mktemp -d)/lecture.webm"
PYTHON="$python" bash scripts/lecture.sh "$video"
"$python" -m pip install --quiet onnx numpy
npm ci --prefix site
"$python" site/build.py
cd site
npx playwright install chromium
VIDEO="$video" node tests/site.mjs chromium
