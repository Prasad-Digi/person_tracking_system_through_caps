"""
Interactive helper to mark exclusion zones (e.g. a reflective glass/steel
panel) on a still frame from a video, and write the polygon straight into
config/config.yaml.

Usage (from the backend/ folder):
    uv run python tools/draw_roi.py --video uploads/inputs/your_clip.mp4 --name glass_panel_reflection

Controls:
    Left click  - add a polygon point
    u           - undo last point
    s           - save current polygon into config/config.yaml and exit
    q / Esc     - quit without saving
"""
from __future__ import annotations

import argparse
import os

import cv2
import yaml

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "config.yaml")

_points = []
_frame_display = None
_frame_orig = None


def _mouse_cb(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        _points.append((x, y))
        _redraw()


def _redraw():
    global _frame_display
    _frame_display = _frame_orig.copy()
    for i, pt in enumerate(_points):
        cv2.circle(_frame_display, pt, 4, (0, 0, 255), -1)
        if i > 0:
            cv2.line(_frame_display, _points[i - 1], pt, (0, 0, 255), 2)
    if len(_points) > 2:
        cv2.line(_frame_display, _points[-1], _points[0], (0, 0, 255), 1)
    cv2.imshow("Draw exclusion zone", _frame_display)


def main():
    global _frame_orig, _frame_display

    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--frame-index", type=int, default=0)
    parser.add_argument("--name", default="glass_panel_reflection")
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, args.frame_index)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise RuntimeError(f"Could not read frame {args.frame_index} from {args.video}")

    _frame_orig = frame
    _frame_display = frame.copy()

    cv2.namedWindow("Draw exclusion zone")
    cv2.setMouseCallback("Draw exclusion zone", _mouse_cb)
    print("Click points around the region to exclude. 's' to save, 'u' to undo, 'q'/Esc to quit.")
    cv2.imshow("Draw exclusion zone", _frame_display)

    while True:
        key = cv2.waitKey(20) & 0xFF
        if key in (ord("q"), 27):
            print("Quit without saving.")
            break
        elif key == ord("u") and _points:
            _points.pop()
            _redraw()
        elif key == ord("s"):
            if len(_points) < 3:
                print("Need at least 3 points to save a polygon.")
                continue
            _save_zone(args.name, _points)
            break

    cv2.destroyAllWindows()


def _save_zone(name: str, points):
    with open(CONFIG_PATH, "r") as f:
        cfg = yaml.safe_load(f)

    cfg.setdefault("roi", {}).setdefault("exclude_zones", [])
    zones = cfg["roi"]["exclude_zones"]

    new_zone = {"name": name, "points": [[int(x), int(y)] for x, y in points]}
    replaced = False
    for i, z in enumerate(zones):
        if z.get("name") == name:
            zones[i] = new_zone
            replaced = True
            break
    if not replaced:
        zones.append(new_zone)

    with open(CONFIG_PATH, "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)

    print(f"Saved zone '{name}' with {len(points)} points to {CONFIG_PATH}")


if __name__ == "__main__":
    main()
