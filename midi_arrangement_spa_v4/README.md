# MIDI Arrangement SPA (v4)

Small FastAPI + vanilla JS tool that ingests multiple `.mid/.midi` files and
emits a bar‑aware, role‑aware JSON summary that is easy to paste into an LLM
prompt.

## What it does

* Accepts multiple MIDI files (drag‑select from your Ableton project export).
* Uses `pretty_midi` to parse tracks and notes.
* Infers a global tempo and time signature (default 140 BPM, 4/4 if missing).
* Classifies each lane into coarse roles:
  * `sub_bass`, `mid_bass`, `drums/percussion`, `chords/pads`, `lead/melody`, `fx/other`.
* Rolls everything up by approximate bar index and computes:
  * note counts,
  * relative intensity per bar (0..1),
  * which roles are present in which bars.
* Returns JSON shaped for LLM prompts and shows it as a fenced `json` block
  with a one‑click copy button.

## Quickstart with micromamba

```bash
cd midi_arrangement_spa_v4
./dev.sh
```

This will:

1. Create (or reuse) a `micromamba` env called `midi-arrangement-spa`
   from `environment.yml`.
2. Activate it.
3. Run `uvicorn backend.app:app --reload` on `http://127.0.0.1:8000`.

Then open that URL in a browser, select your `.mid/.midi` files, and hit
**Analyze**.

## Production notes

* For local tooling, `uvicorn` with `--reload` is fine.
* For a real deployment, run behind Gunicorn or another process manager, e.g.:

  ```bash
  gunicorn -k uvicorn.workers.UvicornWorker -w 4 -b 0.0.0.0:8000 backend.app:app
  ```

* CORS in `backend/app.py` allows common localhost setups. If you host the SPA
  somewhere else, pin `allow_origins` to your real domain(s).
* The Clipboard API integration uses `navigator.clipboard.writeText` where
  available and falls back to a hidden `<textarea>` if the browser refuses
  programmatic access.

## LLM JSON shape

The frontend surfaces a trimmed JSON view with the following shape:

```json
{
  "schema": "midi_arrangement_analysis_v2",
  "bpm_estimate": 140.0,
  "time_signature": {"numerator": 4, "denominator": 4},
  "beats_per_bar": 4.0,
  "tracks": [
    {
      "idx": 0,
      "label": "File 1 – Inst 1",
      "role": "sub_bass",
      "note_count": 64,
      "total_duration_sec": 32.0
    }
  ],
  "bars": [
    {
      "index": 25,
      "total_notes": 18,
      "intensity": 0.75,
      "notes_by_role": {
        "sub_bass": 8,
        "mid_bass": 6,
        "drums/percussion": 4
      }
    }
  ],
  "role_coverage": {
    "sub_bass": 0.75,
    "mid_bass": 0.35,
    "drums/percussion": 0.92,
    "chords/pads": 0.40,
    "lead/melody": 0.20,
    "fx/other": 0.10
  },
  "hints": [
    "Sub-bass is present in most bars but mid-bass is missing. Consider duplicating your sub..."
  ]
}
```

That snippet is guaranteed to be valid JSON; you can ask your model to:

* Propose arrangement changes per bar.
* Design mid‑bass and lead patterns that avoid crowding the snares.
* Suggest where to introduce fills, switch‑ups, and fake‑outs.

## Extensibility

* `backend/midi_analysis_core.py` is the only place with musical logic.
* You can add richer metrics (syncopation scores, motif IDs, etc.) by
  extending the `BarSummary` dataclass and the aggregation loop.
* `environment.yml` already includes `muspy` so you can experiment with
  more advanced symbolic music tooling without changing the SPA surface.
