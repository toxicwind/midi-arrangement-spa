#!/usr/bin/env python3
"""FastAPI backend exposing MIDI arrangement analysis + serving the SPA."""

from __future__ import annotations

import io
from pathlib import Path
from typing import List

import pretty_midi
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from midi_analysis_core import analyze_pretty_midis


BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="MIDI Arrangement Analyzer SPA")

# Open CORS for local tools / localhost ports.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the compiled SPA assets
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    """Serve the SPA HTML shell."""
    index_path = FRONTEND_DIR / "index.html"
    return FileResponse(index_path)


@app.post("/analyze")
async def analyze(files: List[UploadFile] = File(...)):
    """Accept multiple MIDI files and return structured arrangement analysis.

    The response is JSON-shaped and intentionally designed to be LLM‑friendly.
    """
    if not files:
        return JSONResponse(status_code=400, content={"error": "No files uploaded"})

    pm_list: List[pretty_midi.PrettyMIDI] = []
    labels: List[str] = []

    for f in files:
        data = await f.read()
        if not data:
            continue
        try:
            pm = pretty_midi.PrettyMIDI(io.BytesIO(data))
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

    return result
