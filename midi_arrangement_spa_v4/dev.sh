#!/usr/bin/env bash
set -euo pipefail

ENV_NAME="midi-arrangement-spa"

# Determine script directory and cd there so relative paths work
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v micromamba >/dev/null 2>&1; then
  echo "micromamba is not installed or not on PATH." >&2
  echo "See https://mamba.readthedocs.io/ for installation options." >&2
  exit 1
fi

# Initialize micromamba shell integration for this script
eval "$(micromamba shell hook -s bash)"

if ! micromamba env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  echo "Creating micromamba environment: $ENV_NAME"
  micromamba create -y -n "$ENV_NAME" -f environment.yml
else
  echo "Using existing micromamba environment: $ENV_NAME"
fi

micromamba activate "$ENV_NAME"

# Run FastAPI dev server (reload is dev-only)
uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
