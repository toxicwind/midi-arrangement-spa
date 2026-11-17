#!/usr/bin/env bash
set -euo pipefail

########################################
# Config – edit these for your setup
########################################

# Default ports (can override via CLI)
V3_PORT=8000
V4_PORT=8001
V5_PORT=8002

# Project directories inside WSL (mirror your F:\ paths)
PROJECT_V3="/mnt/f/development/midi_arrangement_spa_v3"
PROJECT_V4="/mnt/f/development/midi_arrangement_spa_v4"
PROJECT_V5="/mnt/f/development/midi_arrangement_spa_v5"

# Micromamba env names
ENV_V3="midi-spa-v3"
ENV_V4="midi-spa-v4"
ENV_V5="midi-spa-v5"

# Path to environment.yml in each project
ENV_FILE_V3="environment.yml"
ENV_FILE_V4="environment.yml"
ENV_FILE_V5="environment.yml"

# tmux session name
SESSION_NAME="midi-servers"

# Flags
SHOW_TMUX=0
ATTACH_V3=0
DEBUG=0

########################################
# Logging helpers
########################################

log()    { printf '[*] %s\n' "$*" >&2; }
ok()     { printf '[OK] %s\n' "$*" >&2; }
warn()   { printf '[!!] %s\n' "$*" >&2; }
debug()  { [[ "$DEBUG" -eq 1 ]] && printf '[DBG] %s\n' "$*" >&2; }

run_dbg() {
  debug "RUN: $*"
  eval "$@"
}

########################################
# Argument parsing
########################################

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]

Options:
  --v3-port PORT     Port for v3 server (default: ${V3_PORT})
  --v4-port PORT     Port for v4 server (default: ${V4_PORT})
  --v5-port PORT     Port for v5 server (default: ${V5_PORT})
  --show-tmux        After starting, show "tmux ls"
  --attach           After starting, attach to v3 window
  --debug            Verbose debug logging (and shell trace)
  -h, --help         Show this help

Typical Windows call:
  wsl ~/launch-midi-multi-server.sh --show-tmux --debug
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --v3-port)   V3_PORT="$2"; shift 2 ;;
    --v4-port)   V4_PORT="$2"; shift 2 ;;
    --v5-port)   V5_PORT="$2"; shift 2 ;;
    --show-tmux) SHOW_TMUX=1; shift ;;
    --attach)    ATTACH_V3=1; shift ;;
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
log "  v3: dir=$PROJECT_V3, env=$ENV_V3, port=$V3_PORT"
log "  v4: dir=$PROJECT_V4, env=$ENV_V4, port=$V4_PORT"
log "  v5: dir=$PROJECT_V5, env=$ENV_V5, port=$V5_PORT"
log "  tmux session: $SESSION_NAME"
log "  show tmux: $SHOW_TMUX, attach v3: $ATTACH_V3, debug: $DEBUG"
echo

if ! command -v tmux >/dev/null 2>&1; then
  warn "tmux is not installed in WSL. Install it: sudo apt install tmux"
  exit 1
fi

if ! command -v micromamba >/dev/null 2>&1; then
  warn "micromamba is not on PATH inside WSL."
  warn "Make sure your shell init (e.g. ~/.bashrc) sets it up."
  exit 1
fi

if [[ ! -d "$PROJECT_V3" ]]; then
  warn "PROJECT_V3 directory does not exist: $PROJECT_V3"
fi

if [[ ! -d "$PROJECT_V4" ]]; then
  warn "PROJECT_V4 directory does not exist: $PROJECT_V4"
fi

if [[ ! -d "$PROJECT_V5" ]]; then
  warn "PROJECT_V5 directory does not exist: $PROJECT_V5"
fi

########################################
# Env creation/check helper
########################################

ensure_env() {
  local env_name="$1"
  local proj_dir="$2"
  local env_file="$3"

  log "Ensuring micromamba env '$env_name' for project: $proj_dir"

  if ! micromamba env list | awk 'NR>2 {print $1}' | grep -qx "$env_name"; then
    if [[ -f "$proj_dir/$env_file" ]]; then
      warn "Env '$env_name' not found. Creating from $proj_dir/$env_file..."
      (
        cd "$proj_dir"
        micromamba env create -f "$env_file" -n "$env_name"
      )
      ok "Env '$env_name' created."
    else
      warn "Env '$env_name' not found and $proj_dir/$env_file is missing; skipping creation."
    fi
  else
    ok "Env '$env_name' already exists – not recreating."
  fi

  # If env exists, try to ensure core packages are present.
  if micromamba env list | awk 'NR>2 {print $1}' | grep -qx "$env_name"; then
    if ! micromamba run -n "$env_name" python -c 'import fastapi,uvicorn,numpy; import pretty_midi; import multipart' >/dev/null 2>&1; then
      warn "Core Python packages missing in env '$env_name' – attempting pip install inside env."
      micromamba run -n "$env_name" bash -lc 'pip install --upgrade fastapi "uvicorn[standard]" numpy pretty_midi python-multipart' ||         warn "pip install of core packages failed in env '$env_name'; backend may still be missing dependencies."
    else
      ok "Core Python packages look sane in env '$env_name'."
    fi
  else
    warn "Env '$env_name' still not present after attempted creation."
  fi
}

########################################
# CUDA / PyTorch helper
########################################

ensure_cuda_for_env() {
  local env_name="$1"

  log "Checking CUDA / PyTorch in env '$env_name'..."

  if ! micromamba env list | awk 'NR>2 {print $1}' | grep -qx "$env_name"; then
    warn "Env '$env_name' does not exist; skipping CUDA checks."
    return 0
  fi

  if micromamba run -n "$env_name" python -c 'import sys; import importlib; 
mod = importlib.util.find_spec("torch"); 
imported = False
if mod is not None:
    import torch
    imported = True
    ok = bool(getattr(torch, "cuda", None) and torch.cuda.is_available())
else:
    ok = False
sys.exit(0 if (imported and ok) else 1)' >/dev/null 2>&1; then
    ok "CUDA-ready torch already available in env '$env_name'."
    return 0
  fi

  warn "CUDA-ready torch not detected in env '$env_name'. Attempting to install PyTorch CUDA 12.8 wheels (best-effort)..."
  micromamba run -n "$env_name" bash -lc 'pip install --upgrade torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128' ||     warn "PyTorch CUDA wheel installation failed in env '$env_name' (this is non-fatal)."
}

########################################
# Ensure envs exist and are sane
########################################

ensure_env "$ENV_V3" "$PROJECT_V3" "$ENV_FILE_V3"
ensure_env "$ENV_V4" "$PROJECT_V4" "$ENV_FILE_V4"
ensure_env "$ENV_V5" "$PROJECT_V5" "$ENV_FILE_V5"

# GPU / CUDA best-effort setup for all envs
ensure_cuda_for_env "$ENV_V3"
ensure_cuda_for_env "$ENV_V4"
ensure_cuda_for_env "$ENV_V5"

########################################
# Kill existing tmux session if any
########################################

log "Checking for existing tmux session: $SESSION_NAME"
if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  warn "Existing tmux session '$SESSION_NAME' found – killing it."
  run_dbg "tmux kill-session -t "$SESSION_NAME""
else
  debug "No existing tmux session named '$SESSION_NAME'."
fi

########################################
# Create new session + windows
########################################

log "Creating tmux session '$SESSION_NAME' with windows 'v3', 'v4', and 'v5'..."

run_dbg "tmux new-session -d -s "$SESSION_NAME" -n "v3" -c "$PROJECT_V3""
run_dbg "tmux new-window -t "${SESSION_NAME}:" -n "v4" -c "$PROJECT_V4""
run_dbg "tmux new-window -t "${SESSION_NAME}:" -n "v5" -c "$PROJECT_V5""

########################################
# Launch servers with micromamba run
########################################

CMD_V3="cd \"$PROJECT_V3\" && micromamba run -n \"$ENV_V3\" uvicorn backend.main:app --host 0.0.0.0 --port $V3_PORT --reload"
CMD_V4="cd \"$PROJECT_V4\" && micromamba run -n \"$ENV_V4\" uvicorn backend.app:app  --host 0.0.0.0 --port $V4_PORT --reload"
CMD_V5="cd \"$PROJECT_V5\" && micromamba run -n \"$ENV_V5\" uvicorn backend.app:app  --host 0.0.0.0 --port $V5_PORT --reload"

debug "v3 server command: $CMD_V3"
debug "v4 server command: $CMD_V4"
debug "v5 server command: $CMD_V5"

log "Sending v3 server command into tmux..."
run_dbg "tmux send-keys -t "${SESSION_NAME}:v3" "$CMD_V3" C-m"

log "Sending v4 server command into tmux..."
run_dbg "tmux send-keys -t "${SESSION_NAME}:v4" "$CMD_V4" C-m"

log "Sending v5 server command into tmux..."
run_dbg "tmux send-keys -t "${SESSION_NAME}:v5" "$CMD_V5" C-m"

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
echo "MIDI Arrangement SPA v3:"
echo "  URL:        http://localhost:${V3_PORT}"
echo "  Docs:       http://localhost:${V3_PORT}/docs"
echo "  OpenAPI:    http://localhost:${V3_PORT}/openapi.json"
echo "  Project:    ${PROJECT_V3}"
echo "  tmux:       tmux attach -t ${SESSION_NAME}:v3"
echo
echo "MIDI Arrangement SPA v4:"
echo "  URL:        http://localhost:${V4_PORT}"
echo "  Docs:       http://localhost:${V4_PORT}/docs"
echo "  OpenAPI:    http://localhost:${V4_PORT}/openapi.json"
echo "  Project:    ${PROJECT_V4}"
echo "  tmux:       tmux attach -t ${SESSION_NAME}:v4"
echo
echo "MIDI Arrangement SPA v5:"
echo "  URL:        http://localhost:${V5_PORT}"
echo "  Docs:       http://localhost:${V5_PORT}/docs"
echo "  OpenAPI:    http://localhost:${V5_PORT}/openapi.json"
echo "  Project:    ${PROJECT_V5}"
echo "  tmux:       tmux attach -t ${SESSION_NAME}:v5"
echo
echo "TMUX COMMANDS:"
echo "  List sessions:     tmux ls"
echo "  Attach to v3:      tmux attach -t ${SESSION_NAME}:v3"
echo "  Attach to v4:      tmux attach -t ${SESSION_NAME}:v4"
echo "  Attach to v5:      tmux attach -t ${SESSION_NAME}:v5"
echo "  Kill all servers:  tmux kill-session -t ${SESSION_NAME}"
echo "  Kill just v3:      tmux send-keys -t ${SESSION_NAME}:v3 C-c"
echo "  Kill just v4:      tmux send-keys -t ${SESSION_NAME}:v4 C-c"
echo "  Kill just v5:      tmux send-keys -t ${SESSION_NAME}:v5 C-c"
echo

if [[ "$SHOW_TMUX" -eq 1 ]]; then
  log "tmux sessions:"
  run_dbg "tmux ls || true"
  echo
fi

if [[ "$ATTACH_V3" -eq 1 ]]; then
  log "Attaching to v3 window..."
  exec tmux attach -t "${SESSION_NAME}:v3"
fi

echo "========================================================================"
echo "  All three servers are running! Access them at the URLs above."
echo "========================================================================"
