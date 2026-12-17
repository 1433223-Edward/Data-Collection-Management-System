#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -x .venv/bin/python || python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python scripts/start.py "$@"

