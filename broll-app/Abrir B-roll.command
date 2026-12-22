#!/bin/bash
# Doble clic para abrir la app.
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
# caffeinate evita que la Mac se duerma mientras la app está abierta (para usarla desde el celular)
exec caffeinate -i python3 app.py
