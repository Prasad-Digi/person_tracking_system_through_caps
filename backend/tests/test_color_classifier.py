"""
Basic sanity tests for CapColorClassifier - no video/model required.

Run from backend/ with:
    uv run pytest tests/ -v
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.color_classifier import CapColorClassifier  # noqa: E402

CAP_COLORS = {
    "beige_khaki": {"hsv_lower": [8, 40, 100], "hsv_upper": [32, 190, 240]},
    "white_grey": {"hsv_lower": [0, 0, 90], "hsv_upper": [179, 45, 255]},
    "pink": {"hsv_lower": [150, 60, 120], "hsv_upper": [175, 255, 255]},
}


def _solid_bgr_patch(bgr, size=40):
    return np.full((size, size, 3), bgr, dtype=np.uint8)


def test_beige_cap_detected():
    clf = CapColorClassifier(CAP_COLORS)
    patch = _solid_bgr_patch((150, 200, 220))  # cream/khaki in BGR
    name, coverage = clf.classify(patch)
    assert name == "beige_khaki", f"expected beige_khaki, got {name} (coverage={coverage})"


def test_white_hood_detected():
    clf = CapColorClassifier(CAP_COLORS)
    patch = _solid_bgr_patch((230, 230, 230))
    name, coverage = clf.classify(patch)
    assert name == "white_grey", f"expected white_grey, got {name} (coverage={coverage})"


def test_unknown_when_no_match():
    clf = CapColorClassifier(CAP_COLORS, min_coverage=0.5)
    patch = _solid_bgr_patch((0, 255, 0))  # pure green - not in palette
    name, coverage = clf.classify(patch)
    assert name == "unknown", f"expected unknown, got {name} (coverage={coverage})"


def test_crop_cap_region_shape():
    person = np.zeros((200, 100, 3), dtype=np.uint8)
    cap = CapColorClassifier.crop_cap_region(person, cap_fraction=0.22)
    assert cap is not None
    assert cap.shape[1] == int(100 * 0.85) - int(100 * 0.15)
