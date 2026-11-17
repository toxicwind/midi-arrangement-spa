#!/usr/bin/env bash
set -euo pipefail

ENV_NAME="midi-arrangement-spa"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}"
BACKEND_DIR="${PROJECT_ROOT}/backend"

if ! command -v micromamba >/dev/null 2>&1; then
  echo "micromamba is not on PATH. Install micromamba first:"
  echo "  https://mamba.readthedocs.io/en/latest/user_guide/micromamba.html"
  exit 1
fi

echo ">>> Ensuring micromamba env '${ENV_NAME}' exists (environment.yml)…"
micromamba env create -n "${ENV_NAME}" -f "${PROJECT_ROOT}/environment.yml" -y >/dev/null 2>&1 || true

echo ">>> Starting dev server on http://localhost:8000 …"
cd "${BACKEND_DIR}"
micromamba run -n "${ENV_NAME}" uvicorn app:app --reload --host 0.0.0.0 --port 8000
