#!/usr/bin/env python3
"""Core MIDI arrangement analysis logic for both CLI and API use.

This module is deliberately dependency-light and side-effect free, so it can be
used from FastAPI, a CLI, tests, or even a notebook. It expects PrettyMIDI
objects and returns plain dicts / lists that are JSON-serializable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np
import pretty_midi


# ---------- data models ----------


@dataclass
class NoteEvent:
    start: float
    end: float
    pitch: int
    velocity: int


@dataclass
class TrackSummary:
    name: str
    role: str  # "drums", "bass", "chords", "lead", "other"
    notes: List[NoteEvent] = field(default_factory=list)
    program: int = -1
    is_drum: bool = False


@dataclass
class BarActivity:
    bar_index: int  # 0-based
    start_time: float
    end_time: float
    note_counts: Dict[str, int] = field(default_factory=lambda: {
        "drums": 0,
        "bass": 0,
        "chords": 0,
        "lead": 0,
        "other": 0,
    })
    active_time: Dict[str, float] = field(default_factory=lambda: {
        "drums": 0.0,
        "bass": 0.0,
        "chords": 0.0,
        "lead": 0.0,
        "other": 0.0,
    })


# ---------- helpers ----------


def load_midi_as_tracks_from_pm(pm: pretty_midi.PrettyMIDI, label: str) -> List[TrackSummary]:
    """Convert a PrettyMIDI object into TrackSummary objects."""
    tracks: List[TrackSummary] = []

    for idx, inst in enumerate(pm.instruments):
        name = inst.name or f"{label}::track{idx}"
        ts = TrackSummary(
            name=name,
            role="other",  # filled later
            notes=[
                NoteEvent(
                    start=n.start,
                    end=n.end,
                    pitch=n.pitch,
                    velocity=n.velocity,
                )
                for n in inst.notes
            ],
            program=inst.program,
            is_drum=inst.is_drum,
        )
        tracks.append(ts)

    return tracks


def guess_role(ts: TrackSummary) -> str:
    """Heuristic role inference by register / duration / drum flag.

    This is intentionally simple and explainable – it won't be right 100% of the
    time, but it gives a good starting point for "drums / bass / chords / lead".
    """
    if ts.is_drum:
        return "drums"

    if not ts.notes:
        return "other"

    pitches = np.array([n.pitch for n in ts.notes], dtype=float)
    durations = np.array([n.end - n.start for n in ts.notes], dtype=float)

    pitch_mean = float(pitches.mean())
    pitch_min = float(pitches.min())
    pitch_max = float(pitches.max())
    dur_mean = float(durations.mean())

    # classify by register + duration
    if pitch_max <= 55:  # below ~G3
        return "bass"
    if pitch_min >= 72 and dur_mean < 0.4:
        return "lead"
    if dur_mean >= 0.5 and 50 <= pitch_mean <= 75:
        return "chords"

    return "other"


def collect_global_tempo_and_beats(pm_list: List[pretty_midi.PrettyMIDI]) -> Tuple[np.ndarray, float]:
    """Merge beat grids from all files, return unified beats and approx BPM.

    If no explicit beats are present, approximate a beat grid based on duration and
    any available tempo changes, defaulting to 140 BPM.
    """
    all_beats: List[np.ndarray] = []
    all_bpms: List[float] = []

    for pm in pm_list:
        beats = pm.get_beats()
        if beats.size > 0:
            all_beats.append(beats)

        tempos, _tempo_times = pm.get_tempo_changes()
        if len(tempos) > 0:
            all_bpms.extend(list(tempos))

    if all_beats:
        beats_concat = np.unique(np.concatenate(all_beats))
        beats_concat.sort()
        approx_bpm = float(np.median(all_bpms)) if all_bpms else 140.0
        return beats_concat, approx_bpm

    # Fallback: approximate beats using global duration and tempo
    if not pm_list:
        raise RuntimeError("No MIDI data supplied.")

    duration = max(pm.get_end_time() for pm in pm_list)
    approx_bpm = float(np.median(all_bpms)) if all_bpms else 140.0
    seconds_per_beat = 60.0 / approx_bpm
    num_beats = int(math.ceil(duration / seconds_per_beat)) + 1
    beats = np.array([i * seconds_per_beat for i in range(num_beats)], dtype=float)
    return beats, approx_bpm


def beats_to_bars(beats: np.ndarray, time_sig_numerator: int = 4):
    """Group beats into bars assuming simple N/4 meter (default 4/4)."""
    beats_per_bar = time_sig_numerator
    bars = []
    num_bars = math.ceil(len(beats) / beats_per_bar)

    for bar_idx in range(num_bars):
        start_idx = bar_idx * beats_per_bar
        end_idx = min((bar_idx + 1) * beats_per_bar, len(beats))

        start_time = float(beats[start_idx])
        if end_idx < len(beats):
            end_time = float(beats[end_idx])
        else:
            if len(beats) > 1:
                end_time = float(beats[-1] + (beats[-1] - beats[-2]))
            else:
                end_time = float(beats[-1] + 1.0)

        bars.append((bar_idx, start_time, end_time))

    return bars


def interval_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    return max(0.0, end - start)


def compute_bar_activities(tracks: List[TrackSummary], bars) -> List[BarActivity]:
    bar_objs: List[BarActivity] = [
        BarActivity(bar_index=idx, start_time=st, end_time=et)
        for idx, (_idx, st, et) in enumerate(bars)
    ]

    for ts in tracks:
        role = ts.role
        if not ts.notes:
            continue

        for note in ts.notes:
            for bar in bar_objs:
                overlap = interval_overlap(note.start, note.end, bar.start_time, bar.end_time)
                if overlap > 0.0:
                    bar.note_counts[role] = bar.note_counts.get(role, 0) + 1
                    bar.active_time[role] = bar.active_time.get(role, 0.0) + overlap

    return bar_objs


def summarize_role_coverage(bar_objs: List[BarActivity]) -> List[Dict]:
    roles = ["drums", "bass", "chords", "lead", "other"]
    num_bars = len(bar_objs)
    out: List[Dict] = []

    for role in roles:
        total_notes = sum(b.note_counts.get(role, 0) for b in bar_objs)
        active_bars = sum(1 for b in bar_objs if b.note_counts.get(role, 0) > 0)
        if total_notes == 0 and active_bars == 0:
            continue
        pct = 100.0 * active_bars / max(1, num_bars)
        out.append({
            "role": role,
            "total_notes": int(total_notes),
            "active_bars": int(active_bars),
            "active_pct": pct,
        })

    return out


def suggest_arrangement_changes(bar_objs: List[BarActivity]) -> Dict[str, List[int]]:
    """Simple heuristics to flag bars by role mix for arrangement surgery."""
    hollow_bars: List[int] = []
    full_bars: List[int] = []
    breakdown_bars: List[int] = []

    for bar in bar_objs:
        drums = bar.note_counts.get("drums", 0) > 0
        bass = bar.note_counts.get("bass", 0) > 0
        chords = bar.note_counts.get("chords", 0) > 0
        lead = bar.note_counts.get("lead", 0) > 0

        roles_on = sum([drums, bass, chords, lead])

        # Only drums + bass
        if drums and bass and not (chords or lead):
            hollow_bars.append(bar.bar_index + 1)

        # >= 3 roles: candidate peak moments
        if roles_on >= 3:
            full_bars.append(bar.bar_index + 1)

        # Very sparse: almost nothing happening
        if roles_on <= 1 and bar.note_counts.get("drums", 0) <= 1:
            breakdown_bars.append(bar.bar_index + 1)

    return {
        "hollow_bars": hollow_bars,
        "full_bars": full_bars,
        "breakdown_bars": breakdown_bars,
    }


def analyze_pretty_midis(pm_list: List[pretty_midi.PrettyMIDI], labels: List[str]) -> Dict:
    """Main entry point: analyze a list of PrettyMIDI objects into JSON-ish dict."""
    if len(pm_list) != len(labels):
        raise ValueError("pm_list and labels must be the same length")

    all_tracks: List[TrackSummary] = []
    for pm, label in zip(pm_list, labels):
        all_tracks.extend(load_midi_as_tracks_from_pm(pm, label))

    # classify roles
    for ts in all_tracks:
        ts.role = guess_role(ts)

    beats, bpm = collect_global_tempo_and_beats(pm_list)
    bars = beats_to_bars(beats, time_sig_numerator=4)
    bar_objs = compute_bar_activities(all_tracks, bars)

    # track summaries
    track_summaries: List[Dict] = []
    for ts in all_tracks:
        total_dur = float(sum(n.end - n.start for n in ts.notes))
        track_summaries.append({
            "name": ts.name,
            "role": ts.role,
            "note_count": len(ts.notes),
            "total_duration": total_dur,
        })

    # role coverage
    role_coverage = summarize_role_coverage(bar_objs)

    # bars
    bar_summaries: List[Dict] = []
    for bar in bar_objs:
        dur = bar.end_time - bar.start_time
        total_active = float(sum(bar.active_time.values()))
        intensity = (total_active / dur) if dur > 0 else 0.0
        intensity_scaled = min(10, int(round(intensity * 2)))

        bar_summaries.append({
            "index": bar.bar_index + 1,
            "start_time": bar.start_time,
            "end_time": bar.end_time,
            "note_counts": dict(bar.note_counts),
            "active_time": dict(bar.active_time),
            "intensity": intensity_scaled,
        })

    hints = suggest_arrangement_changes(bar_objs)

    result: Dict = {
        "schema": "midi_arrangement_analysis_v1",
        "bpm": float(bpm),
        "num_bars": len(bar_summaries),
        "tracks": track_summaries,
        "role_coverage": role_coverage,
        "bars": bar_summaries,
        "hints": hints,
    }

    return result
