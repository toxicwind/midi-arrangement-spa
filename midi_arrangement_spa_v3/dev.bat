\
@echo off
setlocal

set ENV_NAME=midi-arrangement-spa
set SCRIPT_DIR=%~dp0
set PROJECT_ROOT=%SCRIPT_DIR%
set BACKEND_DIR=%PROJECT_ROOT%backend

where micromamba >nul 2>&1
if errorlevel 1 (
  echo micromamba is not on PATH. Install micromamba first:
  echo   https://mamba.readthedocs.io/en/latest/user_guide/micromamba.html
  exit /b 1
)

echo >>> Ensuring micromamba env "%ENV_NAME%" exists (environment.yml)…
micromamba env create -n %ENV_NAME% -f "%PROJECT_ROOT%environment.yml" -y 1>nul 2>nul

echo >>> Starting dev server on http://localhost:8000 …
cd /d "%BACKEND_DIR%"
micromamba run -n %ENV_NAME% uvicorn app:app --reload --host 0.0.0.0 --port 8000
