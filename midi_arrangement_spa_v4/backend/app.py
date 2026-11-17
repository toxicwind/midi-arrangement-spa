#!/usr/bin/env python3
"""FastAPI backend for the MIDI arrangement SPA.

Responsibilities:
  * Accept multiple .mid/.midi files from a form upload.
  * Run symbolic analysis via :func:`analyze_pretty_midis`.
  * Serve the frontend SPA and static assets.
  * Emit JSON that is stable and LLM‑friendly.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import List

import pretty_midi
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .midi_analysis_core import analyze_pretty_midis

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(
    title="MIDI Arrangement SPA",
    description="Upload multiple MIDI files and get a bar‑level, role‑aware JSON summary.",
    version="0.2.0",
)

# CORS – conservative but usable defaults. For dev you usually hit 127.0.0.1:8000 directly,
# but these origins keep common Vite/Next setups happy too.
origins = [
    "http://localhost",
    "http://localhost:3000",
    "http://localhost:4173",
    "http://localhost:5173",
    "http://127.0.0.1:8000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend assets
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    # Serve the SPA index HTML.
    index_path = FRONTEND_DIR / "index.html"
    return FileResponse(index_path)


@app.post("/analyze")
async def analyze(files: List[UploadFile] = File(...)) -> JSONResponse:
    """Accept multiple MIDI files and return an arrangement summary.

    The JSON shape is designed to be copy‑pasted into an LLM prompt as is.
    """
    pm_list = []
    labels: List[str] = []

    for f in files:
        try:
            raw = await f.read()
        except Exception as exc:  # pragma: no cover - ultra defensive
            return JSONResponse(
                status_code=400,
                content={"error": f"Failed reading {f.filename}: {exc}"},
            )

        if not raw:
            continue

        try:
            pm = pretty_midi.PrettyMIDI(io.BytesIO(raw))
        except Exception as exc:
            return JSONResponse(
                status_code=400,
                content={"error": f"Failed to parse {f.filename}: {exc}"},
            )

        pm_list.append(pm)
        labels.append(f.filename or f"file_{len(labels)}")

    if not pm_list:
        return JSONResponse(status_code=400, content={"error": "No valid MIDI data"})

    try:
        result = analyze_pretty_midis(pm_list, labels)
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"error": f"Analysis failed: {exc}"},
        )

    return JSONResponse(content=result)


@app.get("/healthz")
async def healthcheck() -> dict:
    return {"status": "ok"}
