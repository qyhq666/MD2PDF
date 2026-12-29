#!/bin/bash
set -e
cd -- "$(dirname -- "$(readlink -f -- "$0")")"
unset PYTHONPATH PYTHONHOME QT_PLUGIN_PATH
exec .venv/bin/python -B main.py "$@"
