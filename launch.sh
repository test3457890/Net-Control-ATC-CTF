#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    python3 install/bootstrap.py
fi
exec .venv/bin/python -m netcontrol.desktop
