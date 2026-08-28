"""Start/stop a live webcam or RTSP/IP-camera session, stream MJPEG, poll live persons table."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.models.schemas import LivePersonsResponse, LiveStartRequest, LiveStatusResponse
from app.services.live_processor import live_session, mjpeg_generator

router = APIRouter(prefix="/api/live", tags=["live"])


@router.post("/start", response_model=LiveStatusResponse)
def start_live(req: LiveStartRequest):
    live_session.start(req.source)
    return LiveStatusResponse(**live_session.status())


@router.post("/stop", response_model=LiveStatusResponse)
def stop_live():
    live_session.stop()
    return LiveStatusResponse(**live_session.status())


@router.get("/status", response_model=LiveStatusResponse)
def status_live():
    return LiveStatusResponse(**live_session.status())


@router.get("/persons", response_model=LivePersonsResponse)
def persons_live():
    return LivePersonsResponse(persons=live_session.persons())


@router.get("/stream")
def stream_live():
    return StreamingResponse(mjpeg_generator(), media_type="multipart/x-mixed-replace; boundary=frame")
