"""Shared computer-vision helpers: appearance-feature extraction and drawing."""
from __future__ import annotations

from typing import Optional, Tuple

import cv2
import numpy as np

_PALETTE = [
    (255, 87, 51), (51, 255, 87), (51, 153, 255), (255, 51, 214),
    (255, 195, 0), (0, 255, 255), (153, 51, 255), (255, 255, 255),
    (0, 128, 255), (128, 255, 0),
]


def id_to_color(global_id: int) -> Tuple[int, int, int]:
    return _PALETTE[global_id % len(_PALETTE)]


def hsv_histogram(bgr_crop: Optional[np.ndarray], h_bins: int = 16, s_bins: int = 8) -> Optional[np.ndarray]:
    if bgr_crop is None or bgr_crop.size == 0:
        return None
    hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [h_bins, s_bins], [0, 180, 0, 256])
    cv2.normalize(hist, hist, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
    return hist.flatten()


def build_appearance_feature(cap_hist: Optional[np.ndarray], body_hist: Optional[np.ndarray]) -> Optional[np.ndarray]:
    parts = [h for h in (cap_hist, body_hist) if h is not None]
    if not parts:
        return None
    return np.concatenate(parts)


def draw_detection(
    frame: np.ndarray, x1: int, y1: int, x2: int, y2: int,
    global_id: int, cap_color_name: str,
    box_thickness: int = 2, font_scale: float = 0.6,
) -> None:
    color = id_to_color(global_id)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, box_thickness)
    label = f"ID {global_id} | {cap_color_name}"
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 2)
    cv2.rectangle(frame, (x1, max(y1 - th - 10, 0)), (x1 + tw + 6, y1), color, -1)
    cv2.putText(frame, label, (x1 + 3, max(y1 - 6, th)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 0, 0), 2)
