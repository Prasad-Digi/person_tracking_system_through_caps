"""
HSV-based cap color classification. No training data required: we crop a
band near the top of a person's bounding box (their head/cap), convert to
HSV, and check what fraction of pixels fall inside each configured color
range. The bucket with the highest coverage wins, subject to a minimum
coverage threshold.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

import cv2
import numpy as np


class CapColorClassifier:
    def __init__(self, cap_colors: Dict[str, dict], min_coverage: float = 0.18):
        self.buckets = {}
        for name, rng in (cap_colors or {}).items():
            lower = np.array(rng["hsv_lower"], dtype=np.uint8)
            upper = np.array(rng["hsv_upper"], dtype=np.uint8)
            self.buckets[name] = (lower, upper)
        self.min_coverage = min_coverage

    @staticmethod
    def crop_cap_region(person_crop: np.ndarray, cap_fraction: float = 0.22) -> Optional[np.ndarray]:
        """
        Band near the top of the person crop, skipping the first few rows
        (often a blown-out lighting highlight) and trimming side margins
        (often background).
        """
        if person_crop is None or person_crop.size == 0:
            return None
        h, w = person_crop.shape[:2]
        top = max(int(h * 0.05), 2)
        bottom = max(int(h * cap_fraction), top + 4)
        left = int(w * 0.15)
        right = int(w * 0.85)
        if right <= left:
            left, right = 0, w
        cap_crop = person_crop[top:bottom, left:right, :]
        if cap_crop.size == 0:
            return None
        return cap_crop

    def classify(self, cap_crop: np.ndarray) -> Tuple[str, float]:
        if cap_crop is None or cap_crop.size == 0:
            return "unknown", 0.0

        hsv = cv2.cvtColor(cap_crop, cv2.COLOR_BGR2HSV)
        total_px = hsv.shape[0] * hsv.shape[1]
        if total_px == 0:
            return "unknown", 0.0

        best_name, best_cov = "unknown", 0.0
        for name, (lower, upper) in self.buckets.items():
            mask = cv2.inRange(hsv, lower, upper)
            coverage = float(np.count_nonzero(mask)) / total_px
            if coverage > best_cov:
                best_name, best_cov = name, coverage

        if best_cov < self.min_coverage:
            return "unknown", best_cov
        return best_name, best_cov
