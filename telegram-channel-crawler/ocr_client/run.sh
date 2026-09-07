#!/usr/bin/env bash
# Start the OCR desktop client, creating its virtual environment on first run.
#
# Kept as a script rather than a system package: this gets copied onto machines that other
# people administer, and "unzip it, run it, delete the folder when done" is a much easier
# thing to agree to than an installer.
set -euo pipefail
cd "$(dirname "$0")/.."

VENV=".ocr-venv"

# Several copies of this script start at once -- `ocr-desktop@.service` is a systemd template
# and the console starts a reader per spare core -- so creating the environment has to be done
# by exactly one of them. Without the lock the losers see a directory that exists but is not
# finished and die on `.ocr-venv/bin/pip: No such file or directory`, which reads as a broken
# install rather than as a race. Observed: starting 2 readers on a fresh checkout left 1 alive.
#
# The test is `bin/python`, not the directory: the directory appears at the START of `venv`,
# so it is true for the whole window the race lives in.
(
    flock 9
    if [ ! -x "$VENV/bin/python" ]; then
        echo "[run] creating $VENV"
        rm -rf "$VENV"                 # a half-built one from an earlier crash is not reusable
        python3 -m venv "$VENV"
        "$VENV/bin/pip" install --quiet --upgrade pip
        "$VENV/bin/pip" install --quiet -r ocr_client/requirements.txt
    fi
) 9>"${TMPDIR:-/tmp}/.crawler-ocr-venv.lock"

if ! command -v tesseract >/dev/null 2>&1; then
    echo "[run] tesseract is not installed. Install it with:" >&2
    echo "        sudo apt install tesseract-ocr" >&2
    exit 1
fi

exec "$VENV/bin/python" -m ocr_client "$@"
