"""
FastAPI entry point.

Run from the backend/ folder with:
    uv run uvicorn app.main:app --reload --port 8000

Then open http://localhost:8000 in a browser - it serves the frontend
directly (StaticFiles mount below), and the frontend calls the /api/*
routes on the same origin, so there's nothing extra to run.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import live_routes, video_routes
from app.config.settings import get_config
from app.database import db
from app.services.ffmpeg_utils import is_ffmpeg_available

app = FastAPI(title="Cap-Color Person Tracking API", version="1.0.0")

# Permissive CORS for local dev - lets you also serve the frontend folder
# separately (e.g. `python -m http.server`) if you prefer, per the README.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(video_routes.router)
app.include_router(live_routes.router)


@app.on_event("startup")
def on_startup():
    get_config()  # resolves paths, creates upload dirs
    db.init_db()
    if not is_ffmpeg_available():
        print(
            "\n[WARNING] ffmpeg was not found on PATH. Uploaded/annotated "
            "videos will still be processed, but they may fail to preview "
            "in the browser (download will still work). Install ffmpeg and "
            "restart the server to fix this - see README section 'Installing ffmpeg'.\n"
        )


@app.get("/api/health")
def health():
    return {"status": "ok"}


# Serve the frontend as static files at the site root. Must be mounted
# LAST so it doesn't shadow the /api/* routes above.
_frontend_dir = get_config()["_resolved"]["frontend_dir"]
if os.path.isdir(_frontend_dir):
    app.mount("/", StaticFiles(directory=_frontend_dir, html=True), name="frontend")