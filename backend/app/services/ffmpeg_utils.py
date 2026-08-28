"""
ffmpeg helpers to produce browser-playable H.264 mp4 files.

Why this exists: browsers only play H.264, VP9, or AV1 video inside a
<video> tag. Two things in this project are NOT H.264 by default:

  1. Uploaded CCTV clips are frequently encoded as MPEG-4 Part 2
     ("mpeg4"/"mp4v", Simple Profile) - very common for older DVR/NVR
     exports. OpenCV can decode this fine for detection, but a browser
     cannot play it directly.
  2. OpenCV's own VideoWriter (used to write the annotated output) only
     has "mp4v" available in the standard opencv-python-headless wheel
     (H.264 encoding is left out for licensing reasons) - so the output
     we write has the exact same browser-playback problem.

The fix used throughout this project: after producing/receiving an
mp4v-encoded file, shell out to a system `ffmpeg` install to re-encode it
to H.264 + "+faststart" (so playback can start before the whole file
downloads). This requires ffmpeg to be installed and on PATH - see the
README for per-OS install instructions.
"""
from __future__ import annotations

import os
import shutil
import subprocess


class FFmpegNotFoundError(RuntimeError):
    pass


def is_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def transcode_to_browser_mp4(src_path: str, dst_path: str, crf: int = 23, preset: str = "veryfast") -> None:
    """
    Re-encode src_path into an H.264 mp4 at dst_path, muted (CCTV clips in
    this project are silent) and with +faststart for instant browser
    playback. Raises FFmpegNotFoundError if ffmpeg isn't on PATH, or
    RuntimeError if ffmpeg itself fails.
    """
    if not is_ffmpeg_available():
        raise FFmpegNotFoundError(
            "ffmpeg was not found on PATH. Install it (see README) and make "
            "sure `ffmpeg -version` works in a new terminal, then retry."
        )

    os.makedirs(os.path.dirname(dst_path) or ".", exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-i", src_path,
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        dst_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not os.path.exists(dst_path):
        raise RuntimeError(f"ffmpeg transcode failed (exit {result.returncode}):\n{result.stderr[-2000:]}")
