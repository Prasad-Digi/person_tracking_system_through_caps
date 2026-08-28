# Cap-Color Person Tracking System

Detects people in CCTV/camera footage, classifies the color of their cap,
tracks them frame-to-frame with a **persistent ID**, and re-assigns the
**same ID** if they leave the frame and come back. Includes a full web UI
with three modes: **Live Camera**, **Browse Video** (upload a clip), and
**RTSP / IP Camera**.

Everything in this project has been run and tested end-to-end (not just
written) — upload→process→result, live MJPEG streaming, and the unit
tests all pass against real footage.

```
person_tracking_system/
├── backend/     ← FastAPI + OpenCV + YOLOv8 (see backend/README notes below)
└── frontend/    ← plain HTML/CSS/JS control-room style UI (served by the backend)
```

The backend serves the frontend itself (static files), so **you only run
one server** — no separate frontend dev server needed.

---

## 1. Prerequisites

- **Python 3.11 or newer**
- **[uv](https://docs.astral.sh/uv/)** — fast Python package/venv manager.
  Install it once if you don't have it:
  ```powershell
  # Windows (PowerShell)
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
  ```bash
  # macOS / Linux
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
  Restart your terminal / VS Code afterwards so `uv` is on PATH.
- A webcam if you want to test **Live Camera** mode (optional — Browse
  Video and RTSP modes don't need one).

You do **not** need Roboflow, a GPU, or any training data to run this.
See the "Do I need to train anything?" section at the bottom.

---

## 2. One-time setup (VS Code terminal, from the project root)

Open the `person_tracking_system` folder in VS Code, open a terminal
(``Ctrl+` ``), and run:

```bash
cd backend
uv venv --python 3.11
```

Windows:
```powershell
.venv\Scripts\activate
```
macOS / Linux:
```bash
source .venv/bin/activate
```

Install dependencies (reads `pyproject.toml`):
```bash
uv sync
```

That's it — `uv sync` creates/updates `.venv` and installs everything
pinned in `pyproject.toml` (FastAPI, OpenCV, Ultralytics/YOLOv8, etc).

> If you'd rather use plain `pip` instead of `uv`, `backend/requirements.txt`
> mirrors the same pinned versions:
> ```bash
> python -m venv .venv
> source .venv/bin/activate        # or .venv\Scripts\activate on Windows
> pip install -r requirements.txt
> ```

In VS Code, select the new interpreter: **Command Palette → "Python: Select
Interpreter" → `.venv` (person_tracking_system/backend)**.

---

## 3. Run it

From the `backend/` folder, with the venv active:

```bash
uv run uvicorn app.main:app --reload --port 8000
```

(or, without `uv run`, just `uvicorn app.main:app --reload --port 8000`
once the venv is activated)

Then open **http://localhost:8000** in your browser. That's the whole
app — frontend and backend on one URL.

The very first time you either upload a video or start the live camera,
it will auto-download the YOLOv8-nano weights (~6MB) into `backend/weights/`.
That needs an internet connection once; after that it's fully offline.

---

## 4. Using the app

### Browse Video
1. Click the **Browse Video** tab.
2. Click "Choose video…", pick a clip (`.mp4`, `.mov`, `.avi`, `.mkv`, `.webm`).
3. Click "Upload & process". A progress bar tracks frame-by-frame progress.
4. When done, the **original clip** and the **annotated output** play
   side by side, and the manifest table below lists every detected person
   (ID, cap color, first seen, last seen, time spent).

### Live Camera
1. Click the **Live Camera** tab, then "Start camera" — this opens your
   laptop's default webcam (device index 0) on the backend and streams
   the annotated feed to the browser live (MJPEG).
2. The manifest table below updates every ~1.5s with currently/recently
   tracked people.
3. Click "Stop" when done.

### RTSP / IP Camera
1. Click the **RTSP / IP Camera** tab.
2. Enter a stream URL, e.g. `rtsp://user:pass@192.168.1.20:554/stream1`
   (works with most CCTV/NVR RTSP outputs, or any URL OpenCV can open).
3. Click "Connect". Same live annotated feed + manifest as the webcam mode.

> Note: the backend supports **one live/RTSP session at a time** (matches
> "one laptop, one CCTV feed" for this project's scope). Switching tabs
> or starting a new source automatically stops the previous one.

---

## 5. Marking the mirror/reflection exclusion zone

Your camera is fixed, so the reflective glass/steel panel is always in the
same screen location. Mark it once so it's never mistaken for a person:

```bash
cd backend
uv run python tools/draw_roi.py --video uploads/inputs/<some_uploaded_clip>.mp4
```

Click points around the reflective region in the popup window, press `s`
to save — it writes straight into `backend/config/config.yaml`. Re-run the
server (or it'll pick it up on next process/live-start) to apply it.

---

## 6. Configuration

Everything tunable lives in `backend/config/config.yaml`:
- `detection` — model path/confidence/device/image size
- `video_processing` — resize width & frame-skip for uploaded clips (CPU speed)
- `live` — resize width, JPEG quality, frame-skip for the live feed
- `roi.exclude_zones` — reflection/mirror exclusion polygons
- `cap_colors` — HSV ranges per named cap color (add your own colors here)
- `reid` — similarity threshold / gallery TTL / grace-frames for re-entry matching

If your CPU is slow, lower `resize_width` (e.g. 640) and/or raise
`process_every_n_frames` / `detect_every_n_frames`.

---

## 7. Running tests

```bash
cd backend
uv run pytest tests/ -v
```

These are fast, offline unit tests for the cap-color classifier logic (no
video or model download required).

---

## 8. Do I need to train anything / use Roboflow?

**No, not to get started.**
- **Person detection** uses YOLOv8-nano pretrained on COCO, which already
  includes the "person" class — zero training required.
- **Cap color** is plain HSV color-range classification on a crop of the
  person's head — zero training data required.

**Optional, later, only if accuracy isn't good enough for your site:**
- Train a dedicated "cap" object detector in Roboflow (label ~150-300
  images, export YOLO format, train on Roboflow's/Colab's free GPU — not
  your laptop), then point `detection.model` in `config.yaml` at the
  resulting weights file. Useful if people bend/turn a lot and the
  head-crop heuristic starts missing.
- Swap the HSV-histogram Re-ID feature for a small pretrained embedding
  model (e.g. OSNet-x0.25 via `torchreid`) for more robust re-entry
  matching under lighting changes.

---

## 9. Folder structure

```
person_tracking_system/
├── README.md                          ← you are here
├── .gitignore
├── backend/
│   ├── pyproject.toml                 ← Python >=3.11, all deps pinned, uv-ready
│   ├── requirements.txt               ← same deps, for plain pip
│   ├── .python-version                ← 3.11
│   ├── .gitignore
│   ├── config/
│   │   └── config.yaml                ← all tunables: ROI, colors, thresholds, paths
│   ├── weights/                       ← yolov8n.pt auto-downloads here
│   ├── uploads/
│   │   ├── inputs/                    ← uploaded clips land here
│   │   └── outputs/                   ← annotated output clips land here
│   ├── events.db                      ← SQLite (auto-created on first run)
│   ├── app/
│   │   ├── main.py                    ← FastAPI app, mounts API + serves frontend
│   │   ├── api/
│   │   │   ├── video_routes.py        ← upload / status / result / file endpoints
│   │   │   └── live_routes.py         ← start / stop / status / persons / MJPEG stream
│   │   ├── config/
│   │   │   └── settings.py            ← loads config.yaml, resolves absolute paths
│   │   ├── database/
│   │   │   └── db.py                  ← SQLite schema + helpers (jobs, person_events)
│   │   ├── models/
│   │   │   └── schemas.py             ← Pydantic request/response models
│   │   └── services/
│   │       ├── detector.py            ← YOLOv8 + ByteTrack wrapper
│   │       ├── color_classifier.py    ← HSV cap-color classification
│   │       ├── roi_utils.py           ← exclusion-zone polygon filtering
│   │       ├── reid_manager.py        ← persistent ID / re-entry matching
│   │       ├── cv_utils.py            ← feature extraction, drawing helpers
│   │       ├── pipeline.py            ← ties the above into one per-frame call
│   │       ├── video_processor.py     ← uploaded-video background job runner
│   │       └── live_processor.py      ← webcam/RTSP background thread + MJPEG
│   ├── tools/
│   │   └── draw_roi.py                ← interactive tool to mark the mirror/glass zone
│   └── tests/
│       └── test_color_classifier.py
└── frontend/
    ├── index.html                     ← 3-tab UI: Live / Browse / RTSP
    ├── css/style.css                  ← control-room / CCTV-OSD visual theme
    └── js/app.js                      ← tab logic, upload flow, polling, MJPEG wiring
```

---

## 10. Quick command reference

```bash
# one-time setup
cd person_tracking_system/backend
uv venv --python 3.11
source .venv/bin/activate      # Windows: .venv\Scripts\activate
uv sync

# run the app (frontend + backend, one URL)
uv run uvicorn app.main:app --reload --port 8000
# -> open http://localhost:8000

# run tests
uv run pytest tests/ -v

# mark the mirror/reflection zone
uv run python tools/draw_roi.py --video uploads/inputs/<clip>.mp4
```
