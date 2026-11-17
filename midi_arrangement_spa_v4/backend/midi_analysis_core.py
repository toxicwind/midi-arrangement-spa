#!/usr/bin/env python3
"""Core MIDI arrangement analysis logic.

This module turns one or more :class:`pretty_midi.PrettyMIDI` objects into a
JSON-serialisable summary that is:
  * bar-aware (approximate bars in beats, assuming mostly constant tempo),
  * role-aware (sub bass / mid bass / drums / chords / lead),
  * track-aware (per-track stats),
  * LLM-friendly (simple dicts with explicit fields).

It deliberately avoids any framework dependencies so it can be reused from
FastAPI, a CLI, or a notebook.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List, Tuple, Optional

import numpy as np
import pretty_midi

# ---- Data containers -----------------------------------------------------


@dataclass
class TrackSummary:
    idx: int
    label: str
    program: Optional[int]
    is_drum: bool
    note_count: int
    total_duration_sec: float
    mean_pitch: Optional[float]
    mean_velocity: Optional[float]
    role: str


@dataclass
class BarSummary:
    index: int            # 1-based bar index
    start_beat: float
    end_beat: float
    total_notes: int
    intensity: float      # 0..1 relative to busiest bar
    notes_by_role: Dict[str, int]
    notes_by_track: Dict[str, int]


# ---- Small helpers -------------------------------------------------------


def _estimate_global_tempo(pm_list: List[pretty_midi.PrettyMIDI]) -> float:
    """Return a single BPM estimate.

    Strategy: use first tempo of first file that reports one; otherwise fall
    back to 140.0 which is your actual working tempo.
    """
    for pm in pm_list:
        tempos, _ = pm.get_tempo_changes()
        if len(tempos):
            # Use the first tempo; if there are many, they are often local rubato
            return float(tempos[0])
    return 140.0


def _estimate_time_signature(pm_list: List[pretty_midi.PrettyMIDI]) -> Tuple[int, int]:
    """Return (numerator, denominator), defaulting to 4/4.

    Ableton exports often have a single 4/4 signature at t=0; if no
    signature events are present, 4/4 is a safe assumption for dubstep / UKG.
    """
    for pm in pm_list:
        if pm.time_signature_changes:
            ts = pm.time_signature_changes[0]
            return int(ts.numerator), int(ts.denominator)
    return 4, 4


def _classify_role(mean_pitch: Optional[float], is_drum: bool) -> str:
    """Map coarse pitch + drum flag into a semantic lane role.

    Thresholds are tuned for 140 BPM bass music with standard 12‑TET MIDI
    numbers (C1=24, C2=36, C3=48, C4=60, C5=72).
    """
    if is_drum:
        return "drums/percussion"
    if mean_pitch is None:
        return "fx/other"
    p = mean_pitch
    if p < 40:
        return "sub_bass"
    if p < 52:
        return "mid_bass"
    if p < 68:
        return "chords/pads"
    return "lead/melody"


def _iter_all_instruments(pm_list: List[pretty_midi.PrettyMIDI]):
    for pm in pm_list:
        for inst in pm.instruments:
            yield pm, inst


# ---- Main analysis -------------------------------------------------------


def analyze_pretty_midis(
    pm_list: List[pretty_midi.PrettyMIDI],
    labels: List[str],
) -> Dict:
    """High-level entrypoint used by the API.

    Parameters
    ----------
    pm_list:
        List of :class:`pretty_midi.PrettyMIDI` objects, one per uploaded
        file (or more, if you merged them upstream).
    labels:
        Human-friendly names corresponding to each uploaded file. Used only
        for display; does not affect analysis.
    """
    if not pm_list:
        raise ValueError("No MIDI inputs provided")

    bpm = _estimate_global_tempo(pm_list)
    ts_num, ts_den = _estimate_time_signature(pm_list)

    # We treat a bar as (num * 4 / den) beats.
    beats_per_bar = ts_num * 4.0 / ts_den

    # Compute maximum end time across all instruments, so we know how many bars.
    max_end_time = 0.0
    for pm in pm_list:
        max_end_time = max(max_end_time, pm.get_end_time())

    seconds_per_beat = 60.0 / bpm
    total_beats = max_end_time / seconds_per_beat if seconds_per_beat > 0 else 0.0
    num_bars = int(total_beats / beats_per_bar) + 1 if total_beats > 0 else 1

    # ---- Per-track summaries ---------------------------------------------

    track_summaries: List[TrackSummary] = []
    track_id_map: Dict[Tuple[int, int, bool], int] = {}
    # key: (pm_index, instrument_index, is_drum) -> idx

    track_counter = 0
    for pm_idx, pm in enumerate(pm_list):
        for inst_idx, inst in enumerate(pm.instruments):
            notes = inst.notes
            if not notes:
                continue

            pitches = np.array([n.pitch for n in notes], dtype=float)
            velocities = np.array([n.velocity for n in notes], dtype=float)
            durations = np.array([n.end - n.start for n in notes], dtype=float)

            mean_pitch = float(pitches.mean()) if len(pitches) else None
            mean_velocity = float(velocities.mean()) if len(velocities) else None
            total_duration = float(durations.sum()) if len(durations) else 0.0

            role = _classify_role(mean_pitch, inst.is_drum)

            track_id = (pm_idx, inst_idx, inst.is_drum)
            track_idx = track_counter
            track_id_map[track_id] = track_idx
            track_counter += 1

            label = inst.name or f"File {pm_idx+1} – Inst {inst_idx+1}"

            track_summaries.append(
                TrackSummary(
                    idx=track_idx,
                    label=label,
                    program=getattr(inst, "program", None),
                    is_drum=bool(inst.is_drum),
                    note_count=len(notes),
                    total_duration_sec=total_duration,
                    mean_pitch=mean_pitch,
                    mean_velocity=mean_velocity,
                    role=role,
                )
            )

    if not track_summaries:
        raise ValueError("No note data found in any MIDI input")

    # ---- Bar-level rollup ------------------------------------------------

    # bar_index -> BarSummary (we'll construct in a dict and normalise intensities later)
    bar_buckets: Dict[int, BarSummary] = {}

    def note_to_bar_index(note_start_time: float) -> int:
        beat = note_start_time / seconds_per_beat if seconds_per_beat > 0 else 0.0
        bar_f = beat / beats_per_bar if beats_per_bar > 0 else 0.0
        # Bars are 1-based for human sanity
        return int(bar_f) + 1

    for pm_idx, pm in enumerate(pm_list):
        for inst_idx, inst in enumerate(pm.instruments):
            notes = inst.notes
            if not notes:
                continue

            # Map back to our track idx and role
            track_id = (pm_idx, inst_idx, inst.is_drum)
            if track_id not in track_id_map:
                continue
            track_idx = track_id_map[track_id]
            track_summary = next(ts for ts in track_summaries if ts.idx == track_idx)
            role = track_summary.role
            track_label = track_summary.label

            for note in notes:
                bar_index = note_to_bar_index(note.start)
                if bar_index < 1:
                    bar_index = 1
                if bar_index > num_bars:
                    num_bars = bar_index  # extend if our rough bar estimate was too low

                if bar_index not in bar_buckets:
                    start_beat = (bar_index - 1) * beats_per_bar
                    end_beat = bar_index * beats_per_bar
                    bar_buckets[bar_index] = BarSummary(
                        index=bar_index,
                        start_beat=start_beat,
                        end_beat=end_beat,
                        total_notes=0,
                        intensity=0.0,
                        notes_by_role={},
                        notes_by_track={},
                    )

                bar = bar_buckets[bar_index]
                bar.total_notes += 1
                bar.notes_by_role[role] = bar.notes_by_role.get(role, 0) + 1
                bar.notes_by_track[track_label] = bar.notes_by_track.get(track_label, 0) + 1

    # Normalise intensities
    if bar_buckets:
        max_notes = max(b.total_notes for b in bar_buckets.values())
    else:
        max_notes = 1

    for b in bar_buckets.values():
        b.intensity = (b.total_notes / max_notes) if max_notes > 0 else 0.0

    # Sort bars by index to get a stable sequence
    bar_summaries: List[Dict] = [asdict(bar_buckets[i]) for i in sorted(bar_buckets.keys())]

    # ---- Role coverage ----------------------------------------------------

    role_coverage: Dict[str, float] = {}
    if bar_summaries:
        total_bar_count = len(bar_summaries)
        for role_name in {"sub_bass", "mid_bass", "drums/percussion", "chords/pads", "lead/melody", "fx/other"}:
            bars_with_role = sum(
                1 for b in bar_summaries if b["notes_by_role"].get(role_name, 0) > 0
            )
            role_coverage[role_name] = bars_with_role / total_bar_count

    # ---- Simple, opinionated hinting layer -------------------------------

    hints: List[str] = []

    # If there is a lot of sub bass but almost no mid-bass, suggest exactly what you're working on.
    if role_coverage.get("sub_bass", 0) > 0.4 and role_coverage.get("mid_bass", 0) < 0.2:
        hints.append(
            "Sub-bass is present in most bars but mid-bass is missing. "
            "Consider duplicating your sub MIDI one octave up, high-passing at ~150 Hz, "
            "and designing a talking mid-bass layer with syncopation that answers the drums."
        )

    # Drums without melodic/harmonic support in many bars.
    if role_coverage.get("drums/percussion", 0) > 0.6 and (
        role_coverage.get("chords/pads", 0) < 0.3 and role_coverage.get("lead/melody", 0) < 0.3
    ):
        hints.append(
            "Drums run through large sections without much harmonic content. "
            "Try adding sparse chords or atmospheric stabs in selected bars to glue sections together."
        )

    # Very empty bars around the drop.
    busy_bars = [b for b in bar_summaries if b["intensity"] > 0.6]
    if busy_bars:
        peak_bar_idx = max(busy_bars, key=lambda b: b["intensity"])["index"]
        # Look at a window around that
        pre_drop_bars = [b for b in bar_summaries if peak_bar_idx - 8 <= b["index"] < peak_bar_idx]
        if pre_drop_bars and all(b["intensity"] < 0.3 for b in pre_drop_bars):
            hints.append(
                f"Bars {peak_bar_idx-8}–{peak_bar_idx-1} are very empty compared to the drop. "
                "You can turn them into a tension-building pre-drop by automating filters, "
                "adding risers, and gradually increasing drum density."
            )

    result: Dict = {
        "schema": "midi_arrangement_analysis_v2",
        "bpm_estimate": float(bpm),
        "time_signature": {"numerator": ts_num, "denominator": ts_den},
        "beats_per_bar": beats_per_bar,
        "num_bars_estimate": num_bars,
        "tracks": [asdict(t) for t in track_summaries],
        "role_coverage": role_coverage,
        "bars": bar_summaries,
        "hints": hints,
    }

    return result
