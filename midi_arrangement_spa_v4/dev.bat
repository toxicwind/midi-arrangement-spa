\
    @echo off
    REM Simple dev helper for Windows. Assumes you already activated the environment.
    REM If using micromamba on Windows, run:
    REM   micromamba activate midi-arrangement-spa
    REM before calling this script.

    cd /d %~dp0
    uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
