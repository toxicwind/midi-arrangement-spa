#!/usr/bin/env bash
set -euo pipefail

########################################
# Config – defaults (override via CLI)
########################################

V5_PORT=8000
V6_PORT=8383

SESSION_NAME="midi-servers"

SHOW_TMUX=0
ATTACH_V5=0
DEBUG=0

# Resolve project directories relative to this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_V5="${SCRIPT_DIR}/midi_arrangement_spa_v5"
PROJECT_V6="${SCRIPT_DIR}/midi_arrangement_spa_v6"

ENV_V5="midi-spa-v5"
ENV_V6="midi-spa-v6"

########################################
# Logging helpers
########################################

log()    { printf '[*] %s
' "$*" >&2; }
ok()     { printf '[OK] %s
' "$*" >&2; }
warn()   { printf '[!!] %s
' "$*" >&2; }
debug()  { [[ "$DEBUG" -eq 1 ]] && printf '[DBG] %s
' "$*" >&2; }

run_dbg() {
  debug "RUN: $*"
  eval "$@"
}

########################################
# Argument parsing
########################################

usage() {
cat <<'EOF'
Usage: launch-midi-v5-v6.sh [options]

Options:
  --v5-port PORT     Port for v5 server (default: 8000)
  --v6-port PORT     Port for v6 CUDA server (default: 8383)
  --show-tmux        After starting, show "tmux ls"
  --attach           After starting, attach to v5 window
  --debug            Verbose debug logging (adds shell trace)
  -h, --help         Show this help

Typical Windows call:
  wsl /path/to/launch-midi-v5-v6.sh --show-tmux
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --v5-port)   V5_PORT="$2"; shift 2 ;;
    --v6-port)   V6_PORT="$2"; shift 2 ;;
    --show-tmux) SHOW_TMUX=1; shift ;;
    --attach)    ATTACH_V5=1; shift ;;
    --debug)     DEBUG=1; shift ;;
    -h|--help)   usage; exit 0 ;;
    *)
      warn "Unknown argument: $1"
      usage
      exit 1 ;;
  esac
done

if [[ "$DEBUG" -eq 1 ]]; then
  set -x
fi

########################################
# Sanity checks
########################################

echo
echo "========================================================================"
echo "   MIDI Arrangement SPA - Multi-Version Launch (tmux + micromamba)"
echo "========================================================================"
echo

log "Config:"
log "  v5: dir=${PROJECT_V5}, env=${ENV_V5}, port=${V5_PORT}"
log "  v6: dir=${PROJECT_V6}, env=${ENV_V6}, port=${V6_PORT} (CUDA)"
log "  tmux session: ${SESSION_NAME}"
log "  show tmux: ${SHOW_TMUX}, attach v5: ${ATTACH_V5}, debug: ${DEBUG}"
echo

if ! command -v tmux >/dev/null 2>&1; then
  warn "tmux is not installed in WSL. Install it: sudo apt install tmux"
  exit 1
fi

if ! command -v micromamba >/dev/null 2>&1; then
  warn "micromamba is not on PATH inside WSL."
  warn "Make sure your shell init (e.g. ~/.bashrc) exports it."
  exit 1
fi

if [[ ! -d "${PROJECT_V5}" ]]; then
  warn "PROJECT_V5 directory does not exist: ${PROJECT_V5}"
  exit 1
fi

if [[ ! -d "${PROJECT_V6}" ]]; then
  warn "PROJECT_V6 directory does not exist: ${PROJECT_V6}"
  exit 1
fi

########################################
# Env creation/check helper
########################################

ensure_env() {
  local env_name="$1"
  local proj_dir="$2"
  local env_file="$3"

  log "Ensuring micromamba env '${env_name}' for project: ${proj_dir}"

  if ! micromamba env list >/tmp/.micromamba_env_list 2>/dev/null; then
    warn "Unable to list micromamba envs; is micromamba configured correctly?"
    exit 1
  fi

  if awk 'NR>2 {print $1}' /tmp/.micromamba_env_list | grep -qx "${env_name}"; then
    ok "Env '${env_name}' already exists – not recreating."
  else
    warn "Env '${env_name}' not found. Creating from ${env_file}..."
    if [[ ! -f "${proj_dir}/${env_file}" ]]; then
      warn "  ERROR: ${proj_dir}/${env_file} does not exist – cannot create env."
      exit 1
    fi
    (
      cd "${proj_dir}"
      micromamba env create -f "${env_file}" -n "${env_name}"
    )
    ok "Env '${env_name}' created."
  fi

  debug "Running import sanity check in env '${env_name}'..."

  micromamba run -n "${env_name}" python - <<'PY' || {
      import sys
      print("Sanity check failed in this env.", file=sys.stderr)
      raise SystemExit(1)
  }
import importlib, sys

pkgs = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("pretty_midi", "pretty_midi"),
    ("numpy", "numpy"),
    ("python-multipart", "multipart"),
]

print("Python:", sys.version.split()[0])
for pkg_name, mod_name in pkgs:
    try:
        importlib.import_module(mod_name)
        print(f"[OK] {pkg_name} (module '{mod_name}') importable")
    except Exception as e:
        print(f"[!!] {pkg_name} (module '{mod_name}') missing or broken: {e}")
PY

  ok "Core imports look sane in env '${env_name}' (or you just saw explicit errors)."
}

########################################
# CUDA / PyTorch helper for v6
########################################

ensure_torch_cuda() {
  local env_name="$1"

  log "Ensuring PyTorch with CUDA is installed in env '${env_name}' (v6)..."

  if micromamba run -n "${env_name}" python - <<'PY'
import importlib, sys

try:
    torch = importlib.import_module("torch")
except ImportError:
    raise SystemExit(1)

if not torch.cuda.is_available():
    print("torch imported but CUDA not available", file=sys.stderr)
    raise SystemExit(2)
PY
  then
    ok "PyTorch with CUDA already available in env '${env_name}'."
    return 0
  fi

  warn "torch with CUDA not ready in env '${env_name}'; installing via pip (cu118 wheels from pytorch.org)..."
  micromamba run -n "${env_name}" python -m pip install --upgrade pip
  micromamba run -n "${env_name}" pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

  if micromamba run -n "${env_name}" python - <<'PY'
import torch

print("torch version:", torch.__version__)
print("cuda available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("device count:", torch.cuda.device_count())
    if torch.cuda.device_count() > 0:
        print("device 0:", torch.cuda.get_device_name(0))
PY
  then
    ok "PyTorch now reports CUDA as available in env '${env_name}' (if your driver/WSL stack is healthy)."
  else
    warn "PyTorch still cannot see CUDA in env '${env_name}'. Check your Windows driver + WSL CUDA setup."
  fi
}

########################################
# Ensure envs exist and are sane
########################################

ensure_env "${ENV_V5}" "${PROJECT_V5}" "environment.yml"
ensure_env "${ENV_V6}" "${PROJECT_V6}" "environment.yml"
ensure_torch_cuda "${ENV_V6}"

########################################
# Kill existing tmux session if any
########################################

log "Checking for existing tmux session: ${SESSION_NAME}"
if tmux has-session -t "${SESSION_NAME}" 2>/dev/null; then
  warn "Existing tmux session '${SESSION_NAME}' found – killing it."
  run_dbg "tmux kill-session -t "${SESSION_NAME}""
else
  debug "No existing tmux session named '${SESSION_NAME}'."
fi

########################################
# Create new session + windows
########################################

log "Creating tmux session '${SESSION_NAME}' with windows 'v5' and 'v6'..."

run_dbg "tmux new-session -d -s \"${SESSION_NAME}\" -n \"v5\" -c \"${PROJECT_V5}\""
run_dbg "tmux new-window -t \"${SESSION_NAME}:\" -n \"v6\" -c \"${PROJECT_V6}\""

########################################
# Launch servers with micromamba run
########################################

CMD_V5="cd \"${PROJECT_V5}\" && micromamba run -n \"${ENV_V5}\" uvicorn backend.main:app --host 0.0.0.0 --port ${V5_PORT} --reload"
CMD_V6="cd \"${PROJECT_V6}\" && micromamba run -n \"${ENV_V6}\" uvicorn backend.main:app --host 0.0.0.0 --port ${V6_PORT} --reload"

debug "v5 server command: ${CMD_V5}"
debug "v6 server command: ${CMD_V6}"

log "Sending v5 server command into tmux..."
run_dbg "tmux send-keys -t \"${SESSION_NAME}:v5\" \"${CMD_V5}\" C-m"

log "Sending v6 server command into tmux..."
run_dbg "tmux send-keys -t \"${SESSION_NAME}:v6\" \"${CMD_V6}\" C-m"

ok "Tmux session created and servers starting..."
echo

########################################
# Wait for servers to boot
########################################

log "Sleeping 3 seconds to let uvicorn start..."
sleep 3

########################################
# Final info + optional tmux show/attach
########################################

echo "========================================================================"
echo "                   SERVERS ONLINE (probably)"
echo "========================================================================"
echo
echo "MIDI Arrangement SPA v5:"
echo "  URL:        http://localhost:${V5_PORT}"
echo "  Docs:       http://localhost:${V5_PORT}/docs"
echo "  OpenAPI:    http://localhost:${V5_PORT}/openapi.json"
echo "  Project:    ${PROJECT_V5}"
echo "  tmux:       tmux attach -t ${SESSION_NAME}:v5"
echo
echo "MIDI Arrangement SPA v6 (CUDA-aware):"
echo "  URL:        http://localhost:${V6_PORT}"
echo "  Docs:       http://localhost:${V6_PORT}/docs"
echo "  OpenAPI:    http://localhost:${V6_PORT}/openapi.json"
echo "  Project:    ${PROJECT_V6}"
echo "  tmux:       tmux attach -t ${SESSION_NAME}:v6"
echo
echo "TMUX COMMANDS:"
echo "  List sessions:     tmux ls"
echo "  Attach to v5:      tmux attach -t ${SESSION_NAME}:v5"
echo "  Attach to v6:      tmux attach -t ${SESSION_NAME}:v6"
echo "  Kill all servers:  tmux kill-session -t ${SESSION_NAME}"
echo "  Kill just v5:      tmux send-keys -t ${SESSION_NAME}:v5 C-c"
echo "  Kill just v6:      tmux send-keys -t ${SESSION_NAME}:v6 C-c"
echo

if [[ "${SHOW_TMUX}" -eq 1 ]]; then
  log "tmux sessions:"
  run_dbg "tmux ls || true"
  echo
fi

if [[ "${ATTACH_V5}" -eq 1 ]]; then
  log "Attaching to v5 window..."
  exec tmux attach -t "${SESSION_NAME}:v5"
fi

echo "========================================================================"
echo "  Both servers are running! Access them at the URLs above."
echo "========================================================================"
echo
