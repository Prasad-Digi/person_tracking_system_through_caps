"""
YOLOv8 + ByteTrack wrapper. Gives per-frame person boxes plus a short-term
track id per person (resets if a person fully leaves frame - that long-term
identity problem is solved in reid_manager.py).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List

import numpy as np
from ultralytics import YOLO


@dataclass
class Detection:
    track_id: int
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float


class PersonDetector:
    def __init__(
        self,
        model_path: str,
        confidence: float = 0.4,
        iou: float = 0.5,
        device: str = "cpu",
        person_class_id: int = 0,
        imgsz: int = 640,
        tracker_cfg: str = "bytetrack.yaml",
    ):
        os.makedirs(os.path.dirname(model_path) or ".", exist_ok=True)
        # Passing the full path (even if it doesn't exist yet) lets
        # ultralytics both download the official pretrained weights AND
        # save them exactly at model_path - so this is safe to call
        # regardless of the process's current working directory.
        self.model = YOLO(model_path)

        self.confidence = confidence
        self.iou = iou
        self.device = device
        self.person_class_id = person_class_id
        self.imgsz = imgsz
        self.tracker_cfg = tracker_cfg

    def track(self, frame: np.ndarray) -> List[Detection]:
        results = self.model.track(
            frame,
            persist=True,
            classes=[self.person_class_id],
            conf=self.confidence,
            iou=self.iou,
            device=self.device,
            imgsz=self.imgsz,
            tracker=self.tracker_cfg,
            verbose=False,
        )

        detections: List[Detection] = []
        if not results:
            return detections

        r = results[0]
        if r.boxes is None or r.boxes.id is None:
            return detections

        boxes = r.boxes.xyxy.cpu().numpy()
        ids = r.boxes.id.cpu().numpy().astype(int)
        confs = r.boxes.conf.cpu().numpy()

        for (x1, y1, x2, y2), tid, conf in zip(boxes, ids, confs):
            detections.append(
                Detection(
                    track_id=int(tid),
                    x1=int(x1), y1=int(y1), x2=int(x2), y2=int(y2),
                    confidence=float(conf),
                )
            )
        return detections
