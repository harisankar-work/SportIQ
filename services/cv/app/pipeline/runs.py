"""Running speeds, only where the footage can support them (Amendment 23).

A speed is the average over one 1.6 s stretch of one track segment, measured on the pitch plane of a shot whose
calibration could be checked. It is never a match top speed and never a distance covered: a highlight clip shows
moments of a match, not all of it. A stretch is only reported when the positions in it are complete, smooth and
physically possible; everything else is counted by reason and left out.
"""

from __future__ import annotations

from collections import Counter
from math import ceil, sqrt

import numpy as np

from .pitch_calibration import PITCH_LENGTH_M, PITCH_WIDTH_M

METHOD = "sportiq-runs 1.2.0"  # 1.1.0 and 1.2.0 add details to each run; the speeds are measured as in 1.0.0
WINDOW_S = 1.6  # one stretch; long enough that half a metre of position error is a small part of the distance
MAX_GAP_S = 0.45  # at 5 analysed pictures a second: at most one picture missing in a row
MIN_FILL = 0.85  # share of the expected analysed pictures that must have a position
# How far the positions may scatter around a smooth path (constant acceleration). Twice the usual error of a
# position on the pitch map (0.15 m, docs/EVALUATION.md) leaves out boxes that change person or cut off the feet.
MAX_SCATTER_M = 0.30
MAX_STEP_MPS = 12.0  # nobody on a pitch covers more; a jump like this is a box moving to another person
MIN_RUN_KMH = 14.4  # where football analysts usually start counting running
MAX_CALIBRATION_ERROR_M = 0.5  # stricter than the 1.5 m the pitch map accepts
EDGE_PX = 3.0  # a box touching the edge of the picture may have its feet outside it
# Nine in ten positions are at most this far off (docs/EVALUATION.md, "Pitch projection"). A distance uses two of them.
POSITION_ERROR_M = 1.6
MAX_OPPONENT_M = 10  # further away says little about a run
MAX_GOAL_M = 40  # a run that ends further out than this has no goal it is clearly about
GOAL_HALF_WIDTH_M = 3.66
MAX_OVERLAP = 0.3  # share of the smaller of two boxes; above it, who a box belongs to is not sure enough to count
BOX_DEPTH_M, BOX_SIDE_M = 16.5, (PITCH_WIDTH_M - 40.32) / 2  # the penalty area: this deep, and this far from the touchline


def measure_stretch(ts: np.ndarray, xy: np.ndarray) -> tuple[float, float]:
    """(average speed in km/h, scatter in metres) of positions over one stretch."""
    t = ts - ts.mean()
    vx, vy = (np.polyfit(t, xy[:, i], 1)[0] for i in (0, 1))
    rest = [xy[:, i] - np.polyval(np.polyfit(t, xy[:, i], 2), t) for i in (0, 1)]
    return 3.6 * float(np.hypot(vx, vy)), float(np.sqrt(np.mean(rest[0] ** 2 + rest[1] ** 2)))


def _stretches(ts: np.ndarray, interval: float):
    need = max(5, int(np.floor(MIN_FILL * (round(WINDOW_S / interval) + 1))))
    for i in range(len(ts)):
        j = int(np.searchsorted(ts, ts[i] + WINDOW_S + interval * 0.25))
        if j - i >= need and ts[j - 1] - ts[i] >= WINDOW_S - interval * 0.75 and np.diff(ts[i:j]).max() <= MAX_GAP_S:
            yield i, j


def _positions(observations: list[dict], frame_size: tuple[int, int]) -> np.ndarray:
    """(time, x, y) of every position whose box is clear of the edge of the picture."""
    w, h = frame_size
    return np.array([(o["timestamp_seconds"], *o["pitch_xy_m"]) for o in observations
                     if o.get("pitch_xy_m") and o["bbox_xyxy"][0] > EDGE_PX and o["bbox_xyxy"][2] < w - EDGE_PX
                     and o["bbox_xyxy"][3] < h - EDGE_PX], float).reshape(-1, 3)


def _is_smooth(ts: np.ndarray, xy: np.ndarray, scatter: float) -> bool:
    step = np.linalg.norm(np.diff(xy, axis=0), axis=1) / np.diff(ts)
    return scatter <= MAX_SCATTER_M and step.max() <= MAX_STEP_MPS


def pace_stretches(observations: list[dict], frame_size: tuple[int, int], interval: float) -> list[dict]:
    """Every complete 1.6 s stretch of a track segment: "running", "slower", or "uneven" when its positions can't be trusted."""
    a, out = _positions(observations, frame_size), []
    for i, j in _stretches(a[:, 0], interval):
        kmh, scatter = measure_stretch(a[i:j, 0], a[i:j, 1:])
        pace = "uneven" if not _is_smooth(a[i:j, 0], a[i:j, 1:], scatter) else "running" if kmh >= MIN_RUN_KMH else "slower"
        out.append({"start": float(a[i, 0]), "end": float(a[j - 1, 0]), "pace": pace})
    return out


def running_stretches(observations: list[dict], frame_size: tuple[int, int], interval: float) -> tuple[list[dict], str]:
    """Every stretch of one track segment that is a run and passes every check, and why there is none."""
    a = _positions(observations, frame_size)
    if not len(a):
        return [], "no_position"
    found, fast_but_rough, any_stretch = [], False, False
    for i, j in _stretches(a[:, 0], interval):
        any_stretch = True
        ts, xy = a[i:j, 0], a[i:j, 1:]
        kmh, scatter = measure_stretch(ts, xy)
        if kmh < MIN_RUN_KMH:
            continue
        if not _is_smooth(ts, xy, scatter):
            fast_but_rough = True
            continue
        found.append({"exact": kmh, "start_seconds": round(float(ts[0]), 3), "end_seconds": round(float(ts[-1]), 3),
                      "scatter_m": round(scatter, 2), "from": xy[0], "to": xy[-1]})
    if found:
        return found, "reported"
    return [], "uneven_positions" if fast_but_rough else "not_running" if any_stretch else "too_short"


def area_of(xy) -> str:
    """The part of the pitch a position is in. Which way a team attacks isn't known, so both ends share their names."""
    x, y = float(xy[0]), float(xy[1])
    if not (0 <= x <= PITCH_LENGTH_M and 0 <= y <= PITCH_WIDTH_M):
        return "off_the_pitch"
    wide = y < BOX_SIDE_M or y > PITCH_WIDTH_M - BOX_SIDE_M
    if min(x, PITCH_LENGTH_M - x) <= BOX_DEPTH_M and not wide:
        return "penalty_area"
    return "wing" if wide else "middle"


def opponent_within(run: dict, team: str | None, shot_id: str, track_rows: list[dict], interval: float) -> int | None:
    """Metres within which an opponent was when the run started, or None when that isn't known or is too far to matter.

    The distance to the nearest tracked person in the other kit, plus room for the error of both positions, rounded up.
    Somebody SportIQ missed can only have been closer, so this is worded as "within", never as "the nearest".
    """
    other = {"team_a": "team_b", "team_b": "team_a"}.get(team or "")
    gaps = [float(np.hypot(*(np.array(o["pitch_xy_m"], float) - run["from"])))
            for r in track_rows if other and r.get("stable") and r["shot_id"] == shot_id and r.get("team_cluster") == other
            for o in r["observations"] if o.get("pitch_xy_m") and abs(o["timestamp_seconds"] - run["start_seconds"]) < interval / 2]
    within = ceil(min(gaps) + sqrt(2) * POSITION_ERROR_M) if gaps else None
    return within if within is not None and within <= MAX_OPPONENT_M else None


def overlap(a, b) -> float:
    """How much of the smaller of two boxes is covered by the other one."""
    wide, high = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return wide * high / smaller if wide > 0 and high > 0 and smaller > 0 else 0.0


def kept_up(found: list[dict], run: dict) -> tuple[float, float]:
    """When the run began, and for how many seconds it was kept up: every part of them lies in a 1.6 s stretch that is itself a run and passed every check.

    A lower limit, because a track segment can end, or a check can fail, while the person runs on.
    """
    start, end = run["start_seconds"], run["end_seconds"]
    for s in sorted(found, key=lambda s: s["start_seconds"]):
        if start < s["start_seconds"] < end:
            end = max(end, s["end_seconds"])
    for s in sorted(found, key=lambda s: -s["end_seconds"]):
        if start < s["end_seconds"] < end:
            start = min(start, s["start_seconds"])
    return start, round(end - start, 1)


def goal_distances(run: dict) -> tuple[int, int] | None:
    """Metres to the goal at the start and at the end of the run, for the goal nearest to where it ended."""
    x = 0.0 if run["to"][0] < PITCH_LENGTH_M / 2 else PITCH_LENGTH_M
    first, last = (float(np.hypot(p[0] - x, max(0.0, abs(p[1] - PITCH_WIDTH_M / 2) - GOAL_HALF_WIDTH_M))) for p in (run["from"], run["to"]))
    return (int(round(first)), int(round(last))) if last <= MAX_GOAL_M else None


def usable_shots(shot_rows: list[dict], sample_fps: float) -> tuple[set[str], str]:
    """Shots whose calibration is good enough for speeds and positions, and the status when there are none."""
    calib = {s["shot_id"]: s.get("pitch_calibration") or {} for s in shot_rows}
    placed = {k for k, c in calib.items() if c.get("status") == "calibrated"}
    checked = {k for k in placed if calib[k].get("fit_check") == "checked"}
    if not checked:
        return set(), "requires_checked_calibration" if placed else "requires_pitch_calibration"
    close = {k for k in checked if max(calib[k].get("reprojection_error") or 0.0, calib[k].get("holdout_error") or 0.0) <= MAX_CALIBRATION_ERROR_M}
    if not close:
        return set(), "requires_closer_calibration"
    return (close, "available") if sample_fps >= 5.0 else (set(), "requires_5_pictures_a_second")


def find_runs(track_rows: list[dict], shot_rows: list[dict], frame_size: tuple[int, int], sample_fps: float) -> dict:
    """Metric block for the results: at most one run per track segment, fastest first."""
    out = {
        "value": None, "unit": "km/h", "method": METHOD, "window_seconds": WINDOW_S,
        "definition": f"Average speed over the fastest {WINDOW_S} s of a track segment, on shots with a checked pitch "
                      "calibration. One player can have several segments. Not a top speed for the match.",
    }
    usable, status = usable_shots(shot_rows, sample_fps)
    if not usable:
        return {**out, "status": status}
    runs, why = [], Counter()
    for r in track_rows:
        if not r.get("stable") or r["shot_id"] not in usable:
            continue
        found, reason = running_stretches(r["observations"], frame_size, 1.0 / sample_fps)
        why[reason] += 1
        if found:
            run = max(found, key=lambda s: s["exact"])
            goal = goal_distances(run)
            since, seconds = kept_up(found, run)
            runs.append({
                "track_id": r["track_id"], "shot_id": r["shot_id"], "team_cluster": r.get("team_cluster"),
                **{k: run[k] for k in ("start_seconds", "end_seconds", "scatter_m")}, "speed_kmh": int(round(run["exact"])),
                # Straight from the first position of these 1.6 s to the last. Not a distance covered in the clip.
                "moved_m": int(round(float(np.hypot(*(run["to"] - run["from"]))))),
                "start_area": area_of(run["from"]), "end_area": area_of(run["to"]),
                "opponent_within_m": opponent_within(run, r.get("team_cluster"), r["shot_id"], track_rows, 1.0 / sample_fps),
                "goal_from_m": goal[0] if goal else None, "goal_to_m": goal[1] if goal else None,
                "kept_up_from": since, "kept_up_seconds": seconds,
            })
    runs.sort(key=lambda r: (-r["speed_kmh"], r["start_seconds"], r["track_id"]))
    out["left_out"] = {k: why[k] for k in ("not_running", "too_short", "uneven_positions", "no_position") if why[k]}
    return {**out, "value": runs or None, "status": "available" if runs else "no_clear_run"}
