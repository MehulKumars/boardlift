#!/usr/bin/env bash
# Says what a change can break: "docs" when only words and pictures changed, "code" for everything else.
# check.sh and GitHub both ask this script. When it can't tell, it says "code".
#   bash scripts/changed.sh origin/main
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
# Uncommitted and new files count too.
files=$(git diff --name-only --no-renames "${1:-}" -- 2>/dev/null) || { echo code; exit 0; }
files+=$'\n'$(git ls-files --others --exclude-standard)
# The package and the Windows app are built with these three, so one that is gone is not a change to words.
[[ -f README.md && -f LICENSE && -f THIRD_PARTY.md ]] || { echo code; exit 0; }
if grep -v -e '^$' -e '\.md$' -e '^docs/' -e '^LICENSE$' -e '^\.github/ISSUE_TEMPLATE/' <<<"$files" >/dev/null; then echo code; else echo docs; fi
