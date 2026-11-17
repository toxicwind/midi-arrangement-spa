# MIDI Arrangement Analyzer SPA (LLM‑ready)

Single‑page app + FastAPI backend sitting in front of the MIDI arrangement analyzer.

## Layout

- `backend/`
  - `app.py` – FastAPI server exposing `/analyze` and serving the SPA.
  - `midi_analysis_core.py` – core analysis logic (PrettyMIDI in, JSON out).
  - `requirements.txt` – Python dependencies.
- `frontend/`
  - `index.html` – SPA entry.
  - `styles.css` – styling.
  - `app.js` – UI logic, calling `/analyze`, rendering results, and building the LLM snippet.

## Setup

```bash
cd backend
pip install -r requirements.txt
```

## Run

From the `backend` directory:

```bash
uvicorn app:app --reload
```

Then open your browser at:

```text
http://localhost:8000/
```

## What you get

- Global tempo / bar count estimate.
- Per‑track role detection (drums / bass / chords / lead / other).
- Role coverage across the song.
- Bar‑by‑bar activity map with hollow / full / breakdown flags.
- A pre‑formatted **fenced `json` code block** that you can paste directly into an LLM chat.

The fenced block looks like this:

```text
```json
{
  "schema": "midi_arrangement_analysis_v1",
  "bpm": 140.0,
  "num_bars": 64,
  "tracks": [...],
  "role_coverage": [...],
  "hints": {
    "hollow_bars": [...],
    "full_bars": [...],
    "breakdown_bars": [...]
  },
  "bars": [...]
}
```
```

Use that as context to talk about arrangement decisions without re‑describing your whole project in words.
