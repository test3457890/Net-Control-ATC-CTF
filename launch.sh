#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import flask, yaml, tomlkit, netcontrol.desktop' >/dev/null 2>&1; then
    python3 install/bootstrap.py
fi
exec .venv/bin/python -m netcontrol.desktop "$@"
