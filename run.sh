#!/usr/bin/env bash
# ======================================================================
# run.sh — Канонический запуск iskinosfera-orca (FILE_AND_FOLDER_STANDARD §2.1)
# «Правило одного клика»: без параметров, единый перехват Ctrl+C [y/N]
# ======================================================================
set -Eeuo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if [[ "$#" -ne 0 ]]; then
  echo "Использование: ./run.sh" >&2
  exit 2
fi

# Единая обёртка перехвата Ctrl+C (в non-TTY делает exec make run напрямую)
RUNNER=""
if [[ -f "docs/dev/standard/tools/interactive_runner.py" ]]; then
  RUNNER="docs/dev/standard/tools/interactive_runner.py"
elif [[ -f "tools/interactive_runner.py" ]]; then
  RUNNER="tools/interactive_runner.py"
fi

PYTHON_BIN="python3"
if [[ -x ".venv/bin/python" ]]; then
  PYTHON_BIN=".venv/bin/python"
elif ! command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

if [[ -n "$RUNNER" ]] && command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  exec "$PYTHON_BIN" "$RUNNER" --name "iskinosfera-orca" -- make run
fi

exec make run
