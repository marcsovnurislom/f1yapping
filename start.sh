#!/usr/bin/env sh
# F(1Y)apping: one command from a fresh clone to a running site (macOS / Linux).
set -e
cd "$(dirname "$0")"

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
    PY="$candidate"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.12 or newer is needed: https://www.python.org/downloads/"; exit 1
fi

[ -x .venv/bin/python ] || "$PY" -m venv .venv
echo "Installing packages (first run only takes a minute) ..."
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
exec .venv/bin/python manage.py quickstart --serve "$@"
