# MIDI Arrangement Analyzer SPA (LLM-ready + micromamba)

Single-page app + FastAPI backend sitting in front of the MIDI arrangement analyzer.

## Quickstart with micromamba (recommended)

From the project root (this directory) run:

### Unix (Linux/macOS)

```bash
./dev.sh
```

### Windows (PowerShell / cmd)

```bat
dev.bat
```

This will:

1. Ensure a micromamba environment named `midi-arrangement-spa` exists using `environment.yml`.
2. Run the dev server via:

   ```bash
   uvicorn app:app --reload --host 0.0.0.0 --port 8000
   ```

Open your browser at:

```text
http://localhost:8000/
```

Upload your MIDI files, inspect the arrangement, and copy the LLM-ready fenced `json` snippet.

## Layout

- `backend/`
  - `app.py` – FastAPI server exposing `/analyze` and serving the SPA.
  - `midi_analysis_core.py` – core analysis logic (PrettyMIDI in, JSON out).
  - `requirements.txt` – Python dependencies (duplicates what `environment.yml` installs via pip section).
- `frontend/`
  - `index.html` – SPA entry.
  - `styles.css` – styling.
  - `app.js` – UI logic, calling `/analyze`, rendering results, and building the LLM snippet.

If you prefer to manage environments manually, you can still:

```bash
cd backend
pip install -r requirements.txt
uvicorn app:app --reload
```

The micromamba launcher is just a convenience wrapper.
