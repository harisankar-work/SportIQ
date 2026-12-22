"""Team-colour grouping from torso colour features (OpenCV Lab + cv2.kmeans).

The grouping is an estimate. It abstains ("unresolved") whenever the two
dominant kit colours are not clearly separated, and labels individual tracks
"unresolved" when they sit far from both clusters (referees, goalkeepers,
poor crops). Team names are never inferred from colours.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .shot_detection import pitch_mask

MIN_FEATURES_PER_TRACK = 3
MIN_TRACKS_TO_CLUSTER = 6


def torso_crop(frame: np.ndarray, bbox) -> np.ndarray | None:
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    h, w = frame.shape[:2]
    bw, bh = x2 - x1, y2 - y1
    if bw < 4 or bh < 8:
        return None
    tx1 = max(0, x1 + int(0.2 * bw))
    tx2 = min(w, x2 - int(0.2 * bw))
    ty1 = max(0, y1 + int(0.15 * bh))
    ty2 = min(h, y1 + int(0.5 * bh))
    if tx2 - tx1 < 2 or ty2 - ty1 < 2:
        return None
    return frame[ty1:ty2, tx1:tx2]


def torso_feature(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Median Lab colour of torso pixels that are neither grass nor near-black."""
    crop = torso_crop(frame, bbox)
    if crop is None:
        return None
    grass = pitch_mask(crop)
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    keep = (grass == 0) & (hsv[..., 2] > 35)
    if int(keep.sum()) < 4:
        return None
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3)[keep.reshape(-1)]
    return np.median(lab.astype(np.float32), axis=0)


@dataclass
class TeamResult:
    status: str  # "resolved" | "unresolved" | "insufficient_data" | "disabled"
    reason: str
    assignments: dict[str, tuple[str, float]] = field(default_factory=dict)
    cluster_colors_bgr: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    separation: float | None = None


def _lab_to_bgr(lab: np.ndarray) -> tuple[int, int, int]:
    px = np.clip(lab, 0, 255).astype(np.uint8).reshape(1, 1, 3)
    b, g, r = cv2.cvtColor(px, cv2.COLOR_LAB2BGR).reshape(3)
    return int(b), int(g), int(r)


def cluster_teams(
    track_features: dict[str, list[np.ndarray]],
    min_separation: float = 2.5,
    min_centre_distance: float = 18.0,
    min_track_confidence: float = 0.35,
) -> TeamResult:
    ids, feats = [], []
    for tid, fs in track_features.items():
        if len(fs) >= MIN_FEATURES_PER_TRACK:
            ids.append(tid)
            feats.append(np.median(np.stack(fs), axis=0))
    if len(ids) < MIN_TRACKS_TO_CLUSTER:
        return TeamResult(
            "insufficient_data",
            f"Only {len(ids)} tracks had enough clear torso crops (need {MIN_TRACKS_TO_CLUSTER}).",
            {tid: ("unresolved", 0.0) for tid in track_features},
        )
    X = np.stack(feats).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.5)
    cv2.setRNGSeed(7)  # reproducible
    _, labels, centres = cv2.kmeans(X, 2, None, criteria, 8, cv2.KMEANS_PP_CENTERS)
    labels = labels.reshape(-1)
    d = np.linalg.norm(X[:, None, :] - centres[None, :, :], axis=2)
    within = np.array([d[labels == k, k].mean() if np.any(labels == k) else 0.0 for k in range(2)])
    spread = float(max(np.mean(within), 4.0))
    centre_dist = float(np.linalg.norm(centres[0] - centres[1]))
    separation = centre_dist / spread
    small_cluster = min(int(np.sum(labels == 0)), int(np.sum(labels == 1)))
    if separation < min_separation or centre_dist < min_centre_distance or small_cluster < 2:
        return TeamResult(
            "unresolved",
            "Kit colours were not clearly separable in this footage.",
            {tid: ("unresolved", 0.0) for tid in track_features},
            separation=round(separation, 3),
        )
    # Stable naming: team_a is the cluster with the lower L*a*b* lightness.
    order = np.argsort(centres[:, 0])
    names = {int(order[0]): "team_a", int(order[1]): "team_b"}
    assignments: dict[str, tuple[str, float]] = {tid: ("unresolved", 0.0) for tid in track_features}
    outlier_limit = 3.0 * spread + 8.0
    for i, tid in enumerate(ids):
        near, far = sorted(d[i])
        conf = float((far - near) / (far + near + 1e-6))
        if near > outlier_limit or conf < min_track_confidence:
            assignments[tid] = ("unresolved", round(conf, 3))
        else:
            assignments[tid] = (names[int(np.argmin(d[i]))], round(conf, 3))
    colours = {names[k]: _lab_to_bgr(centres[k]) for k in range(2)}
    return TeamResult("resolved", "Two kit-colour groups were clearly separated.", assignments, colours, round(separation, 3))
