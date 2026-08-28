/* =============================================================
   Cap-Color Tracking — frontend logic
   Talks to the FastAPI backend at the same origin (see api/*.py).
   ============================================================= */

const API = "http://127.0.0.1:8000";; // same-origin; set to e.g. "http://localhost:8000" if you
                 // serve this frontend folder separately (see README).

// ------------------------------------------------------------- OSD clock --
function tickClock() {
  const now = new Date();
  document.getElementById("osd-clock").textContent = now.toLocaleString("en-GB", {
    hour12: false,
  }).replace(",", "");
}
setInterval(tickClock, 1000);
tickClock();

function setSystemStatus(text, active) {
  const el = document.getElementById("osd-status");
  el.textContent = text;
  el.classList.toggle("is-active", !!active);
  document.getElementById("rec-dot").classList.toggle("is-live", !!active);
}

// ------------------------------------------------------------ tab logic --
const tabs = document.querySelectorAll(".cam-tab");
const panels = document.querySelectorAll(".panel");

tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    const mode = tab.dataset.mode;
    tabs.forEach((t) => {
      t.classList.toggle("is-active", t === tab);
      t.setAttribute("aria-selected", t === tab ? "true" : "false");
    });
    panels.forEach((p) => p.classList.toggle("is-hidden", p.dataset.panel !== mode));

    // Stopping the live/rtsp stream when navigating away keeps things simple
    // since the backend only supports one live session at a time.
    if (mode !== "live") stopLive(false);
    if (mode !== "rtsp") stopRtsp(false);
  });
});

// -------------------------------------------------------- manifest render --
const manifestTemplate = document.getElementById("manifest-template");

function renderManifest(container, persons) {
  container.innerHTML = "";
  const node = manifestTemplate.content.cloneNode(true);
  const rowsEl = node.querySelector("[data-rows]");
  const countEl = node.querySelector("[data-count]");
  countEl.textContent = persons.length;

  if (persons.length === 0) {
    rowsEl.innerHTML = `<tr class="manifest-empty-row"><td colspan="5">No persons detected yet.</td></tr>`;
  } else {
    rowsEl.innerHTML = persons
      .map((p) => {
        const swatchVar = `var(--swatch-${p.cap_color}, var(--swatch-unknown))`;
        const duration = formatDuration(p.duration_seconds);
        return `<tr>
          <td><span class="id-badge">${String(p.global_id).padStart(2, "0")}</span></td>
          <td><span class="color-chip"><span class="color-swatch" style="background:${swatchVar}"></span>${p.cap_color.replace("_", " ")}</span></td>
          <td>${p.first_seen}</td>
          <td>${p.last_seen}</td>
          <td>${duration}</td>
        </tr>`;
      })
      .join("");
  }
  container.appendChild(node);
}

function formatDuration(seconds) {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

// ---------------------------------------------------- color-count summary --
// Aggregates the same "persons" list already used for the manifest table
// into a per-cap-color headcount, e.g. "beige khaki: 6, white grey: 3".
// Computed entirely client-side - no extra backend call needed.
function renderColorSummary(container, persons) {
  const counts = {};
  persons.forEach((p) => {
    counts[p.cap_color] = (counts[p.cap_color] || 0) + 1;
  });

  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);

  if (entries.length === 0) {
    container.innerHTML = `<div class="summary-empty">No cap colors tallied yet.</div>`;
    return;
  }

  const chips = entries
    .map(([color, count]) => {
      const swatchVar = `var(--swatch-${color}, var(--swatch-unknown))`;
      return `<div class="summary-chip">
        <span class="color-swatch" style="background:${swatchVar}"></span>
        <span class="summary-chip-label">${color.replace("_", " ")}</span>
        <span class="summary-chip-count">${count}</span>
      </div>`;
    })
    .join("");

  container.innerHTML = `
    <div class="summary-head">CAP COLOR BREAKDOWN</div>
    <div class="summary-chips">${chips}</div>
  `;
}

// =============================================================== LIVE ====
const liveStartBtn = document.getElementById("live-start");
const liveStopBtn = document.getElementById("live-stop");
const liveImg = document.getElementById("live-img");
const livePlaceholder = document.getElementById("live-placeholder");
const liveManifestEl = document.querySelector('[data-manifest="live"]');
const liveSummaryEl = document.querySelector('[data-summary="live"]');
let livePollTimer = null;

async function startLive() {
  liveStartBtn.disabled = true;
  await fetch(`${API}/api/live/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source: "0" }),
  });
  liveImg.src = `${API}/api/live/stream?t=${Date.now()}`;
  livePlaceholder.classList.add("is-hidden");
  liveStopBtn.disabled = false;
  setSystemStatus("LIVE — CAM 01", true);
  document.querySelector('[data-dot="live"]').classList.add("is-live");
  livePollTimer = setInterval(pollLivePersons, 1500);
}

async function stopLive(notifyBackend = true) {
  if (notifyBackend) await fetch(`${API}/api/live/stop`, { method: "POST" }).catch(() => {});
  liveImg.removeAttribute("src");
  livePlaceholder.classList.remove("is-hidden");
  liveStartBtn.disabled = false;
  liveStopBtn.disabled = true;
  clearInterval(livePollTimer);
  document.querySelector('[data-dot="live"]').classList.remove("is-live");
  setSystemStatus("SYSTEM IDLE", false);
}

async function pollLivePersons() {
  try {
    const res = await fetch(`${API}/api/live/persons`);
    const data = await res.json();
    renderManifest(liveManifestEl, data.persons || []);
    renderColorSummary(liveSummaryEl, data.persons || []);
  } catch (e) { /* ignore transient poll errors */ }
}

liveStartBtn.addEventListener("click", startLive);
liveStopBtn.addEventListener("click", () => stopLive(true));

// =============================================================== RTSP ====
const rtspUrlInput = document.getElementById("rtsp-url");
const rtspConnectBtn = document.getElementById("rtsp-connect");
const rtspDisconnectBtn = document.getElementById("rtsp-disconnect");
const rtspImg = document.getElementById("rtsp-img");
const rtspPlaceholder = document.getElementById("rtsp-placeholder");
const rtspManifestEl = document.querySelector('[data-manifest="rtsp"]');
const rtspSummaryEl = document.querySelector('[data-summary="rtsp"]');
let rtspPollTimer = null;

async function startRtsp() {
  const url = rtspUrlInput.value.trim();
  if (!url) {
    rtspPlaceholder.textContent = "Enter a stream URL first.";
    return;
  }
  rtspConnectBtn.disabled = true;
  await fetch(`${API}/api/live/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source: url }),
  });
  rtspImg.src = `${API}/api/live/stream?t=${Date.now()}`;
  rtspPlaceholder.classList.add("is-hidden");
  rtspDisconnectBtn.disabled = false;
  setSystemStatus("LIVE — CAM 03 (RTSP)", true);
  document.querySelector('[data-dot="rtsp"]').classList.add("is-live");
  rtspPollTimer = setInterval(pollRtspPersons, 1500);
}

async function stopRtsp(notifyBackend = true) {
  if (notifyBackend) await fetch(`${API}/api/live/stop`, { method: "POST" }).catch(() => {});
  rtspImg.removeAttribute("src");
  rtspPlaceholder.classList.remove("is-hidden");
  rtspPlaceholder.textContent = "Not connected. Enter a stream URL and press “Connect”.";
  rtspConnectBtn.disabled = false;
  rtspDisconnectBtn.disabled = true;
  clearInterval(rtspPollTimer);
  document.querySelector('[data-dot="rtsp"]').classList.remove("is-live");
  setSystemStatus("SYSTEM IDLE", false);
}

async function pollRtspPersons() {
  try {
    const res = await fetch(`${API}/api/live/persons`);
    const data = await res.json();
    renderManifest(rtspManifestEl, data.persons || []);
    renderColorSummary(rtspSummaryEl, data.persons || []);
  } catch (e) { /* ignore */ }
}

rtspConnectBtn.addEventListener("click", startRtsp);
rtspDisconnectBtn.addEventListener("click", () => stopRtsp(true));

// ============================================================= BROWSE ====
const browseFileInput = document.getElementById("browse-file");
const browseFilenameEl = document.getElementById("browse-filename");
const browseUploadBtn = document.getElementById("browse-upload");
const browseDownloadBtn = document.getElementById("browse-download");
const browseProgressRow = document.getElementById("browse-progress-row");
const browseProgressFill = document.getElementById("browse-progress-fill");
const browseProgressText = document.getElementById("browse-progress-text");
const browseInputVideo = document.getElementById("browse-input-video");
const browseOutputVideo = document.getElementById("browse-output-video");
const browseInputPlaceholder = document.getElementById("browse-input-placeholder");
const browseOutputPlaceholder = document.getElementById("browse-output-placeholder");
const browseManifestEl = document.querySelector('[data-manifest="browse"]');
const browseSummaryEl = document.querySelector('[data-summary="browse"]');

let selectedFile = null;
let browsePollTimer = null;
let currentJobId = null;

browseFileInput.addEventListener("change", () => {
  selectedFile = browseFileInput.files[0] || null;
  browseFilenameEl.textContent = selectedFile ? selectedFile.name : "Choose video…";
  browseUploadBtn.disabled = !selectedFile;
});

browseUploadBtn.addEventListener("click", async () => {
  if (!selectedFile) return;

  browseUploadBtn.disabled = true;
  browseDownloadBtn.disabled = true;
  currentJobId = null;
  browseProgressRow.classList.remove("is-hidden");
  browseProgressFill.style.width = "0%";
  browseProgressText.textContent = "Uploading…";
  document.querySelector('[data-dot="browse"]').classList.remove("is-done");

  browseInputVideo.removeAttribute("src");
  browseOutputVideo.removeAttribute("src");
  browseInputPlaceholder.classList.remove("is-hidden");
  browseInputPlaceholder.textContent = "Preparing preview…";
  browseOutputPlaceholder.classList.remove("is-hidden");
  browseOutputPlaceholder.textContent = "Waiting for processing to finish…";
  renderManifest(browseManifestEl, []);
  renderColorSummary(browseSummaryEl, []);

  const form = new FormData();
  form.append("file", selectedFile);

  try {
    const res = await fetch(`${API}/api/videos/upload`, { method: "POST", body: form });
    if (!res.ok) throw new Error(`Upload failed (${res.status})`);
    const { job_id } = await res.json();
    currentJobId = job_id;

    // The backend transcodes the input into a browser-playable preview as
    // part of the upload request, so it's ready by the time we get here.
    browseInputVideo.src = `${API}/api/videos/${job_id}/file/input?t=${Date.now()}`;
    browseInputPlaceholder.classList.add("is-hidden");

    setSystemStatus("PROCESSING CLIP…", true);
    browsePollTimer = setInterval(() => pollJobStatus(job_id), 1200);
  } catch (err) {
    browseProgressText.textContent = `Error: ${err.message}`;
    browseUploadBtn.disabled = false;
  }
});

browseDownloadBtn.addEventListener("click", () => {
  if (!currentJobId) return;
  window.location.href = `${API}/api/videos/${currentJobId}/file/output/download`;
});

async function pollJobStatus(jobId) {
  try {
    const res = await fetch(`${API}/api/videos/${jobId}/status`);
    const data = await res.json();

    browseProgressFill.style.width = `${data.progress || 0}%`;
    browseProgressText.textContent = data.message || data.status;

    if (data.status === "completed") {
      clearInterval(browsePollTimer);
      setSystemStatus("SYSTEM IDLE", false);
      document.querySelector('[data-dot="browse"]').classList.add("is-done");
      browseUploadBtn.disabled = false;
      browseDownloadBtn.disabled = false;
      loadJobResult(jobId);
    } else if (data.status === "failed") {
      clearInterval(browsePollTimer);
      setSystemStatus("SYSTEM IDLE", false);
      browseProgressText.textContent = `Failed: ${data.message || "unknown error"}`;
      browseUploadBtn.disabled = false;
    }
  } catch (e) { /* ignore transient poll errors */ }
}

async function loadJobResult(jobId) {
  const res = await fetch(`${API}/api/videos/${jobId}/result`);
  const data = await res.json();

  if (data.output_video_url) {
    browseOutputVideo.src = `${API}${data.output_video_url}?t=${Date.now()}`;
    browseOutputPlaceholder.classList.add("is-hidden");
  }
  renderManifest(browseManifestEl, data.persons || []);
  renderColorSummary(browseSummaryEl, data.persons || []);
}

// ------------------------------------------------------------- init ------
renderManifest(liveManifestEl, []);
renderColorSummary(liveSummaryEl, []);
renderManifest(rtspManifestEl, []);
renderColorSummary(rtspSummaryEl, []);
renderManifest(browseManifestEl, []);
renderColorSummary(browseSummaryEl, []);
