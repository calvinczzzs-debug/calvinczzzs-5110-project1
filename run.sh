#!/usr/bin/env bash
set -euo pipefail

# One-click runner for macOS/Linux
# Usage: ./run.sh [PORT]

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
PORT="${1:-${PORT:-8501}}"

echo "[info] Working dir: $SCRIPT_DIR"
echo "[info] Using port: $PORT"

# Pick python3 or python
if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "[error] Python not found. Please install Python 3." >&2
  exit 1
fi

# Create venv if missing
if [ ! -d "$VENV_DIR" ]; then
  echo "[info] Creating virtual environment at $VENV_DIR"
  "$PY" -m venv "$VENV_DIR"
fi

echo "[info] Activating virtual environment"
source "$VENV_DIR/bin/activate"

echo "[info] Installing requirements"
pip install -r "$SCRIPT_DIR/dashboard/requirements.txt"

echo "[info] Starting Streamlit app"
exec streamlit run "$SCRIPT_DIR/dashboard/app.py" --server.port "$PORT"