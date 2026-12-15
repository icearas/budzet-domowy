#!/usr/bin/env bash
# Lokalne uruchomienie do testów: http://127.0.0.1:8765
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements-dev.txt
.venv/bin/python manage.py init
exec .venv/bin/uvicorn app.main:app --reload --port "${BUDZET_PORT:-8765}"
