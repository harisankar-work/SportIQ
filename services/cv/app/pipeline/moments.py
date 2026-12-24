"""What each team was seen doing at its busiest moments (Amendment 24).

Every number is an "at least": how many different track segments of one kit were running, inside one penalty area, or in the
third of the pitch nearest one goal, at the same time. People SportIQ missed, or whose kit it couldn't tell, are not counted, and they could
only make the true number larger. A number that a missed person could make too large, such as the width of a team or a
share of the pitch, is left out on purpose. What can still make a number too large is a person put in the wrong kit. That
happens most where people overlap, because one box can then cover two of them. So overlapping boxes are not counted, and
there is no number for people standing close together.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from .pitch_calibration import PITCH_LENGTH_M, PITCH_WIDTH_M
from .runs import BOX_DEPTH_M, BOX_SIDE_M, MAX_CALIBRATION_ERROR_M, MAX_GAP_S, MAX_OVERLAP, overlap, running_stretches, usable_shots

METHOD = "sportiq-moments 1.2.0"  # 1.1.0 adds the end thirds, 1.2.0 the numbers over time
HOLD = 3  # the number must hold for this many analysed pictures in a row (0.4 s at 5 a second)
SAME_PERSON_M = 0.5  # two boxes of one kit this close may be the same person, so they count once
MIN_COUNT = 2
KINDS = ("running_together", "in_penalty_area", "in_end_third")
THIRD_M = PITCH_LENGTH_M / 3
# Kept for every analysed picture, so the page can say what was seen in the seconds after a moment the user marked
# (Amendment 29). Markers stay in the browser, so the numbers have to come to them.
OVER_TIME = ("running_together", "in_penalty_area")


def _well_inside_a_box(xy) -> bool:
    """Inside a penalty area even if the calibration is as far off as it may be."""
    x, y, m = float(xy[0]), float(xy[1]), MAX_CALIBRATION_ERROR_M
    return 0 <= min(x, PITCH_LENGTH_M - x) <= BOX_DEPTH_M - m and BOX_SIDE_M + m <= y <= PITCH_WIDTH_M - BOX_SIDE_M - m


def _most_at_one_end(points, inside) -> int:
    left = [p[0] < PITCH_LENGTH_M / 2 for p in points if inside(p)]
    return max(sum(left), len(left) - sum(left))


def _well_inside_an_end_third(xy) -> bool:
    x, y, m = float(xy[0]), float(xy[1]), MAX_CALIBRATION_ERROR_M
    return 0 <= min(x, PITCH_LENGTH_M - x) <= THIRD_M - m and 0 <= y <= PITCH_WIDTH_M


def _one_each(points: list[np.ndarray]) -> np.ndarray:
    kept: list[np.ndarray] = []
    for p in points:
        if all(np.hypot(*(p - q)) >= SAME_PERSON_M for q in kept):
            kept.append(p)
    return np.array(kept, float).reshape(-1, 2)


def _steady(counts: list[tuple[float, int]], interval: float) -> list[tuple[float, int]]:
    """The same numbers without the ones that don't hold for HOLD pictures in a row."""
    out = [0] * len(counts)
    for i in range(len(counts) - HOLD + 1):
        part = counts[i:i + HOLD]
        if part[-1][0] - part[0][0] <= interval * (HOLD - 0.5):  # no picture missing in between
            n = min(c for _, c in part)
            out[i:i + HOLD] = [max(n, v) for v in out[i:i + HOLD]]
    return [(t, int(n)) for (t, _), n in zip(counts, out)]


def _without_short_gaps(seen: list[tuple[float, list[float]]], analysed: set[float]) -> list[tuple[float, np.ndarray]]:
    """The positions of one track segment, plus the single pictures it was missed in between two it was seen in.

    The same gap a run may have. Nothing is added before the first or after the last position.
    """
    out = [(t, np.array(xy, float)) for t, xy in seen]
    for (t0, a), (t1, b) in zip(out[:-1], out[1:]):
        if t1 - t0 <= MAX_GAP_S:
            out += [(t, a + (b - a) * (t - t0) / (t1 - t0)) for t in analysed if t0 + 1e-3 < t < t1 - 1e-3]
    return out


def count_timelines(track_rows: list[dict], usable: set[str], frame_size: tuple[int, int], sample_fps: float) -> dict:
    """{(kit, shot id): {kind: [(time, number)]}}: the "at least" numbers at every analysed picture."""
    interval = 1.0 / sample_fps
    analysed: dict[str, set[float]] = defaultdict(set)
    boxes: dict[tuple[str, float], list[tuple[str, list[float]]]] = defaultdict(list)
    for r in track_rows:
        for o in r["observations"]:
            analysed[r["shot_id"]].add(o["timestamp_seconds"])
            boxes[r["shot_id"], o["timestamp_seconds"]].append((r["track_id"], o["bbox_xyxy"]))
    at: dict[tuple[str, str], dict[float, list[tuple[np.ndarray, bool]]]] = defaultdict(lambda: defaultdict(list))
    for r in track_rows:
        if not r.get("stable") or r["shot_id"] not in usable or r.get("team_cluster") not in ("team_a", "team_b"):
            continue
        runs = [(s["start_seconds"], s["end_seconds"]) for s in running_stretches(r["observations"], frame_size, interval)[0]]
        seen = [(o["timestamp_seconds"], o["pitch_xy_m"]) for o in r["observations"] if o.get("pitch_xy_m")
                and not any(k != r["track_id"] and overlap(b, o["bbox_xyxy"]) > MAX_OVERLAP for k, b in boxes[r["shot_id"], o["timestamp_seconds"]])]
        for t, xy in _without_short_gaps(seen, analysed[r["shot_id"]]):
            at[r["team_cluster"], r["shot_id"]][t].append((xy, any(a - 1e-3 <= t <= b + 1e-3 for a, b in runs)))
    out = {}
    for key, moments in sorted(at.items()):
        counts: dict[str, list[tuple[float, int]]] = {k: [] for k in KINDS}
        for t in sorted(moments):
            everyone = _one_each([p for p, _ in moments[t]])
            counts["running_together"].append((t, len(_one_each([p for p, running in moments[t] if running]))))
            counts["in_penalty_area"].append((t, _most_at_one_end(everyone, _well_inside_a_box)))
            counts["in_end_third"].append((t, _most_at_one_end(everyone, _well_inside_an_end_third)))
        out[key] = {k: _steady(v, interval) for k, v in counts.items()}
    return out


def find_moments(track_rows: list[dict], shot_rows: list[dict], frame_size: tuple[int, int], sample_fps: float) -> dict:
    """Metric block for the results: for each kit, the largest number of each kind and when it was seen."""
    out = {
        "value": None, "unit": "track segments", "method": METHOD,
        "definition": f"For each kit, the most track segments seen running, inside one penalty area, or in the third nearest one goal, at the same time, for at "
                      f"least {HOLD} analysed pictures in a row. People SportIQ missed, or whose boxes overlap, are not counted.",
    }
    usable, status = usable_shots(shot_rows, sample_fps)
    if not usable:
        return {**out, "status": status}
    value: dict[str, dict] = {k: dict.fromkeys(KINDS) for k in ("team_a", "team_b")}
    out["over_time"] = []
    for (team, shot_id), counts in count_timelines(track_rows, usable, frame_size, sample_fps).items():
        out["over_time"].append({"shot_id": shot_id, "team_cluster": team, "timestamps": [t for t, _ in counts[OVER_TIME[0]]],
                                 **{kind: [n for _, n in counts[kind]] for kind in OVER_TIME}})
        for kind, series in counts.items():
            most = max(n for _, n in series)
            if most < MIN_COUNT or (value[team][kind] and most <= value[team][kind]["at_least"]):
                continue
            first = next(i for i, (_, n) in enumerate(series) if n == most)
            value[team][kind] = {"at_least": most, "timestamp_seconds": round(series[first + HOLD // 2][0], 3), "shot_id": shot_id}
    found = any(v for team in value.values() for v in team.values())
    return {**out, "value": value if found else None, "status": "available" if found else "no_clear_moment"}
