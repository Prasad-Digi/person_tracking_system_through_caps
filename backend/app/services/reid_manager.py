"""
Persistent global-ID assignment on top of ByteTrack's short-term track ids.

ByteTrack keeps a person's track_id stable while visible, and even through
brief occlusion (it has its own internal recovery buffer, default ~30
frames). It only hands out a genuinely NEW track_id when a person is gone
long enough that ByteTrack itself gives up.

IMPORTANT FIX vs. the earlier version:
    The previous implementation deleted a track from `_active` as soon as
    it archived it into the "lost gallery" (after `lost_track_grace_frames`
    of being missing). If ByteTrack's own internal buffer then recovered
    the SAME short_track_id a little later (very common in a small,
    crowded room where people constantly cross in front of each other),
    our code no longer recognised that short_track_id at all - it treated
    it as brand new and ran appearance-similarity gallery matching, which
    often failed to match confidently enough and minted a NEW global ID
    for a person we'd already been tracking. On busy footage this caused
    a handful of real people to balloon into a dozen-plus IDs.

    The fix: once a short_track_id is linked to a global_id, that link is
    kept for the lifetime of the job (or until it TTL-expires), even after
    the track is archived as "lost". So if ByteTrack ever reuses that exact
    short_track_id again, we reuse the same global_id immediately - no
    similarity matching needed, because it's literally the same tracker
    identity. Appearance-based gallery matching is now used ONLY for
    short_track_ids we have truly never seen before (i.e. ByteTrack itself
    gave up and started a new id after the person fully left and returned).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np


def cosine_similarity(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> float:
    if a is None or b is None:
        return 0.0
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


@dataclass
class _TrackState:
    global_id: int
    feature: Optional[np.ndarray]
    cap_color: str
    last_seen_frame: int
    missed_frames: int = 0
    archived: bool = False


@dataclass
class _GalleryEntry:
    global_id: int
    feature: Optional[np.ndarray]
    cap_color: str
    lost_at: float


class ReIDManager:
    def __init__(
        self,
        similarity_threshold: float = 0.6,
        gallery_ttl_seconds: float = 1800.0,
        lost_track_grace_frames: int = 45,
        feature_momentum: float = 0.7,
        short_id_ttl_seconds: float = 3600.0,
    ):
        self.similarity_threshold = similarity_threshold
        self.gallery_ttl_seconds = gallery_ttl_seconds
        self.lost_track_grace_frames = lost_track_grace_frames
        self.feature_momentum = feature_momentum
        self.short_id_ttl_seconds = short_id_ttl_seconds

        # short_track_id -> state. NEVER deleted on archive - only pruned
        # by TTL (see _prune_expired). This is the key fix described above.
        self._tracks: Dict[int, _TrackState] = {}
        self._track_archived_at: Dict[int, float] = {}

        self._gallery: list[_GalleryEntry] = []
        self._next_global_id = 1

    def resolve(self, short_track_id: int, feature: Optional[np.ndarray], cap_color: str, frame_index: int) -> int:
        # Case 1: we've seen this exact short_track_id before - ALWAYS
        # reuse its global_id, whether it was "active" or "archived".
        # This is what stops brief occlusions from minting new IDs.
        if short_track_id in self._tracks:
            state = self._tracks[short_track_id]
            state.last_seen_frame = frame_index
            state.missed_frames = 0
            state.archived = False
            self._track_archived_at.pop(short_track_id, None)
            if feature is not None:
                state.feature = (
                    feature if state.feature is None else
                    self.feature_momentum * state.feature + (1 - self.feature_momentum) * feature
                )
            if cap_color != "unknown":
                state.cap_color = cap_color
            return state.global_id

        # Case 2: genuinely new short_track_id. Try to match it against
        # the appearance gallery of people who fully disappeared (this is
        # the real "walked out and came back" path).
        match_gid = self._match_gallery(feature, cap_color)
        global_id = match_gid if match_gid is not None else self._next_global_id
        if match_gid is None:
            self._next_global_id += 1

        self._tracks[short_track_id] = _TrackState(
            global_id=global_id, feature=feature, cap_color=cap_color, last_seen_frame=frame_index,
        )
        return global_id

    def step(self, frame_index: int, seen_short_ids: set) -> list:
        """
        Call once per frame. Returns [(global_id, cap_color), ...] for
        tracks that just crossed the grace-frame threshold (used to log a
        "left_frame" event) - does NOT delete them, per the fix above.
        """
        just_lost = []
        now = time.time()

        for short_id, state in self._tracks.items():
            if short_id in seen_short_ids:
                continue
            state.missed_frames += 1
            if state.missed_frames == self.lost_track_grace_frames + 1 and not state.archived:
                state.archived = True
                self._track_archived_at[short_id] = now
                self._gallery.append(
                    _GalleryEntry(state.global_id, state.feature, state.cap_color, now)
                )
                just_lost.append((state.global_id, state.cap_color))

        self._prune_expired(now)
        return just_lost

    def _prune_expired(self, now: float) -> None:
        # Expire gallery entries (stop trying to re-match them).
        self._gallery = [g for g in self._gallery if (now - g.lost_at) <= self.gallery_ttl_seconds]

        # Expire long-archived short_track_id mappings so memory doesn't
        # grow unbounded on very long-running live sessions. Safe to do
        # because ByteTrack essentially never recycles a track_id this
        # much later in practice.
        expired = [
            sid for sid, archived_at in self._track_archived_at.items()
            if (now - archived_at) > self.short_id_ttl_seconds
        ]
        for sid in expired:
            self._tracks.pop(sid, None)
            self._track_archived_at.pop(sid, None)

    def _match_gallery(self, feature: Optional[np.ndarray], cap_color: str) -> Optional[int]:
        if feature is None or not self._gallery:
            return None

        best_gid, best_score = None, 0.0
        for entry in self._gallery:
            if cap_color != "unknown" and entry.cap_color != "unknown" and cap_color != entry.cap_color:
                continue
            score = cosine_similarity(feature, entry.feature)
            if score > best_score:
                best_gid, best_score = entry.global_id, score

        if best_gid is not None and best_score >= self.similarity_threshold:
            self._gallery = [g for g in self._gallery if g.global_id != best_gid]
            return best_gid
        return None
