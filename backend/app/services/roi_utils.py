"""
Polygon exclusion-zone helpers - used to ignore fixed regions of a static
CCTV frame (e.g. glass/steel panels that reflect people, which would
otherwise show up as duplicate "ghost" detections).
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

import cv2
import numpy as np


class ROIFilter:
    def __init__(self, zones: Sequence[dict], enabled: bool = True):
        self.enabled = enabled
        self.zones: List[Tuple[str, np.ndarray]] = []
        for zone in zones or []:
            pts = zone.get("points") or []
            if len(pts) >= 3:
                arr = np.array(pts, dtype=np.int32)
                self.zones.append((zone.get("name", "zone"), arr))

    def is_excluded(self, cx: float, cy: float) -> bool:
        if not self.enabled or not self.zones:
            return False
        for _name, poly in self.zones:
            if cv2.pointPolygonTest(poly, (float(cx), float(cy)), False) >= 0:
                return True
        return False

    def draw(self, frame: np.ndarray) -> np.ndarray:
        for name, poly in self.zones:
            cv2.polylines(frame, [poly], isClosed=True, color=(0, 0, 255), thickness=2)
            x, y = poly[0]
            cv2.putText(
                frame, f"EXCLUDED: {name}", (int(x), max(int(y) - 8, 15)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2,
            )
        return frame
