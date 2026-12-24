#!/usr/bin/env bash
# Sets up (first time only) and starts ChessAI on macOS or Linux.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c "import flask" 2>/dev/null || .venv/bin/python -m pip install -q -r requirements.txt
exec .venv/bin/python -m chessai web
