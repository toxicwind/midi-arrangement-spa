const fileInput = document.getElementById("midiFiles");
const analyzeBtn = document.getElementById("analyzeBtn");
const statusEl = document.getElementById("status");

const summarySection = document.getElementById("summary-section");
const tracksSection = document.getElementById("tracks-section");
const barsSection = document.getElementById("bars-section");
const snippetSection = document.getElementById("snippet-section");

const summaryDiv = document.getElementById("summary");
const tracksTable = document.getElementById("tracksTable");
const barsTable = document.getElementById("barsTable");
const snippetCode = document.getElementById("snippetCode");
const copySnippetBtn = document.getElementById("copySnippetBtn");
const copyStatus = document.getElementById("copyStatus");

let latestSnippetJson = null;

analyzeBtn.addEventListener("click", async () => {
    const files = fileInput.files;
    if (!files || !files.length) {
        statusEl.textContent = "Select at least one MIDI file.";
        return;
    }

    const formData = new FormData();
    for (const f of files) {
        formData.append("files", f);
    }

    statusEl.textContent = "Uploading and analyzing…";

    try {
        const resp = await fetch("/analyze", {
            method: "POST",
            body: formData,
        });

        if (!resp.ok) {
            const errPayload = await resp.json().catch(() => ({}));
            const msg = errPayload.error || `Server error: HTTP ${resp.status}`;
            statusEl.textContent = msg;
            return;
        }

        const data = await resp.json();
        statusEl.textContent = "Analysis complete.";
        renderResults(data);
    } catch (err) {
        console.error(err);
        statusEl.textContent = "Network or server error during analysis.";
    }
});

function renderResults(data) {
    if (!data || !Array.isArray(data.tracks)) {
        summarySection.classList.add("hidden");
        tracksSection.classList.add("hidden");
        barsSection.classList.add("hidden");
        snippetSection.classList.add("hidden");
        statusEl.textContent = "Unexpected response structure.";
        return;
    }

    // --- Summary ---
    summarySection.classList.remove("hidden");
    const bpm = data.bpm_estimate ?? null;
    const ts = data.time_signature ?? {};
    const numBars = data.num_bars_estimate ?? (data.bars?.length ?? null);

    let html = "<ul>";
    if (bpm) {
        html += `<li><strong>Tempo estimate:</strong> ${bpm.toFixed(2)} BPM</li>`;
    }
    if (ts.numerator && ts.denominator) {
        html += `<li><strong>Time signature:</strong> ${ts.numerator}/${ts.denominator}</li>`;
    }
    if (numBars) {
        html += `<li><strong>Approx. bars with content:</strong> ${numBars}</li>`;
    }
    if (data.hints && data.hints.length) {
        html += "<li><strong>Hints:</strong><ul>";
        for (const h of data.hints) {
            html += `<li>${h}</li>`;
        }
        html += "</ul></li>";
    }
    html += "</ul>";
    summaryDiv.innerHTML = html;

    // --- Tracks table ---
    tracksSection.classList.remove("hidden");
    const tracks = data.tracks || [];
    let tHtml = "<thead><tr><th>ID</th><th>Name</th><th>Role</th><th>Notes</th><th>Total dur (s)</th><th>Mean pitch</th></tr></thead><tbody>";
    for (const t of tracks) {
        tHtml += `<tr>
            <td>${t.idx}</td>
            <td>${escapeHtml(t.label)}</td>
            <td>${escapeHtml(t.role)}</td>
            <td>${t.note_count}</td>
            <td>${t.total_duration_sec.toFixed(2)}</td>
            <td>${t.mean_pitch != null ? t.mean_pitch.toFixed(1) : "–"}</td>
        </tr>`;
    }
    tHtml += "</tbody>";
    tracksTable.innerHTML = tHtml;

    // --- Bars table (cap to first 64 for UX) ---
    barsSection.classList.remove("hidden");
    const bars = (data.bars || []).slice(0, 64);
    let bHtml = "<thead><tr><th>#</th><th>Total notes</th><th>Intensity</th><th>Roles present</th></tr></thead><tbody>";
    for (const bar of bars) {
        const rolesPresent = Object.entries(bar.notes_by_role || {})
            .filter(([, count]) => count > 0)
            .map(([role]) => role)
            .join(", ");
        bHtml += `<tr>
            <td>${bar.index}</td>
            <td>${bar.total_notes}</td>
            <td>${bar.intensity.toFixed(2)}</td>
            <td>${escapeHtml(rolesPresent)}</td>
        </tr>`;
    }
    bHtml += "</tbody>";
    barsTable.innerHTML = bHtml;

    // --- LLM snippet ---
    snippetSection.classList.remove("hidden");

    const snippet = {
        schema: data.schema,
        bpm_estimate: data.bpm_estimate,
        time_signature: data.time_signature,
        beats_per_bar: data.beats_per_bar,
        tracks: data.tracks.map((t) => ({
            idx: t.idx,
            label: t.label,
            role: t.role,
            note_count: t.note_count,
            total_duration_sec: t.total_duration_sec,
        })),
        bars: (data.bars || []).map((b) => ({
            index: b.index,
            total_notes: b.total_notes,
            intensity: b.intensity,
            notes_by_role: b.notes_by_role,
        })),
        role_coverage: data.role_coverage,
        hints: data.hints,
    };

    latestSnippetJson = JSON.stringify(snippet, null, 2);
    snippetCode.textContent = latestSnippetJson;
    copyStatus.textContent = "";
}

copySnippetBtn.addEventListener("click", async () => {
    if (!latestSnippetJson) {
        copyStatus.textContent = "No snippet to copy yet.";
        return;
    }
    try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(latestSnippetJson);
            copyStatus.textContent = "Copied JSON to clipboard.";
        } else {
            // Fallback: create a temporary textarea
            const ta = document.createElement("textarea");
            ta.value = latestSnippetJson;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand("copy");
            document.body.removeChild(ta);
            copyStatus.textContent = "Copied JSON to clipboard (fallback).";
        }
    } catch (err) {
        console.error("Clipboard error", err);
        copyStatus.textContent = "Clipboard API rejected the copy request. Select and copy manually.";
    }
});

function escapeHtml(str) {
    if (typeof str !== "string") return str;
    return str
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}
