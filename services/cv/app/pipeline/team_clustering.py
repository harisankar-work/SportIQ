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

# OpenCV's 8-bit Lab stretches L* (0-100) to 0-255 but keeps a*/b* at about one unit per CIE unit, so
# unweighted distances counted lightness ~2.5 times too much. Lightness is also what shadow, blur and
# player size change most, so it blurred the kit groups (NK Nafta clip, docs/EVALUATION.md). Distances
# for grouping are taken in CIE proportions; stored centres stay in OpenCV units.
LAB_WEIGHTS = np.array([100.0 / 255.0, 1.0, 1.0], dtype=np.float32)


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


# Torso pixels closer than this (8-bit Lab) to the grass around the player are treated as grass.
GRASS_DISTANCE = 20.0


def _surrounding_grass(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Median Lab colour of the grass in a ring around a player box, or None if too little is visible."""
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    h, w = frame.shape[:2]
    m = max(x2 - x1, y2 - y1) // 2 + 2
    X1, Y1, X2, Y2 = max(0, x1 - m), max(0, y1 - m), min(w, x2 + m), min(h, y2 + m)
    region = frame[Y1:Y2, X1:X2]
    if region.size == 0:
        return None
    ring = pitch_mask(region) > 0
    ring[max(0, y1 - Y1):max(0, y2 - Y1), max(0, x1 - X1):max(0, x2 - X1)] = False
    if int(ring.sum()) < 8:
        return None
    return np.median(cv2.cvtColor(region, cv2.COLOR_BGR2LAB).astype(np.float32)[ring], axis=0)


# The shirt colour used to spot officials is taken from this share of the torso: the pixels least like the grass
# around the player. At broadcast size a shirt is a few blurred pixels mixed with grass, which pulls every dark
# shirt towards the same murky green: a referee in black then measures almost like a maroon kit.
SHIRT_CORE_SHARE = 0.35


def shirt_core(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Median Lab colour of the torso pixels least like the grass around the player, or None without grass to
    compare with. Black pixels count: officials often wear black."""
    crop = torso_crop(frame, bbox)
    ref = None if crop is None else _surrounding_grass(frame, bbox)
    if crop is None or ref is None or crop.shape[0] * crop.shape[1] < 8:
        return None
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32).reshape(-1, 3)
    from_grass = np.linalg.norm((lab - ref) * LAB_WEIGHTS, axis=1)
    keep = np.argsort(-from_grass, kind="stable")[:max(4, int(len(lab) * SHIRT_CORE_SHARE))]
    return np.median(lab[keep], axis=0)


def torso_feature(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Median Lab colour of torso pixels that are neither grass nor near-black.

    "Grass" means close in colour to the grass right around the player. Treating every green pixel as
    grass erased green kits: on the NK Nafta clip the green team's colour became whatever was left
    (skin, shadow, numbers) and mixed with the blue team's (docs/EVALUATION.md). If no grass is visible
    around the box, the broad green mask is used as before.
    """
    crop = torso_crop(frame, bbox)
    if crop is None:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
    ref = _surrounding_grass(frame, bbox)
    if ref is None:
        grass = pitch_mask(crop) > 0
    else:
        grass = np.linalg.norm(lab - ref, axis=2) <= GRASS_DISTANCE
    keep = (~grass) & (hsv[..., 2] > 35)
    if int(keep.sum()) < 4:
        return None
    return np.median(lab.reshape(-1, 3)[keep.reshape(-1)], axis=0)


@dataclass
class TeamResult:
    status: str  # "resolved" | "unresolved" | "insufficient_data" | "disabled"
    reason: str
    assignments: dict[str, tuple[str, float]] = field(default_factory=dict)
    cluster_colors_bgr: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    separation: float | None = None
    method: str = "global"  # "global" | "per_shot" | "user_kits"
    centres_lab: dict[str, np.ndarray] = field(default_factory=dict)
    shots: dict[str, dict] = field(default_factory=dict)  # per-shot outcome when method == "per_shot"
    crowded_shots: dict[str, dict] = field(default_factory=dict)  # shots set aside by crowded_kit_groups
    third_colour: dict = field(default_factory=dict)  # a third shirt colour set aside by cluster_teams
    odd_shirts: dict[str, int] = field(default_factory=dict)  # segments per kit taken out by set_aside_odd_shirts


# A football team has at most 11 players on the pitch. A kit group seen with more people than that on screen
# at the same moment, for at least CROWD_MIN_SECONDS of a shot, is not one team's players: pre-match
# ceremony staff, a bench, or two kits too alike to tell apart (Amendment 12). Such a shot is not match play
# and shirt colour cannot say who in it is a player, so the runner leaves the whole shot unresolved.
MAX_PLAYERS_PER_TEAM = 11
CROWD_MIN_SECONDS = 1.0


def crowded_kit_groups(
    assignments: dict[str, tuple[str, float]],
    appearances: dict[str, tuple[str, list[float]]],
    min_frames: int,
) -> dict[tuple[str, str], dict]:
    """(shot_id, kit group) pairs with more than MAX_PLAYERS_PER_TEAM tracks of that group on screen at once in
    at least ``min_frames`` sampled frames. ``appearances`` maps a track to its shot and observation times."""
    counts: dict[tuple[str, str], dict[float, int]] = {}
    for tid, (shot_id, times) in appearances.items():
        group = assignments.get(tid, ("unresolved", 0.0))[0]
        if group not in ("team_a", "team_b"):
            continue
        per_frame = counts.setdefault((shot_id, group), {})
        for ts in times:
            key = round(float(ts), 3)
            per_frame[key] = per_frame.get(key, 0) + 1
    crowded = {}
    for key, per_frame in counts.items():
        over = sum(1 for n in per_frame.values() if n > MAX_PLAYERS_PER_TEAM)
        if over >= min_frames:
            crowded[key] = {"frames_over_limit": over, "max_on_screen": max(per_frame.values())}
    return crowded


# A segment whose shirt (shirt_core) is farther than this from the middle of its kit group is not wearing that kit:
# an official in black among maroon shirts, a steward, a box that holds different people (Amendment 22). Same unit
# as the other kit distances; real players reached 28 on the clips this was designed on, officials started at 34.
MAX_SHIRT_DISTANCE = 30.0
# Fewer segments than this give no reliable middle.
MIN_KIT_SEGMENTS = 5
# There are at most 4 officials to a team's 11 players. If the odd shirts are on screen more than that, the kit
# itself varies (sun and shade, a poor picture) and shirt colour cannot say who is not a player.
MAX_ODD_SHARE = 4 / 11


def set_aside_odd_shirts(team: TeamResult, shirts: dict[str, list[np.ndarray]], presence: dict[str, float]) -> None:
    """Leave segments whose shirt is far from the rest of their kit group unresolved. Changes ``team`` in place.

    It only ever takes a segment out of a group, so it cannot create a wrong one. ``shirts`` are shirt_core
    colours per track; ``presence`` is the observed frames per track.
    """
    if team.status != "resolved":
        return
    for kit in ("team_a", "team_b"):
        ids = [t for t, (g, _) in team.assignments.items() if g == kit and len(shirts.get(t, [])) >= MIN_FEATURES_PER_TRACK]
        if len(ids) < MIN_KIT_SEGMENTS:
            continue
        X = np.stack([np.median(np.stack(shirts[t]), axis=0) for t in ids]) * LAB_WEIGHTS
        far = np.linalg.norm(X - np.median(X, axis=0), axis=1) > MAX_SHIRT_DISTANCE
        seen = np.array([presence.get(t, 1.0) for t in ids])
        if not far.any() or seen[far].sum() > MAX_ODD_SHARE * seen[~far].sum():
            continue
        for t in (t for t, odd in zip(ids, far) if odd):
            team.assignments[t] = ("unresolved", team.assignments[t][1])
        team.odd_shirts[kit] = int(far.sum())


def shirt_colours_bgr(team: TeamResult, shirts: dict[str, list[np.ndarray]]) -> dict[str, tuple[int, int, int]]:
    """Kit colours for drawing, from the shirts themselves (shirt_core). The colours used for grouping are mixed
    with grass, which turns a dark red kit olive."""
    out = {}
    for kit in ("team_a", "team_b"):
        own = [np.median(np.stack(shirts[t]), axis=0) for t, (g, _) in team.assignments.items() if g == kit and shirts.get(t)]
        if own:
            out[kit] = _lab_to_bgr(np.median(np.stack(own), axis=0))
    return out


def _lab_to_bgr(lab: np.ndarray) -> tuple[int, int, int]:
    px = np.clip(lab, 0, 255).astype(np.uint8).reshape(1, 1, 3)
    b, g, r = cv2.cvtColor(px, cv2.COLOR_LAB2BGR).reshape(3)
    return int(b), int(g), int(r)


# Referees wear a colour chosen to differ from both teams, and staff and stewards rarely match a kit. When two
# kits are not clearly separable, a third shirt colour can be what blurs them (Real Madrid-Juventus, Amendment
# 12). The third colour group must be on screen clearly less than either kit (a team fields 11, the officials
# 3 or 4): at most this fraction of the less-seen kit, counted in observed frames.
MAX_THIRD_COLOUR_PRESENCE = 0.6


def _kit_stats(X: np.ndarray, labels: np.ndarray, centres: np.ndarray) -> tuple[float, float, float, int]:
    """Spread, centre distance, separation and smaller-cluster size of a two-cluster split."""
    d = np.linalg.norm(X[:, None, :] - centres[None, :, :], axis=2)
    within = np.array([d[labels == k, k].mean() if np.any(labels == k) else 0.0 for k in range(2)])
    spread = float(max(np.mean(within), 4.0))
    centre_dist = float(np.linalg.norm(centres[0] - centres[1]))
    small_cluster = min(int(np.sum(labels == 0)), int(np.sum(labels == 1)))
    return spread, centre_dist, centre_dist / spread, small_cluster


def _without_third_colour(X, weights, criteria, min_separation, min_centre_distance):
    """Three colour groups; the one seen least is set aside if it is far from both others and clearly rarer,
    and the other two pass the usual separation test on their own members. None when any of that fails."""
    if len(X) < MIN_TRACKS_TO_CLUSTER + 3:
        return None
    cv2.setRNGSeed(7)
    _, l3, c3 = cv2.kmeans(X, 3, None, criteria, 8, cv2.KMEANS_PP_CENTERS)
    l3 = l3.reshape(-1)
    seen = np.array([weights[l3 == k].sum() for k in range(3)])
    other = int(np.argmin(seen))
    kits = [k for k in range(3) if k != other]
    ratio = float(seen[other] / max(seen[kits].min(), 1e-6))
    if ratio > MAX_THIRD_COLOUR_PRESENCE:
        return None
    if min(np.linalg.norm(c3[other] - c3[k]) for k in kits) < min_centre_distance:
        return None
    member = l3 != other
    labels = np.where(l3 == kits[0], 0, 1)
    centres = c3[kits]
    spread, centre_dist, separation, small = _kit_stats(X[member], labels[member], centres)
    if separation < min_separation or centre_dist < min_centre_distance or small < 2:
        return None
    return member, centres, spread, separation, c3[other], ratio


def _assign(ids, X, track_features, centres, spread, member, names, min_track_confidence, max_other_share):
    """Each track to its nearest kit centre, unless it is far from both, not clearly nearer one, or too many of
    its frames look like neither kit."""
    d = np.linalg.norm(X[:, None, :] - centres[None, :, :], axis=2)
    assignments: dict[str, tuple[str, float]] = {tid: ("unresolved", 0.0) for tid in track_features}
    outlier_limit = 3.0 * spread + 8.0
    for i, tid in enumerate(ids):
        near, far = sorted(d[i])
        conf = float((far - near) / (far + near + 1e-6))
        if not member[i]:
            assignments[tid] = ("unresolved", 0.0)
            continue
        # Frames whose shirt looks like neither kit: a track that swapped from a player to a referee or
        # keeper keeps a team-like median colour, but a third or more of its frames show the third colour.
        frames = np.stack(track_features[tid]).astype(np.float32) * LAB_WEIGHTS
        frame_near = np.linalg.norm(frames[:, None, :] - centres[None, :, :], axis=2).min(axis=1)
        other_share = float(np.mean(frame_near > outlier_limit))
        if near > outlier_limit or conf < min_track_confidence or other_share >= max_other_share:
            assignments[tid] = ("unresolved", round(conf, 3))
        else:
            assignments[tid] = (names[int(np.argmin(d[i]))], round(conf, 3))
    return assignments


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return float(inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter))


PICK_MIN_IOU = 0.5


def picked_kit_samples(picks: list[dict], tracks: list, colours: dict[str, list]) -> dict[str, list[np.ndarray]]:
    """One shirt colour per pick: the median over the track segment whose box was clicked.

    A single frame is a poor sample (someone crossing in front, blur, a box cut off at the shorts): with two
    picks per kit it left one replay in ten or so with hardly anyone grouped (docs/EVALUATION.md). The segment is found
    in this run by the picked box at the picked frame, so nothing depends on track IDs. A pick on no segment
    with enough clear crops keeps the colour of its own frame. ``picks`` hold ``kit``, ``t`` (the analysed
    frame's time), ``bbox`` and ``colour`` (that frame's colour or None); ``colours`` is per observation.
    """
    out: dict[str, list[np.ndarray]] = {"team_a": [], "team_b": []}
    for p in picks:
        best, best_iou = None, PICK_MIN_IOU
        for t in tracks:
            for o in t.observations:
                if abs(o.timestamp_seconds - p["t"]) < 1e-6:
                    iou = _iou(o.bbox_xyxy, p["bbox"])
                    if iou >= best_iou:
                        best, best_iou = t.track_id, iou
                    break
        seen = [c for _, c in colours.get(best, []) if c is not None] if best is not None else []
        colour = np.median(np.stack(seen), axis=0) if len(seen) >= MIN_FEATURES_PER_TRACK else p["colour"]
        if colour is not None:
            out[p["kit"]].append(colour)
    return out


def assign_to_kits(
    track_features: dict[str, list[np.ndarray]],
    kit_samples: dict[str, list[np.ndarray]],
    min_centre_distance: float = 18.0,
    min_track_confidence: float = 0.35,
    max_other_share: float = 1 / 3,
) -> TeamResult:
    """Kit groups from shirt colours of players the user picked (Amendment 14), instead of finding two groups.

    Each kit's colour is the median of its picks. Tracks are assigned with the same rules as ``cluster_teams``;
    the outlier limit's spread is the median distance of the clearly assigned tracks to their kit, so officials
    and staff far from both picked colours stay unresolved. The user's labels are kept: kit A is ``team_a``.
    """
    unresolved = {tid: ("unresolved", 0.0) for tid in track_features}
    missing = [k for k in ("team_a", "team_b") if not kit_samples.get(k)]
    if missing:
        which = " and ".join(k[-1].upper() for k in missing)
        return TeamResult(
            "unresolved",
            f"The shirt colour of the players picked for kit {which} could not be measured (the frame was not "
            f"analysed, or the box showed too little shirt), so no kit groups were set.",
            unresolved, method="user_kits")
    centres = np.stack([np.median(np.stack(kit_samples[k]), axis=0) for k in ("team_a", "team_b")])
    centres = centres.astype(np.float32) * LAB_WEIGHTS
    centre_dist = float(np.linalg.norm(centres[0] - centres[1]))
    if centre_dist < min_centre_distance:
        return TeamResult(
            "unresolved",
            f"The two kits picked are too close in colour to tell apart ({centre_dist:.0f} apart, at least "
            f"{min_centre_distance:.0f} is needed), so no kit groups were set.",
            unresolved, method="user_kits")
    ids = [tid for tid, fs in track_features.items() if len(fs) >= MIN_FEATURES_PER_TRACK]
    if not ids:
        return TeamResult("insufficient_data", "No track had enough clear torso crops to compare with the picked kits.",
                          unresolved, method="user_kits")
    X = np.stack([np.median(np.stack(track_features[tid]), axis=0) for tid in ids]).astype(np.float32) * LAB_WEIGHTS
    d = np.sort(np.linalg.norm(X[:, None, :] - centres[None, :, :], axis=2), axis=1)
    clear = (d[:, 1] - d[:, 0]) / (d[:, 1] + d[:, 0] + 1e-6) >= min_track_confidence
    spread = float(max(np.median(d[clear, 0]) if clear.any() else 4.0, 4.0))
    names = {0: "team_a", 1: "team_b"}
    assignments = _assign(ids, X, track_features, centres, spread, np.ones(len(ids), bool), names,
                          min_track_confidence, max_other_share)
    n = {k: len(kit_samples[k]) for k in ("team_a", "team_b")}
    centres_lab = centres / LAB_WEIGHTS
    return TeamResult(
        "resolved",
        f"Kit groups were set from the players you picked ({n['team_a']} for kit A, {n['team_b']} for kit B): each "
        f"track segment joined the kit whose shirt colour it is clearly closest to.",
        assignments, {names[k]: _lab_to_bgr(centres_lab[k]) for k in range(2)}, round(centre_dist / spread, 3),
        method="user_kits", centres_lab={names[k]: centres_lab[k].copy() for k in range(2)},
    )


def cluster_teams(
    track_features: dict[str, list[np.ndarray]],
    min_separation: float = 2.5,
    min_centre_distance: float = 18.0,
    min_track_confidence: float = 0.35,
    max_other_share: float = 1 / 3,
    presence: dict[str, float] | None = None,
    allow_third_colour: bool = True,
    try_third_colour: bool = False,
) -> TeamResult:
    """Two kit-colour groups. If they are not clearly separable, a third shirt colour may be set aside
    (``allow_third_colour``; not used per shot). ``try_third_colour`` looks for one even when the kits separate
    (the runner's second look at a crowded shot); without one the two groups stand. ``presence`` (observed frames per track) weighs how often a colour
    is on screen; without it every track counts once."""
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
    X = np.stack(feats).astype(np.float32) * LAB_WEIGHTS
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.5)
    cv2.setRNGSeed(7)  # reproducible
    _, labels, centres = cv2.kmeans(X, 2, None, criteria, 8, cv2.KMEANS_PP_CENTERS)
    labels = labels.reshape(-1)
    spread, centre_dist, separation, small_cluster = _kit_stats(X, labels, centres)
    member = np.ones(len(ids), bool)
    third: dict = {}
    reason = "Two kit-colour groups were clearly separated."
    separable = separation >= min_separation and centre_dist >= min_centre_distance and small_cluster >= 2
    if not separable or try_third_colour:
        weights = np.array([float((presence or {}).get(tid, 1.0)) for tid in ids])
        found = (_without_third_colour(X, weights, criteria, min_separation, min_centre_distance)
                 if allow_third_colour else None)
        if found is None and not separable:
            return TeamResult(
                "unresolved",
                "Kit colours were not clearly separable in this footage.",
                {tid: ("unresolved", 0.0) for tid in track_features},
                separation=round(separation, 3),
            )
    else:
        found = None
    if found is not None:
        member, centres, spread, separation, third_centre, ratio = found
        third_lab = third_centre / LAB_WEIGHTS
        b, g, r = _lab_to_bgr(third_lab)
        third = {"colour_hex": "#%02x%02x%02x" % (r, g, b), "segments": int((~member).sum()),
                 "presence_vs_kits": round(ratio, 2)}
        reason = (f"Two kit-colour groups were clearly separated after setting aside a third shirt colour seen "
                  f"{ratio:.1f} times as often as the less-seen kit (officials, goalkeepers, staff or stewards); its "
                  f"{third['segments']} track segments stay unresolved.")
    # Stable naming: team_a is the cluster with the lower L*a*b* lightness.
    order = np.argsort(centres[:, 0])
    names = {int(order[0]): "team_a", int(order[1]): "team_b"}
    assignments = _assign(ids, X, track_features, centres, spread, member, names,
                          min_track_confidence, max_other_share)
    centres_lab = centres / LAB_WEIGHTS
    colours = {names[k]: _lab_to_bgr(centres_lab[k]) for k in range(2)}
    return TeamResult(
        "resolved", reason, assignments, colours, round(separation, 3),
        centres_lab={names[k]: centres_lab[k].copy() for k in range(2)}, third_colour=third,
    )


# A kit pair is the teams' kits only if most of the footage shows it. Per shot, a sideline or bench shot (staff
# in one colour, a few people in another) can separate cleanly while the main match shot does not separate on
# its own; its pair then became the "teams" (Amendment 13). The shots that agree with the reference pair must
# hold at least this share of the time on screen of every track segment that was grouped.
MIN_REFERENCE_COVERAGE = 0.5


def cluster_teams_by_shot(
    features_by_shot: dict[str, dict[str, list[np.ndarray]]],
    max_match_distance: float = 30.0,
    min_match_margin: float = 0.6,
    presence: dict[str, float] | None = None,
) -> TeamResult:
    """Fallback when whole-clip grouping abstains: group each camera shot on its own.

    Whole-clip clustering fails when one shot is full of non-player kits (e.g.
    pre-match ceremony staff), even if every match shot has two clear kits.
    Each shot is clustered with ``cluster_teams``. The kit pair that the most
    shots agree on sets the reference colours (ties broken by separation only
    when the tied shots show the same pair; otherwise it abstains); every
    other resolved shot is aligned to it (or swapped) only if its two centres clearly match the
    reference ones. Shots that cannot be aligned keep all tracks unresolved,
    so an unrelated pair of colours never becomes a "team". If the shots that
    agree hold less than MIN_REFERENCE_COVERAGE of the time on screen
    (``presence``: observed frames per track; without it every track counts
    once), the rest of the clip does not confirm the pair and it abstains.
    """
    all_tids = [tid for feats in features_by_shot.values() for tid in feats]
    per_shot = {sid: cluster_teams(feats, allow_third_colour=False) for sid, feats in features_by_shot.items()}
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
        c = {k: v * LAB_WEIGHTS for k, v in c.items()}
        ref = {k: v * LAB_WEIGHTS for k, v in ref.items()}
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

    def on_screen(sid: str) -> float:
        return sum(float((presence or {}).get(tid, 1.0))
                   for tid, fs in features_by_shot[sid].items() if len(fs) >= MIN_FEATURES_PER_TRACK)
    total = sum(on_screen(sid) for sid in features_by_shot)
    coverage = sum(on_screen(sid) for sid in aligned) / max(total, 1e-6)
    if coverage < MIN_REFERENCE_COVERAGE:
        for sid in aligned:
            shots[sid] = {"status": "unconfirmed", "separation": shots[sid]["separation"]}
        return TeamResult(
            "unresolved",
            f"Kit colours were grouped per camera shot, but the {len(aligned)} shot{'s' if len(aligned) != 1 else ''} "
            f"that agree on a kit pair hold only {coverage:.0%} of the track segments' time on screen (at least "
            f"{MIN_REFERENCE_COVERAGE:.0%} is needed), so the rest of the clip does not confirm that pair as the "
            f"teams' kits.",
            {tid: ("unresolved", 0.0) for tid in all_tids}, method="per_shot", shots=shots,
        )
    reason = (f"Kit colours were mixed across the clip, so they were grouped per camera shot: "
              f"{len(aligned)} of {len(per_shot)} shots matched the reference shot's two kits (the pair most shots "
              f"agree on), holding {coverage:.0%} of the track segments' time on screen; the rest stay unresolved.")
    colours = {k: _lab_to_bgr(v) for k, v in ref.items()}
    return TeamResult("resolved", reason, assignments, colours, round(float(np.median(seps)), 3),
                      method="per_shot", centres_lab=dict(ref), shots=shots)
