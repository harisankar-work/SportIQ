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
    method: str = "global"  # "global" | "per_shot"
    centres_lab: dict[str, np.ndarray] = field(default_factory=dict)
    shots: dict[str, dict] = field(default_factory=dict)  # per-shot outcome when method == "per_shot"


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
    return TeamResult(
        "resolved", "Two kit-colour groups were clearly separated.", assignments, colours, round(separation, 3),
        centres_lab={names[k]: centres[k].copy() for k in range(2)},
    )


def cluster_teams_by_shot(
    features_by_shot: dict[str, dict[str, list[np.ndarray]]],
    max_match_distance: float = 30.0,
    min_match_margin: float = 0.6,
) -> TeamResult:
    """Fallback when whole-clip grouping abstains: group each camera shot on its own.

    Whole-clip clustering fails when one shot is full of non-player kits (e.g.
    pre-match ceremony staff), even if every match shot has two clear kits.
    Each shot is clustered with ``cluster_teams``. The kit pair that the most
    shots agree on sets the reference colours (ties broken by separation only
    when the tied shots show the same pair; otherwise it abstains); every
    other resolved shot is aligned to it (or swapped) only if its two centres clearly match the
    reference ones. Shots that cannot be aligned keep all tracks unresolved,
    so an unrelated pair of colours never becomes a "team".
    """
    all_tids = [tid for feats in features_by_shot.values() for tid in feats]
    per_shot = {sid: cluster_teams(feats) for sid, feats in features_by_shot.items()}
    resolved = {sid: r for sid, r in per_shot.items() if r.status == "resolved"}
    shots: dict[str, dict] = {
        sid: {"status": r.status, "separation": r.separation} for sid, r in per_shot.items()
    }
    if not resolved:
        return TeamResult(
            "unresolved",
            "Kit colours were not clearly separable in this footage, either across the clip or within any single shot.",
            {tid: ("unresolved", 0.0) for tid in all_tids}, method="per_shot", shots=shots,
        )
    def align(c: dict[str, np.ndarray], ref: dict[str, np.ndarray]) -> dict[str, str] | None:
        keep = np.linalg.norm(c["team_a"] - ref["team_a"]) + np.linalg.norm(c["team_b"] - ref["team_b"])
        swap = np.linalg.norm(c["team_a"] - ref["team_b"]) + np.linalg.norm(c["team_b"] - ref["team_a"])
        best, other = (keep, swap) if keep <= swap else (swap, keep)
        mapping = {"team_a": "team_a", "team_b": "team_b"} if keep <= swap else {"team_a": "team_b", "team_b": "team_a"}
        worst = max(np.linalg.norm(c[k] - ref[mapping[k]]) for k in ("team_a", "team_b"))
        if worst > max_match_distance or best > min_match_margin * other:
            return None
        return mapping

    # Reference: the shot whose two kits the most other shots agree with, then the clearest one.
    # (Clearest alone is wrong: a ceremony shot of grey bibs vs black coats can out-separate the match kits.)
    def support(sid: str) -> tuple[int, float]:
        ref = resolved[sid].centres_lab
        return sum(align(r.centres_lab, ref) is not None for r in resolved.values()), resolved[sid].separation or 0.0

    # If the best-supported kit pairs disagree with each other (e.g. one ceremony shot and one kick-off
    # shot, neither confirmed by a third), there is no evidence for which pair is the match kits: abstain.
    counts = {sid: support(sid)[0] for sid in resolved}
    top = max(counts.values())
    leaders = [sid for sid, n in counts.items() if n == top]
    conflict = any(
        align(resolved[a].centres_lab, resolved[b].centres_lab) is None
        for i, a in enumerate(leaders) for b in leaders[i + 1:]
    )
    if conflict:
        for sid in resolved:
            shots[sid] = {"status": "conflicting", "separation": resolved[sid].separation}
        return TeamResult(
            "unresolved",
            f"Kit colours were grouped per camera shot, but {len(leaders)} shots showed different kit pairs and no "
            f"pair was confirmed by another shot, so it is unclear which pair are the teams' kits.",
            {tid: ("unresolved", 0.0) for tid in all_tids}, method="per_shot", shots=shots,
        )
    ref_id = max(resolved, key=support)
    ref = resolved[ref_id].centres_lab
    assignments: dict[str, tuple[str, float]] = {tid: ("unresolved", 0.0) for tid in all_tids}
    aligned, seps = [], []
    for sid, r in resolved.items():
        mapping = {"team_a": "team_a", "team_b": "team_b"} if sid == ref_id else align(r.centres_lab, ref)
        if mapping is None:
            shots[sid] = {"status": "not_aligned", "separation": r.separation}
            continue
        shots[sid] = {"status": "aligned" if sid != ref_id else "reference", "separation": r.separation}
        aligned.append(sid); seps.append(r.separation or 0.0)
        for tid, (lab, conf) in r.assignments.items():
            assignments[tid] = (mapping[lab], conf) if lab in mapping else (lab, conf)
    reason = (f"Kit colours were mixed across the clip, so they were grouped per camera shot: "
              f"{len(aligned)} of {len(per_shot)} shots matched the reference shot's two kits (the pair most shots agree on); the rest stay unresolved.")
    colours = {k: _lab_to_bgr(v) for k, v in ref.items()}
    return TeamResult("resolved", reason, assignments, colours, round(float(np.median(seps)), 3),
                      method="per_shot", centres_lab=dict(ref), shots=shots)
