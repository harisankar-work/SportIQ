"""Metric aggregation. Only observed, quality-qualified data is aggregated.

Every metric returns a value plus a quality label ("good", "limited",
"unavailable"). Unavailable metrics are ``None`` - never a fabricated zero.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

HEATMAP_GRID = (64, 36)  # columns, rows (16:9)
MIN_TRACK_OBSERVATIONS = 3


@dataclass
class ShotSummary:
    shot_id: str
    start_seconds: float
    end_seconds: float
    shot_type: str
    quality: str
    stable_tracks: int

    @property
    def duration(self) -> float:
        return max(0.0, self.end_seconds - self.start_seconds)


def coverage(shots: list[ShotSummary], clip_duration: float, min_stable_tracks: int = 2) -> dict:
    analysed = sum(s.duration for s in shots)
    usable = sum(s.duration for s in shots if s.quality == "good" and s.stable_tracks >= min_stable_tracks)
    # A wide shot is only unusable when the user left it out (Amendment 15).
    wide = sum(s.duration for s in shots if s.shot_type == "wide" and s.quality != "unusable")
    ratio = (usable / clip_duration) if clip_duration > 0 else None
    return {
        "analysed_seconds": round(min(analysed, clip_duration), 2),
        "usable_shot_seconds": round(usable, 2),
        "wide_shot_seconds": round(wide, 2),
        "coverage_ratio": None if ratio is None else round(min(ratio, 1.0), 4),
    }


def coverage_quality(ratio: float | None) -> str:
    if ratio is None or ratio == 0:
        return "unavailable"
    return "good" if ratio >= 0.5 else "limited"


def track_flags(observed_frames: int, sample_indices: list[int], mean_conf: float) -> list[str]:
    flags = []
    if observed_frames < MIN_TRACK_OBSERVATIONS:
        flags.append("short_track")
    if len(sample_indices) >= 2:
        gaps = np.diff(sorted(sample_indices))
        if np.any(gaps > 2):
            flags.append("fragmented")
        if (len(sample_indices) / float(sample_indices[-1] - sample_indices[0] + 1)) < 0.6:
            flags.append("occlusion_heavy")
    if mean_conf < 0.5:
        flags.append("low_confidence")
    return flags


def accumulate_heatmap(
    points_norm: list[tuple[float, float]],
    weight_per_point: float,
    total_observed_seconds: float,
    grid: tuple[int, int] = HEATMAP_GRID,
    blur_sigma: float = 1.5,
) -> np.ndarray | None:
    """Screen-space density of footpoints, normalised by observation time.

    Each footpoint (x, y in [0,1] of the frame) contributes ``weight_per_point``
    seconds. Dividing by total observed seconds gives "average number of tracked
    players per cell", which is comparable across clips of different lengths.
    """
    if not points_norm or total_observed_seconds <= 0:
        return None
    cols, rows = grid
    acc = np.zeros((rows, cols), dtype=np.float32)
    for x, y in points_norm:
        if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            c = min(cols - 1, int(x * cols))
            r = min(rows - 1, int(y * rows))
            acc[r, c] += weight_per_point
    acc /= float(total_observed_seconds)
    if blur_sigma > 0:
        acc = cv2.GaussianBlur(acc, (0, 0), blur_sigma)
    return acc


def heatmap_to_list(hm: np.ndarray | None) -> list[list[float]] | None:
    if hm is None:
        return None
    return np.round(hm, 5).tolist()


def zone_shares(points_norm: list[tuple[float, float]]) -> dict | None:
    """Share of observations in left/centre/right thirds of the screen."""
    if not points_norm:
        return None
    xs = np.array([p[0] for p in points_norm])
    n = float(len(xs))
    return {
        "left_third": round(float(np.sum(xs < 1 / 3)) / n, 4),
        "centre_third": round(float(np.sum((xs >= 1 / 3) & (xs < 2 / 3))) / n, 4),
        "right_third": round(float(np.sum(xs >= 2 / 3)) / n, 4),
    }


def unsupported(status: str = "not_supported_by_highlights") -> dict:
    return {"value": None, "status": status}


def peak_visible(tracks) -> dict:
    """Most tracks with an observation in the same sampled frame, overall and per shot.

    `tracks` are tracking.Track objects (stable ones). Tracks of different shots never share a frame.
    """
    per_frame: dict[int, int] = {}
    frame_info: dict[int, tuple[float, str]] = {}
    for t in tracks:
        for o in t.observations:
            per_frame[o.sample_index] = per_frame.get(o.sample_index, 0) + 1
            frame_info[o.sample_index] = (o.timestamp_seconds, t.shot_id)
    by_shot: dict[str, int] = {}
    for idx, n in per_frame.items():
        sid = frame_info[idx][1]
        by_shot[sid] = max(by_shot.get(sid, 0), n)
    if not per_frame:
        return {"value": None, "at_seconds": None, "shot_id": None, "by_shot": {}}
    best = min(per_frame, key=lambda i: (-per_frame[i], i))  # earliest frame with the most
    return {"value": per_frame[best], "at_seconds": round(frame_info[best][0], 3), "shot_id": frame_info[best][1], "by_shot": by_shot}

