"""Upload a video, process it in the background, poll status, fetch results, download output."""
from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app.config.settings import get_config
from app.database import db
from app.models.schemas import JobResultResponse, JobStatusResponse, PersonEvent, UploadResponse
from app.services.ffmpeg_utils import FFmpegNotFoundError, transcode_to_browser_mp4
from app.services.video_processor import process_video_job

router = APIRouter(prefix="/api/videos", tags=["videos"])

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


@router.post("/upload", response_model=UploadResponse)
async def upload_video(file: UploadFile, background_tasks: BackgroundTasks):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}")

    cfg = get_config()
    job_id = uuid.uuid4().hex[:12]
    input_path = os.path.join(cfg["_resolved"]["uploads_input_dir"], f"{job_id}{ext}")
    preview_path = os.path.join(cfg["_resolved"]["uploads_input_dir"], f"{job_id}_preview.mp4")
    output_path = os.path.join(cfg["_resolved"]["uploads_output_dir"], f"{job_id}_annotated.mp4")

    with open(input_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            f.write(chunk)

    db.create_job(job_id, file.filename or "video", input_path)

    # Many CCTV/DVR exports (and OpenCV's own writer, used later for the
    # output) are NOT H.264, so a browser <video> tag can't play them
    # directly. Make an H.264 preview copy of the ORIGINAL upload now so
    # the "input" panel can play immediately, without waiting for the
    # (much longer) detection pass to finish. Runs in a threadpool since
    # it shells out to ffmpeg and would otherwise block the event loop.
    try:
        await run_in_threadpool(transcode_to_browser_mp4, input_path, preview_path)
        db.update_job(job_id, input_preview_path=preview_path)
    except FFmpegNotFoundError:
        # No ffmpeg available - input preview just won't be playable. The
        # rest of the pipeline (detection, output video, manifest) still
        # works; see README for installing ffmpeg.
        pass
    except RuntimeError:
        pass

    background_tasks.add_task(process_video_job, job_id, input_path, output_path)

    return UploadResponse(job_id=job_id, filename=file.filename or "video", status="queued")


@router.get("/{job_id}/status", response_model=JobStatusResponse)
def job_status(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return JobStatusResponse(job_id=job_id, status=job["status"], progress=job["progress"], message=job["message"])


@router.get("/{job_id}/result", response_model=JobResultResponse)
def job_result(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")

    persons = [PersonEvent(**e) for e in db.get_person_events(job_id)]
    return JobResultResponse(
        job_id=job_id,
        status=job["status"],
        input_video_url=f"/api/videos/{job_id}/file/input" if job["input_path"] else None,
        output_video_url=f"/api/videos/{job_id}/file/output" if job["output_path"] else None,
        persons=persons,
    )


@router.get("/{job_id}/file/input")
def get_input_video(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")

    # Prefer the browser-playable (H.264) preview if we managed to make
    # one; fall back to the raw original otherwise.
    preview = job.get("input_preview_path")
    if preview and os.path.exists(preview):
        return FileResponse(preview, media_type="video/mp4")
    if job["input_path"] and os.path.exists(job["input_path"]):
        return FileResponse(job["input_path"], media_type="video/mp4")
    raise HTTPException(404, "input video not found")


@router.get("/{job_id}/file/output")
def get_output_video(job_id: str):
    job = db.get_job(job_id)
    if not job or not job["output_path"] or not os.path.exists(job["output_path"]):
        raise HTTPException(404, "output video not ready yet")
    return FileResponse(job["output_path"], media_type="video/mp4")


@router.get("/{job_id}/file/output/download")
def download_output_video(job_id: str):
    """Same file as /file/output, but forces a 'Save As' download with a
    friendly filename - used by the frontend's Download button."""
    job = db.get_job(job_id)
    if not job or not job["output_path"] or not os.path.exists(job["output_path"]):
        raise HTTPException(404, "output video not ready yet")

    base_name = os.path.splitext(job["filename"] or "video")[0]
    download_name = f"{base_name}_tracked.mp4"
    return FileResponse(
        job["output_path"],
        media_type="video/mp4",
        filename=download_name,  # sets Content-Disposition: attachment
    )