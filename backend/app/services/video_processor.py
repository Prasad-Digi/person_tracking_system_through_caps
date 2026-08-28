"""
Processes one uploaded video end-to-end: runs TrackingPipeline over every
frame, writes an annotated output video, transcodes it to a browser-safe
H.264 mp4 (see ffmpeg_utils.py - OpenCV's own writer can't produce H.264),
and computes a per-person timing summary saved to SQLite.

Designed to be called from a FastAPI BackgroundTask, so it updates job
progress in the database as it goes (the frontend polls /status).
"""
from __future__ import annotations

import datetime
import os
import time
from collections import defaultdict

import cv2

from app.config.settings import get_config
from app.database import db
from app.services.ffmpeg_utils import FFmpegNotFoundError, transcode_to_browser_mp4
from app.services.pipeline import TrackingPipeline

_pipeline_cache: TrackingPipeline | None = None


def _get_pipeline() -> TrackingPipeline:
    # One shared model instance (loading YOLO weights is the slow part) -
    # NOTE: this means concurrent jobs would share ReID state, which is
    # fine for a single-user local tool but not for real multi-tenant use.
    global _pipeline_cache
    cfg = get_config()
    if _pipeline_cache is None:
        _pipeline_cache = TrackingPipeline(cfg)
    else:
        # Fresh tracker state per job, using the same tuned config.
        _pipeline_cache.reid.__init__(
            similarity_threshold=cfg["reid"]["similarity_threshold"],
            gallery_ttl_seconds=cfg["reid"]["gallery_ttl_minutes"] * 60.0,
            lost_track_grace_frames=cfg["reid"]["lost_track_grace_frames"],
        )
    return _pipeline_cache


def _resize_keep_aspect(frame, target_width: int):
    if not target_width:
        return frame, 1.0
    h, w = frame.shape[:2]
    if w <= target_width:
        return frame, 1.0
    scale = target_width / float(w)
    return cv2.resize(frame, (target_width, int(h * scale))), scale


def process_video_job(job_id: str, input_path: str, output_path: str) -> None:
    cfg = get_config()
    vcfg = cfg["video_processing"]
    raw_output_path = output_path + ".raw.mp4"

    try:
        db.update_job(job_id, status="processing", progress=0.0, message="Starting")

        cap = cv2.VideoCapture(input_path)
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video: {input_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        resize_width = vcfg.get("resize_width", 0)
        if resize_width and src_w > resize_width:
            scale0 = resize_width / float(src_w)
            out_w, out_h = int(src_w * scale0), int(src_h * scale0)
        else:
            out_w, out_h = src_w, src_h

        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(raw_output_path, fourcc, fps, (out_w, out_h))

        pipeline = _get_pipeline()
        process_every_n = max(1, vcfg.get("process_every_n_frames", 1))

        # global_id -> {"cap_color": str, "first_frame": int, "last_frame": int}
        timeline: dict[int, dict] = defaultdict(lambda: {"cap_color": "unknown", "first_frame": None, "last_frame": None})

        frame_index = 0
        t_start = time.time()

        while True:
            ok, frame = cap.read()
            if not ok:
                break

            proc_frame, scale = _resize_keep_aspect(frame, resize_width)

            if frame_index % process_every_n == 0:
                results, _newly_lost = pipeline.process_frame(proc_frame, frame_index, roi_scale=scale, draw=True)
                pipeline.draw_roi(proc_frame)

                for r in results:
                    entry = timeline[r.global_id]
                    if entry["first_frame"] is None:
                        entry["first_frame"] = frame_index
                    entry["last_frame"] = frame_index
                    if r.cap_color != "unknown":
                        entry["cap_color"] = r.cap_color

            writer.write(proc_frame)
            frame_index += 1

            if total_frames and frame_index % 10 == 0:
                # Reserve the top ~10% of the progress bar for the encoding
                # step that happens after the frame loop finishes.
                progress = min(90.0, 90.0 * frame_index / total_frames)
                db.update_job(job_id, progress=progress, message=f"Processed {frame_index}/{total_frames} frames")

        cap.release()
        writer.release()

        # --- Transcode to a browser-playable H.264 mp4 -------------------
        db.update_job(job_id, progress=92.0, message="Encoding output video for browser playback...")
        encode_note = ""
        try:
            transcode_to_browser_mp4(raw_output_path, output_path)
            os.remove(raw_output_path)
        except FFmpegNotFoundError:
            # Fall back to serving the raw (mp4v) file so processing still
            # "succeeds" - it just won't preview in-browser, only download.
            os.replace(raw_output_path, output_path)
            encode_note = " | NOTE: ffmpeg not found on PATH - output saved but may not preview in-browser (still downloadable)."
        except RuntimeError as exc:
            os.replace(raw_output_path, output_path)
            encode_note = f" | NOTE: video encoding step failed ({exc}); output saved but may not preview in-browser."

        # Build the per-person timing summary from frame indices + fps.
        video_start = datetime.datetime.now() - datetime.timedelta(seconds=frame_index / fps)
        events = []
        for global_id, entry in sorted(timeline.items()):
            first_s = entry["first_frame"] / fps
            last_s = entry["last_frame"] / fps
            events.append({
                "global_id": global_id,
                "cap_color": entry["cap_color"],
                "first_seen": (video_start + datetime.timedelta(seconds=first_s)).strftime("%H:%M:%S"),
                "last_seen": (video_start + datetime.timedelta(seconds=last_s)).strftime("%H:%M:%S"),
                "duration_seconds": round(last_s - first_s, 1),
            })
        db.replace_person_events(job_id, events)

        elapsed = time.time() - t_start
        db.update_job(
            job_id, status="completed", progress=100.0,
            message=f"Done in {elapsed:.1f}s ({frame_index / max(elapsed, 1e-6):.1f} fps){encode_note}",
            output_path=output_path,
        )

    except Exception as exc:  # noqa: BLE001
        db.update_job(job_id, status="failed", message=str(exc))
        raise
