#!/usr/bin/env bash
# The one check: lint and the quick tests. GitHub and the push guard run exactly this.
set -euo pipefail
cd "$(dirname "$0")/.."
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
"$python" -m pytest -q -m "not slow"
