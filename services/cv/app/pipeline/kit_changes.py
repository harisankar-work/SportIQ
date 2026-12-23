"""Splitting tracks whose shirt colour changes from one kit to the other partway through.

When two players cross, the tracker can swap them, and a box can drift from one player onto another.
On real footage most wrong kit groups came from such tracks, which took the group of whichever player
they showed most (docs/EVALUATION.md). If the first part of a track clearly matches one kit and the
rest clearly matches the other, the track is cut there and each piece is grouped on its own.

This uses only shirt colour within one track, inside one shot. It never joins pieces across a cut and
never says that two pieces are the same player.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .team_clustering import LAB_WEIGHTS, TeamResult
from .tracking import Track, split_track

# A piece must cover at least this long, so a few blurred frames or a brief overlap do not cut a track.
MIN_PIECE_SECONDS = 1.0
# Each piece's median colour must be this clearly nearer one kit than the other (the same measure and
# threshold as a track's group confidence in cluster_teams) ...
MIN_PIECE_CONFIDENCE = 0.35
# ... and this share of its frames must lean the same way.
MIN_PIECE_AGREEMENT = 0.7

ColourSamples = list[tuple[int, np.ndarray | None]]  # (observation index, torso Lab colour or None)


def _confidence(colour: np.ndarray, centres: np.ndarray) -> tuple[int, float]:
    d = np.linalg.norm(centres - colour, axis=1)
    near, far = sorted(d)
    return int(np.argmin(d)), float((far - near) / (far + near + 1e-6))


def _clear_kits(X: np.ndarray, lean: np.ndarray, cuts: list[int], C: np.ndarray) -> list[int] | None:
    """The kit of each piece between `cuts`, or None if any piece is not clearly one kit."""
    bounds = [0, *cuts, len(X)]
    kits = []
    for a, b in zip(bounds, bounds[1:]):
        kit, conf = _confidence(np.median(X[a:b], axis=0), C)
        agreement = float(np.mean(np.sign(lean[a:b]) == np.sign(lean[a:b].mean())))
        if conf < MIN_PIECE_CONFIDENCE or agreement < MIN_PIECE_AGREEMENT:
            return None
        kits.append(kit)
    return kits


def _change_points(lean: np.ndarray, min_piece: int, offset: int = 0) -> list[int]:
    """Binary segmentation: cut where the mean lean before and after differ most (weighted by how
    balanced the cut is), then search each side again, down to pieces of `min_piece` samples."""
    n = len(lean)
    if n < 2 * min_piece:
        return []
    csum = np.concatenate([[0.0], np.cumsum(lean)])
    best, at = 0.0, None
    for k in range(min_piece, n - min_piece + 1):
        before, after = csum[k] / k, (csum[n] - csum[k]) / (n - k)
        score = abs(before - after) * np.sqrt(k * (n - k) / n)
        if score > best:
            best, at = score, k
    if at is None:
        return []
    return (_change_points(lean[:at], min_piece, offset) + [offset + at]
            + _change_points(lean[at:], min_piece, offset + at))


def find_kit_changes(colours: np.ndarray, centres_lab: np.ndarray, min_piece: int) -> list[int]:
    """Indices into `colours` (n x 3, 8-bit Lab) where the shirt switches to the other kit.

    `centres_lab` holds the two kit centres. Candidate change points come from binary segmentation of
    each frame's lean towards one kit or the other; neighbouring pieces nearest the same kit are merged.
    The cuts are kept only if every piece is at least `min_piece` samples, its median colour is clearly
    nearer its own kit and most of its frames agree. Otherwise the single best cut is tried: the two
    pieces must lean opposite ways and both be clearly one kit, a different kit each.
    """
    n = len(colours)
    if n < 2 * min_piece:
        return []
    C = np.asarray(centres_lab, np.float32) * LAB_WEIGHTS
    X = np.asarray(colours, np.float32) * LAB_WEIGHTS
    d = np.linalg.norm(X[:, None, :] - C[None, :, :], axis=2)
    lean = d[:, 1] - d[:, 0]  # > 0: nearer the first kit

    cuts = _change_points(lean, min_piece)
    while cuts:
        bounds = [0, *cuts, n]
        kits = [_confidence(np.median(X[a:b], axis=0), C)[0] for a, b in zip(bounds, bounds[1:])]
        same = [i for i in range(len(cuts)) if kits[i] == kits[i + 1]]
        if not same:
            break
        del cuts[same[0]]
    if cuts and _clear_kits(X, lean, cuts, C) is not None:
        return cuts

    csum = np.concatenate([[0.0], np.cumsum(lean)])
    best, at = 0.0, None
    for k in range(min_piece, n - min_piece + 1):
        before, after = csum[k] / k, (csum[n] - csum[k]) / (n - k)
        if np.sign(before) != np.sign(after) and abs(before - after) > best:
            best, at = abs(before - after), k
    if at is None:
        return []
    kits = _clear_kits(X, lean, [at], C)
    return [at] if kits is not None and kits[0] != kits[1] else []


def split_tracks_at_kit_changes(
    tracks: list[Track],
    colours: dict[str, ColourSamples],
    centres_lab: np.ndarray,
    min_piece: int,
    eligible: Callable[[Track], bool],
) -> tuple[list[Track], dict[str, tuple[list[int], list[str]]]]:
    """Split every eligible track whose shirt changes kit. Returns the new track list and, for each
    split track, the observation indices where its later pieces start and the pieces' IDs."""
    out: list[Track] = []
    splits: dict[str, tuple[list[int], list[str]]] = {}
    for t in tracks:
        seen = [(i, c) for i, c in colours.get(t.track_id, []) if c is not None]
        cuts = []
        if eligible(t) and len(seen) >= 2 * min_piece:
            cuts = [seen[k][0] for k in find_kit_changes(np.stack([c for _, c in seen]), centres_lab, min_piece)]
        if cuts:
            pieces = split_track(t, cuts)
            splits[t.track_id] = (cuts, [p.track_id for p in pieces])
            out.extend(pieces)
        else:
            out.append(t)
    return out, splits


def split_samples(samples: list[tuple[int, object]], cuts: list[int]) -> list[list[tuple[int, object]]]:
    """Divide (observation index, value) samples among the pieces of a split track, re-indexing each
    piece from 0."""
    bounds = [0, *cuts, None]
    return [[(i - a, v) for i, v in samples if i >= a and (b is None or i < b)] for a, b in zip(bounds, bounds[1:])]


def centres_if_resolved(team: TeamResult | None) -> np.ndarray | None:
    """Both kit centres when the whole-clip grouping (or the user's picked kits) resolved; otherwise None."""
    if team is None or team.status != "resolved" or team.method not in ("global", "user_kits") or len(team.centres_lab) != 2:
        return None
    return np.stack([team.centres_lab[k] for k in sorted(team.centres_lab)])
