"""
Loads config/config.yaml once and exposes resolved absolute paths so the
rest of the app never has to think about relative-path gotchas.
"""
from __future__ import annotations

import os
from functools import lru_cache

import yaml

# backend/app/config/settings.py -> backend/
BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONFIG_PATH = os.path.join(BACKEND_ROOT, "config", "config.yaml")


@lru_cache(maxsize=1)
def get_config() -> dict:
    with open(CONFIG_PATH, "r") as f:
        cfg = yaml.safe_load(f)

    storage = cfg.setdefault("storage", {})
    cfg["_resolved"] = {
        "backend_root": BACKEND_ROOT,
        "weights_path": os.path.join(BACKEND_ROOT, cfg["detection"]["model"]),
        "uploads_input_dir": os.path.join(BACKEND_ROOT, storage.get("uploads_input_dir", "uploads/inputs")),
        "uploads_output_dir": os.path.join(BACKEND_ROOT, storage.get("uploads_output_dir", "uploads/outputs")),
        "database_path": os.path.join(BACKEND_ROOT, storage.get("database_path", "events.db")),
        "frontend_dir": os.path.abspath(os.path.join(BACKEND_ROOT, "..", "frontend")),
    }

    os.makedirs(cfg["_resolved"]["uploads_input_dir"], exist_ok=True)
    os.makedirs(cfg["_resolved"]["uploads_output_dir"], exist_ok=True)
    os.makedirs(os.path.dirname(cfg["_resolved"]["weights_path"]), exist_ok=True)

    return cfg
