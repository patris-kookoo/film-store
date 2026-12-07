#!/bin/bash
# Double-click to start Film Store. Close this window to stop it.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 server.py
fi
echo "Python 3 was not found. Install it from https://www.python.org/downloads/ and try again."
read -r -p "Press Return to close."
