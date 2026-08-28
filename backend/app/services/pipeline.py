"""
TrackingPipeline bundles detector + cap-color classifier + ROI filter +
ReID manager into one reusable per-frame call, shared by both the
uploaded-video processor and the live-camera processor so the detection
logic only lives in one place.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from app.services.color_classifier import CapColorClassifier
from app.services.cv_utils import build_appearance_feature, draw_detection, hsv_histogram
from app.services.detector import PersonDetector
from app.services.reid_manager import ReIDManager
from app.services.roi_utils import ROIFilter


@dataclass
class FrameDetectionResult:
    global_id: int
    cap_color: str
    x1: int
    y1: int
    x2: int
    y2: int


class TrackingPipeline:
    def __init__(self, cfg: dict):
        det_cfg = cfg["detection"]
        self.detector = PersonDetector(
            model_path=cfg["_resolved"]["weights_path"],
            confidence=det_cfg["confidence"],
            iou=det_cfg["iou"],
            device=det_cfg["device"],
            person_class_id=det_cfg["person_class_id"],
            imgsz=det_cfg["imgsz"],
            tracker_cfg=cfg["tracker"]["type"],
        )
        self.color_classifier = CapColorClassifier(cfg["cap_colors"])
        self.roi_filter = ROIFilter(cfg["roi"].get("exclude_zones", []), enabled=cfg["roi"].get("enabled", True))
        self.reid = ReIDManager(
            similarity_threshold=cfg["reid"]["similarity_threshold"],
            gallery_ttl_seconds=cfg["reid"]["gallery_ttl_minutes"] * 60.0,
            lost_track_grace_frames=cfg["reid"]["lost_track_grace_frames"],
        )
        self.cap_fraction = cfg.get("cap_crop_fraction", 0.22)
        self.display_cfg = cfg.get("display", {})

    def process_frame(
        self, frame: np.ndarray, frame_index: int, roi_scale: float = 1.0, draw: bool = True,
    ) -> Tuple[List[FrameDetectionResult], list]:
        """
        roi_scale: ratio of (frame passed in) : (original frame the ROI
        polygons were authored against). Pass 1.0 if frame is full size.
        """
        detections = self.detector.track(frame)
        seen_short_ids = set()
        results: List[FrameDetectionResult] = []

        for det in detections:
            orig_cx = (det.x1 + det.x2) / 2.0 / roi_scale
            orig_cy = (det.y1 + det.y2) / 2.0 / roi_scale
            if self.roi_filter.is_excluded(orig_cx, orig_cy):
                continue

            person_crop = frame[det.y1:det.y2, det.x1:det.x2]
            cap_crop = CapColorClassifier.crop_cap_region(person_crop, self.cap_fraction)
            cap_color, _coverage = self.color_classifier.classify(cap_crop)

            body_crop = person_crop[int(person_crop.shape[0] * self.cap_fraction):, :] if person_crop.size else None
            feature = build_appearance_feature(hsv_histogram(cap_crop), hsv_histogram(body_crop))

            global_id = self.reid.resolve(det.track_id, feature, cap_color, frame_index)
            seen_short_ids.add(det.track_id)

            if draw:
                draw_detection(
                    frame, det.x1, det.y1, det.x2, det.y2, global_id, cap_color,
                    box_thickness=self.display_cfg.get("box_thickness", 2),
                    font_scale=self.display_cfg.get("font_scale", 0.6),
                )

            results.append(FrameDetectionResult(global_id, cap_color, det.x1, det.y1, det.x2, det.y2))

        newly_lost = self.reid.step(frame_index, seen_short_ids)
        return results, newly_lost

    def draw_roi(self, frame: np.ndarray) -> None:
        if self.display_cfg.get("draw_roi_zones", True):
            self.roi_filter.draw(frame)
