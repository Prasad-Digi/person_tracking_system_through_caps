"""
Live camera (webcam index) or RTSP/IP-camera URL processing.

Runs the same TrackingPipeline in a background thread, continuously
updating:
  - the latest annotated JPEG frame (for MJPEG streaming to the browser)
  - a live "persons" table (global_id -> first_seen/last_seen/duration),
    kept in memory only (not persisted - it's a real-time view).

This is intentionally a module-level singleton: one live session at a time,
which matches "one CCTV feed on one laptop" for this project's scope.
"""
from __future__ import annotations

import datetime
import threading
import time
from typing import Optional

import cv2

from app.config.settings import get_config
from app.services.pipeline import TrackingPipeline


class LiveSession:
    def __init__(self):
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self._latest_jpeg: Optional[bytes] = None
        self._running = False
        self._source: Optional[str] = None
        self._message: Optional[str] = None
        # global_id -> {"cap_color", "first_seen": datetime, "last_seen": datetime}
        self._persons: dict[int, dict] = {}

    # ------------------------------------------------------------ public --
    def start(self, source: str) -> None:
        with self._lock:
            if self._running:
                self.stop()
            self._stop_flag.clear()
            self._persons = {}
            self._source = source
            self._message = "starting"
            self._thread = threading.Thread(target=self._run, args=(source,), daemon=True)
            self._running = True
            self._thread.start()

    def stop(self) -> None:
        self._stop_flag.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        with self._lock:
            self._running = False
            self._thread = None
            self._latest_jpeg = None
            self._message = "stopped"

    def status(self) -> dict:
        with self._lock:
            return {"running": self._running, "source": self._source, "message": self._message}

    def persons(self) -> list[dict]:
        with self._lock:
            now = datetime.datetime.now()
            out = []
            for gid, p in sorted(self._persons.items()):
                duration = (p["last_seen"] - p["first_seen"]).total_seconds()
                out.append({
                    "global_id": gid,
                    "cap_color": p["cap_color"],
                    "first_seen": p["first_seen"].strftime("%H:%M:%S"),
                    "last_seen": p["last_seen"].strftime("%H:%M:%S"),
                    "duration_seconds": round(duration, 1),
                })
            return out

    def latest_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._latest_jpeg

    # ----------------------------------------------------------- worker --
    def _run(self, source: str) -> None:
        cfg = get_config()
        live_cfg = cfg.get("live", {})
        resize_width = live_cfg.get("resize_width", 720)
        jpeg_quality = live_cfg.get("jpeg_quality", 75)
        detect_every_n = max(1, live_cfg.get("detect_every_n_frames", 2))

        cam_source = 0 if source in ("0", 0, "", None) else source
        cap = cv2.VideoCapture(cam_source)
        if not cap.isOpened():
            with self._lock:
                self._message = f"Could not open source: {source}"
                self._running = False
            return

        pipeline = TrackingPipeline(cfg)
        with self._lock:
            self._message = "live"

        frame_index = 0
        while not self._stop_flag.is_set():
            ok, frame = cap.read()
            if not ok:
                with self._lock:
                    self._message = "stream ended or lost connection"
                break

            h, w = frame.shape[:2]
            if resize_width and w > resize_width:
                scale = resize_width / float(w)
                frame = cv2.resize(frame, (int(w * scale), int(h * scale)))

            if frame_index % detect_every_n == 0:
                results, _newly_lost = pipeline.process_frame(frame, frame_index, roi_scale=1.0, draw=True)
                pipeline.draw_roi(frame)
                self._update_persons(results)

            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
            if ok:
                with self._lock:
                    self._latest_jpeg = buf.tobytes()

            frame_index += 1
            time.sleep(0.01)  # yield, avoid pegging a CPU core at 100%

        cap.release()
        with self._lock:
            self._running = False

    def _update_persons(self, results) -> None:
        now = datetime.datetime.now()
        with self._lock:
            for r in results:
                if r.global_id not in self._persons:
                    self._persons[r.global_id] = {
                        "cap_color": r.cap_color, "first_seen": now, "last_seen": now,
                    }
                else:
                    self._persons[r.global_id]["last_seen"] = now
                    if r.cap_color != "unknown":
                        self._persons[r.global_id]["cap_color"] = r.cap_color


# Module-level singleton - one live session at a time.
live_session = LiveSession()


def mjpeg_generator():
    boundary = b"--frame"
    while True:
        jpeg = live_session.latest_jpeg()
        if jpeg is not None:
            yield (
                boundary + b"\r\n"
                b"Content-Type: image/jpeg\r\n"
                b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                + jpeg + b"\r\n"
            )
        time.sleep(0.04)  # ~25fps cap on how often the browser is pushed a frame
        if not live_session.status()["running"]:
            break
