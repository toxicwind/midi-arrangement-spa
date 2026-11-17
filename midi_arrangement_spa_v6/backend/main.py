from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pretty_midi
import numpy as np
import io
import json
import html

app = FastAPI(title="MIDI Arrangement SPA", version="0.5.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class FileSummary(BaseModel):
    file_name: str
    duration_seconds: float
    tempo_bpm: float
    instrument_count: int
    instrument_labels: list[str]
    note_count: int
    note_density_per_second: float


class BatchSummary(BaseModel):
    files: list[FileSummary]
    suggestion_text: str
    markdown_block: str
    html_block: str


def summarize_midi(file_name: str, data: bytes) -> FileSummary:
    pm = pretty_midi.PrettyMIDI(io.BytesIO(data))
    duration = float(pm.get_end_time() or 0.0)
    tempo = float(pm.estimate_tempo() or 0.0)

    instruments = pm.instruments
    instrument_labels: list[str] = []
    total_notes = 0

    for inst in instruments:
        total_notes += len(inst.notes)
        name = inst.name.strip() if inst.name else ""
        if not name and inst.program is not None:
            try:
                name = pretty_midi.program_to_instrument_name(inst.program)
            except Exception:
                name = f"Program {inst.program}"
        if inst.is_drum:
            name = name or "Drums"
        instrument_labels.append(name or "Unknown")

    if duration > 0:
        note_density = total_notes / duration
    else:
        note_density = 0.0

    return FileSummary(
        file_name=file_name,
        duration_seconds=round(duration, 3),
        tempo_bpm=round(tempo, 2),
        instrument_count=len(instruments),
        instrument_labels=instrument_labels,
        note_count=total_notes,
        note_density_per_second=round(note_density, 3),
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/analyze", response_model=BatchSummary)
async def analyze(files: list[UploadFile] = File(...)) -> BatchSummary:
    summaries: list[FileSummary] = []
    for f in files:
        data = await f.read()
        try:
            summary = summarize_midi(f.filename, data)
            summaries.append(summary)
        except Exception as exc:  # pragma: no cover - defensive
            summaries.append(
                FileSummary(
                    file_name=f.filename,
                    duration_seconds=0.0,
                    tempo_bpm=0.0,
                    instrument_count=0,
                    instrument_labels=[f"PARSE_ERROR: {exc}"],
                    note_count=0,
                    note_density_per_second=0.0,
                )
            )

    if summaries:
        tempos = [s.tempo_bpm for s in summaries if s.tempo_bpm > 0]
        avg_tempo = float(np.mean(tempos)) if tempos else 0.0
        avg_density = float(np.mean([s.note_density_per_second for s in summaries]))
        suggestion_parts = [
            f"{len(summaries)} MIDI file(s) analyzed.",
            f"Average tempo around {avg_tempo:.1f} BPM." if avg_tempo > 0 else "Tempo could not be reliably estimated.",
            f"Average note density ≈ {avg_density:.2f} notes/sec.",
            "Use denser mid-range parts (100–1000 Hz) to glue drums + subs, and keep kicks/snares clear.",
        ]
    else:
        suggestion_parts = ["No files parsed; check uploads."]

    suggestion_text = " ".join(suggestion_parts)

    payload = {
        "files": [s.model_dump() for s in summaries],
        "advice": suggestion_text,
    }
    json_str = json.dumps(payload, indent=2)

    markdown_block = f"```json\n{json_str}\n```"
    escaped_json = html.escape(json_str)

    html_block = (
        '<div class="midi-analysis-snippet">'
        '<button type="button" '
        'onclick="navigator.clipboard && '
        'navigator.clipboard.writeText(this.nextElementSibling.innerText);">'
        'Copy JSON'
        '</button>'
        '<pre><code class="language-json">'
        f'{escaped_json}'
        '</code></pre>'
        '</div>'
    )

    return BatchSummary(
        files=summaries,
        suggestion_text=suggestion_text,
        markdown_block=markdown_block,
        html_block=html_block,
    )


@app.get("/gpu")
async def gpu_info() -> dict:
    try:
        import torch  # type: ignore
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "torch_import": "failed",
            "error": str(exc),
            "cuda_available": False,
        }

    cuda_available = bool(getattr(torch.cuda, "is_available", lambda: False)())
    info: dict[str, object] = {
        "torch_version": getattr(torch, "__version__", "unknown"),
        "cuda_available": cuda_available,
        "device_count": int(getattr(torch.cuda, "device_count", lambda: 0)()),
    }
    if cuda_available and info["device_count"] > 0:
        try:
            info["device_0_name"] = torch.cuda.get_device_name(0)
        except Exception as exc:  # pragma: no cover
            info["device_0_name_error"] = str(exc)
    return info
