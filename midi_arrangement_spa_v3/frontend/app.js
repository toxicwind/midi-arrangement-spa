const $ = (id) => document.getElementById(id);

const dropZone = $("drop-zone");
const fileInput = $("file-input");
const selectedFilesDiv = $("selected-files");
const analyzeBtn = $("analyze-btn");
const statusDiv = $("status");

const resultsSection = $("results-section");
const globalSummaryDiv = $("global-summary");
const tracksTable = $("tracks-table");
const rolesTable = $("roles-table");
const hintsContent = $("hints-content");
const barsTable = $("bars-table");

const filterHollow = $("filter-hollow");
const filterFull = $("filter-full");
const filterBreakdown = $("filter-breakdown");

const snippetBlock = $("snippet-block");
const copySnippetBtn = $("copy-snippet-btn");
const copyFeedback = $("copy-feedback");

let selectedFiles = [];

function setStatus(message, type = "") {
    statusDiv.textContent = message || "";
    statusDiv.className = "status" + (type ? " " + type : "");
}

function updateSelectedFilesList() {
    if (!selectedFiles.length) {
        selectedFilesDiv.textContent = "No files selected yet.";
        analyzeBtn.disabled = true;
        return;
    }

    selectedFilesDiv.innerHTML = selectedFiles
        .map((f) => `<span>${f.name}</span>`)
        .join("");
    analyzeBtn.disabled = false;
}

function handleFiles(files) {
    selectedFiles = Array.from(files);
    updateSelectedFilesList();
}

// Drag & drop wiring
dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("drag-over");
});

dropZone.addEventListener("dragleave", (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
});

dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
    if (e.dataTransfer.files && e.dataTransfer.files.length) {
        handleFiles(e.dataTransfer.files);
    }
});

fileInput.addEventListener("change", (e) => {
    if (e.target.files) {
        handleFiles(e.target.files);
    }
});

analyzeBtn.addEventListener("click", async () => {
    if (!selectedFiles.length) {
        setStatus("Select at least one MIDI file.", "error");
        return;
    }

    setStatus("Analyzing…", "");
    analyzeBtn.disabled = true;

    try {
        const formData = new FormData();
        for (const f of selectedFiles) {
            formData.append("files", f, f.name);
        }

        const res = await fetch("/analyze", {
            method: "POST",
            body: formData,
        });

        if (!res.ok) {
            const errJson = await res.json().catch(() => ({}));
            const message = errJson.error || `Request failed with status ${res.status}`;
            setStatus(message, "error");
            analyzeBtn.disabled = false;
            return;
        }

        const data = await res.json();
        renderResults(data);
        setStatus("Analysis complete.", "success");
        analyzeBtn.disabled = false;
    } catch (err) {
        console.error(err);
        setStatus("Analysis error: " + err, "error");
        analyzeBtn.disabled = false;
    }
});

function renderResults(data) {
    resultsSection.classList.remove("hidden");

    // Global summary
    const bpm = data.bpm ?? 0;
    const numBars = data.num_bars ?? 0;
    globalSummaryDiv.innerHTML = `
        <p>
            <strong>Estimated tempo:</strong> ${bpm.toFixed(1)} BPM ·
            <strong>Bars:</strong> ${numBars}
        </p>
    `;

    // Tracks table
    if (Array.isArray(data.tracks) && data.tracks.length) {
        let html = "<thead><tr><th>Name</th><th>Role</th><th>Notes</th><th>Total duration (s)</th></tr></thead><tbody>";
        for (const t of data.tracks) {
            html += `<tr>
                <td>${t.name}</td>
                <td>${t.role}</td>
                <td>${t.note_count}</td>
                <td>${t.total_duration.toFixed(2)}</td>
            </tr>`;
        }
        html += "</tbody>";
        tracksTable.innerHTML = html;
    } else {
        tracksTable.innerHTML = "<tbody><tr><td>No tracks detected.</td></tr></tbody>";
    }

    // Role coverage table
    if (Array.isArray(data.role_coverage) && data.role_coverage.length) {
        let html = "<thead><tr><th>Role</th><th>Total notes</th><th>Active bars</th><th>Coverage (%)</th></tr></thead><tbody>";
        for (const r of data.role_coverage) {
            html += `<tr>
                <td>${r.role}</td>
                <td>${r.total_notes}</td>
                <td>${r.active_bars}</td>
                <td>${r.active_pct.toFixed(1)}</td>
            </tr>`;
        }
        html += "</tbody>";
        rolesTable.innerHTML = html;
    } else {
        rolesTable.innerHTML = "<tbody><tr><td>No role activity.</td></tr></tbody>";
    }

    // Hints
    renderHints(data.hints || {});

    // Bars table
    renderBarsTable(data.bars || [], data.hints || {});

    filterHollow.onchange = () => renderBarsTable(data.bars || [], data.hints || {});
    filterFull.onchange = () => renderBarsTable(data.bars || [], data.hints || {});
    filterBreakdown.onchange = () => renderBarsTable(data.bars || [], data.hints || {});

    // LLM snippet
    renderSnippet(data);
}

function renderHints(hints) {
    const hollow = hints.hollow_bars || [];
    const full = hints.full_bars || [];
    const breakdown = hints.breakdown_bars || [];

    let html = "";

    if (hollow.length) {
        html += `<p><span class="badge badge-hollow">Hollow</span> Bars where only drums + bass are active: ${hollow.join(
            ", "
        )}.<br><small>Prime spots to add mid‑bass body, chords, or a hook.</small></p>`;
    }

    if (full.length) {
        html += `<p><span class="badge badge-full">Full</span> Bars with three or more roles active: ${full.join(
            ", "
        )}.<br><small>Good candidates for drops / peaks. Consider contrasting neighbouring bars.</small></p>`;
    }

    if (breakdown.length) {
        html += `<p><span class="badge badge-breakdown">Breakdown</span> Very sparse bars: ${breakdown.join(
            ", "
        )}.<br><small>Either embrace as breakdowns, or fill slightly if they feel accidental.</small></p>`;
    }

    if (!html) {
        html = "<p>No obvious hollow / full / breakdown flags — activity is relatively uniform.</p>";
    }

    hintsContent.innerHTML = html;
}

function renderBarsTable(bars, hints) {
    if (!Array.isArray(bars) || !bars.length) {
        barsTable.innerHTML = "<tbody><tr><td>No bar data.</td></tr></tbody>";
        return;
    }

    const hollowSet = new Set(hints.hollow_bars || []);
    const fullSet = new Set(hints.full_bars || []);
    const breakdownSet = new Set(hints.breakdown_bars || []);

    const showHollow = filterHollow.checked;
    const showFull = filterFull.checked;
    const showBreakdown = filterBreakdown.checked;

    let html = "<thead><tr>";
    html += "<th>Bar</th><th>D</th><th>B</th><th>C</th><th>L</th><th>Intensity</th>";
    html += "</tr></thead><tbody>";

    for (const bar of bars) {
        const idx = bar.index;
        const nc = bar.note_counts || {};
        const d = nc.drums > 0 ? "#" : ".";
        const b = nc.bass > 0 ? "#" : ".";
        const c = nc.chords > 0 ? "#" : ".";
        const l = nc.lead > 0 ? "#" : ".";
        const intensity = bar.intensity ?? 0;

        let rowClass = "";

        if (showHollow && hollowSet.has(idx)) {
            rowClass = "bar-row-hollow";
        }
        if (showFull && fullSet.has(idx)) {
            rowClass = rowClass ? rowClass + " bar-row-full" : "bar-row-full";
        }
        if (showBreakdown && breakdownSet.has(idx)) {
            rowClass = rowClass ? rowClass + " bar-row-breakdown" : "bar-row-breakdown";
        }

        html += `<tr class="${rowClass}">
            <td>${idx}</td>
            <td>${d}</td>
            <td>${b}</td>
            <td>${c}</td>
            <td>${l}</td>
            <td>${intensity}</td>
        </tr>`;
    }

    html += "</tbody>";
    barsTable.innerHTML = html;
}

function renderSnippet(rawData) {
    const snippetObj = {
        schema: rawData.schema || "midi_arrangement_analysis_v1",
        bpm: rawData.bpm,
        num_bars: rawData.num_bars,
        tracks: rawData.tracks,
        role_coverage: rawData.role_coverage,
        hints: rawData.hints,
        bars: rawData.bars,
    };

    const jsonString = JSON.stringify(snippetObj, null, 2);
    const fenced = "```json\n" + jsonString + "\n```";

    // Show in UI
    if (snippetBlock) {
        snippetBlock.textContent = fenced;
    }

    if (copySnippetBtn) {
        copySnippetBtn.onclick = async () => {
            try {
                if (navigator.clipboard && navigator.clipboard.writeText) {
                    await navigator.clipboard.writeText(fenced);
                } else {
                    // Fallback: create a temporary textarea
                    const ta = document.createElement("textarea");
                    ta.value = fenced;
                    document.body.appendChild(ta);
                    ta.select();
                    document.execCommand("copy");
                    document.body.removeChild(ta);
                }
                showCopyFeedback("Snippet copied.", true);
            } catch (err) {
                console.error("Copy failed", err);
                showCopyFeedback("Copy failed. You can still select + copy manually.", false);
            }
        };
    }
}

function showCopyFeedback(message, ok) {
    if (!copyFeedback) return;
    copyFeedback.textContent = message;
    copyFeedback.className = "copy-feedback " + (ok ? "ok" : "err");
    // Clear after a few seconds
    setTimeout(() => {
        copyFeedback.textContent = "";
        copyFeedback.className = "copy-feedback";
    }, 3000);
}
