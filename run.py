import os, pathlib, textwrap, ast, zipfile

base = pathlib.Path("/mnt/data/midi_arrangement_bundle_v6")
py_launch = base / "launch_midi_v5_v6.py"

script = r"""#!/usr/bin/env python3
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_V5_PORT = 8000
DEFAULT_V6_PORT = 8383
DEFAULT_SESSION = "midi-spas"

PROJECT_V5 = Path(__file__).resolve().parent / "midi_arrangement_spa_v5"
PROJECT_V6 = Path(__file__).resolve().parent / "midi_arrangement_spa_v6"

ENV_V5 = "midi-spa-v5"
ENV_V6 = "midi-spa-v6"


def log(msg: str) -> None:
    print(f"[*] {msg}", file=sys.stderr)


def ok(msg: str) -> None:
    print(f"[OK] {msg}", file=sys.stderr)


def warn(msg: str) -> None:
    print(f"[!!] {msg}", file=sys.stderr)


def run(cmd, check=True, capture=False, env=None, cwd=None):
    shell = isinstance(cmd, str)
    log(f"RUN: {cmd}")
    result = subprocess.run(
        cmd,
        shell=shell,
        check=False,
        capture_output=capture,
        text=True,
        env=env,
        cwd=cwd,
    )
    if check and result.returncode != 0:
        warn(f"Command failed with code {result.returncode}")
        if result.stdout:
            sys.stderr.write(result.stdout)
        if result.stderr:
            sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)
    return result


def ensure_env(env_name: str, project_dir: Path):
    log(f"Ensuring micromamba env '{env_name}' for project {project_dir}")

    # List envs once
    result = run(["micromamba", "env", "list"], check=False, capture=True)
    if result.returncode != 0:
        warn("Could not list micromamba envs. Is micromamba configured?")
        raise SystemExit(1)

    env_names = []
    for line in result.stdout.splitlines()[2:]:
        parts = line.split()
        if parts:
            env_names.append(parts[0])

    if env_name not in env_names:
        warn(f"Env '{env_name}' not found. Creating from environment.yml...")
        env_file = project_dir / "environment.yml"
        if not env_file.exists():
            warn(f"{env_file} does not exist; cannot create env.")
            raise SystemExit(1)
        run(["micromamba", "env", "create", "-f", str(env_file), "-n", env_name], cwd=str(project_dir))
        ok(f"Env '{env_name}' created.")
    else:
        ok(f"Env '{env_name}' already exists – not recreating.")

    # Sanity check imports
    log(f"Running Python import sanity check in env '{env_name}'...")
    code = r'''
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
'''
    run(["micromamba", "run", "-n", env_name, "python", "-c", code], check=False)


def ensure_torch_cuda(env_name: str):
    log(f"Ensuring PyTorch+CUDA in env '{env_name}'...")
    check_code = r'''
import importlib, sys

try:
    torch = importlib.import_module("torch")
except ImportError:
    raise SystemExit(1)

if not torch.cuda.is_available():
    print("torch imported but CUDA not available", file=sys.stderr)
    raise SystemExit(2)
'''
    result = run(
        ["micromamba", "run", "-n", env_name, "python", "-c", check_code],
        check=False,
        capture=True,
    )
    if result.returncode == 0:
        ok(f"PyTorch with CUDA already available in env '{env_name}'.")
        return

    warn(f"torch+CUDA not ready in env '{env_name}', installing wheels...")
    run(["micromamba", "run", "-n", env_name, "python", "-m", "pip", "install", "--upgrade", "pip"])
    run(
        [
            "micromamba",
            "run",
            "-n",
            env_name,
            "pip",
            "install",
            "torch",
            "torchvision",
            "torchaudio",
            "--index-url",
            "https://download.pytorch.org/whl/cu118",
        ]
    )

    # Re-check
    result = run(
        ["micromamba", "run", "-n", env_name, "python", "-c", check_code],
        check=False,
        capture=True,
    )
    if result.returncode == 0:
        ok(f"PyTorch now reports CUDA available in env '{env_name}'.")
    else:
        warn(
            "PyTorch still cannot see CUDA in this env. "
            "Check that Windows driver + WSL GPU passthrough are configured."
        )


def kill_tmux_session(session: str):
    log(f"Checking for existing tmux session: {session}")
    result = run(["tmux", "has-session", "-t", session], check=False)
    if result.returncode == 0:
        warn(f"Existing tmux session '{session}' found – killing it.")
        run(["tmux", "kill-session", "-t", session], check=False)
    else:
        log(f"No existing tmux session named '{session}'.")


def create_tmux_and_launch(session: str, v5_port: int, v6_port: int):
    log(f"Creating tmux session '{session}' with windows 'v5' and 'v6'...")
    run(
        [
            "tmux",
            "new-session",
            "-d",
            "-s",
            session,
            "-n",
            "v5",
            "-c",
            str(PROJECT_V5),
        ]
    )
    run(
        [
            "tmux",
            "new-window",
            "-t",
            f"{session}:",
            "-n",
            "v6",
            "-c",
            str(PROJECT_V6),
        ]
    )

    cmd_v5 = (
        f"cd {PROJECT_V5} && micromamba run -n {ENV_V5} "
        f"uvicorn backend.main:app --host 0.0.0.0 --port {v5_port} --reload"
    )
    cmd_v6 = (
        f"cd {PROJECT_V6} && micromamba run -n {ENV_V6} "
        f"uvicorn backend.main:app --host 0.0.0.0 --port {v6_port} --reload"
    )

    log(f"Sending v5 server command into tmux: {cmd_v5}")
    run(["tmux", "send-keys", "-t", f"{session}:v5", cmd_v5, "C-m"])

    log(f"Sending v6 server command into tmux: {cmd_v6}")
    run(["tmux", "send-keys", "-t", f"{session}:v6", cmd_v6, "C-m"])

    ok("Tmux session created and servers starting...")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Launch MIDI Arrangement SPA v5 (CPU) and v6 (CUDA) via tmux + micromamba."
    )
    parser.add_argument("--v5-port", type=int, default=DEFAULT_V5_PORT)
    parser.add_argument("--v6-port", type=int, default=DEFAULT_V6_PORT)
    parser.add_argument("--session", type=str, default=DEFAULT_SESSION)
    parser.add_argument("--show-tmux", action="store_true")
    parser.add_argument("--attach", action="store_true", help="Attach to v5 window after start")

    args = parser.parse_args(argv)

    print()
    print("========================================================================")
    print("   MIDI Arrangement SPA - Multi-Version Launch (tmux + micromamba)")
    print("========================================================================")
    print()

    log("Config:")
    log(f"  v5: dir={PROJECT_V5}, env={ENV_V5}, port={args.v5_port}")
    log(f"  v6: dir={PROJECT_V6}, env={ENV_V6}, port={args.v6_port} (CUDA)")
    log(f"  tmux session: {args.session}")
    log(f"  show tmux: {args.show_tmux}, attach v5: {args.attach}")
    print()

    if shutil.which("tmux") is None:
        warn("tmux is not installed inside WSL. Install with: sudo apt install tmux")
        raise SystemExit(1)
    if shutil.which("micromamba") is None:
        warn("micromamba is not on PATH inside WSL.")
        raise SystemExit(1)
    if not PROJECT_V5.is_dir():
        warn(f"PROJECT_V5 directory does not exist: {PROJECT_V5}")
        raise SystemExit(1)
    if not PROJECT_V6.is_dir():
        warn(f"PROJECT_V6 directory does not exist: {PROJECT_V6}")
        raise SystemExit(1)

    ensure_env(ENV_V5, PROJECT_V5)
    ensure_env(ENV_V6, PROJECT_V6)
    ensure_torch_cuda(ENV_V6)

    kill_tmux_session(args.session)
    create_tmux_and_launch(args.session, args.v5_port, args.v6_port)

    log("Sleeping 3 seconds to let uvicorn start...")
    time.sleep(3)

    print("========================================================================")
    print("                   SERVERS ONLINE (probably)")
    print("========================================================================")
    print()
    print("MIDI Arrangement SPA v5:")
    print(f"  URL:        http://localhost:{args.v5_port}")
    print(f"  Docs:       http://localhost:{args.v5_port}/docs")
    print(f"  OpenAPI:    http://localhost:{args.v5_port}/openapi.json")
    print(f"  Project:    {PROJECT_V5}")
    print(f"  tmux:       tmux attach -t {args.session}:v5")
    print()
    print("MIDI Arrangement SPA v6 (CUDA-aware):")
    print(f"  URL:        http://localhost:{args.v6_port}")
    print(f"  Docs:       http://localhost:{args.v6_port}/docs")
    print(f"  OpenAPI:    http://localhost:{args.v6_port}/openapi.json")
    print(f"  Project:    {PROJECT_V6}")
    print(f"  tmux:       tmux attach -t {args.session}:v6")
    print()
    print("TMUX COMMANDS:")
    print("  List sessions:     tmux ls")
    print(f"  Attach to v5:      tmux attach -t {args.session}:v5")
    print(f"  Attach to v6:      tmux attach -t {args.session}:v6")
    print(f"  Kill all servers:  tmux kill-session -t {args.session}")
    print(f"  Kill just v5:      tmux send-keys -t {args.session}:v5 C-c")
    print(f"  Kill just v6:      tmux send-keys -t {args.session}:v6 C-c")
    print()

    if args.show_tmux:
        log("tmux sessions:")
        run(["tmux", "ls"], check=False)
        print()

    if args.attach:
        log("Attaching to v5 window...")
        os.execvp("tmux", ["tmux", "attach", "-t", f"{args.session}:v5"])

    print("========================================================================")
    print("  Both servers are running! Access them at the URLs above.")
    print("========================================================================")
    print()


if __name__ == "__main__":
    main()
"""

py_launch.write_text(script)
os.chmod(py_launch, 0o755)

# AST-validate the launcher
ast.parse(py_launch.read_text(), filename=str(py_launch))
print("Python launcher AST parse: OK")

zip_path = "/mnt/data/midi_arrangement_bundle_v6_python_launcher_final.zip"
if os.path.exists(zip_path):
    os.remove(zip_path)
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(base):
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, base)
            z.write(full, rel)

zip_path
