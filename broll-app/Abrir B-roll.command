#!/bin/bash
# Doble clic para abrir la app.
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
exec python3 app.py
