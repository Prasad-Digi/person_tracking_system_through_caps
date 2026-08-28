"""Pydantic request/response models for the API."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class UploadResponse(BaseModel):
    job_id: str
    filename: str
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    progress: float
    message: Optional[str] = None


class PersonEvent(BaseModel):
    global_id: int
    cap_color: str
    first_seen: str
    last_seen: str
    duration_seconds: float


class JobResultResponse(BaseModel):
    job_id: str
    status: str
    input_video_url: Optional[str] = None
    output_video_url: Optional[str] = None
    persons: List[PersonEvent] = []


class LiveStartRequest(BaseModel):
    source: str = "0"   # "0" for default webcam, or an rtsp://.../http(s) MJPEG URL


class LiveStatusResponse(BaseModel):
    running: bool
    source: Optional[str] = None
    message: Optional[str] = None


class LivePersonsResponse(BaseModel):
    persons: List[PersonEvent] = []
