"""Running speeds, only where the footage can support them (Amendment 23).

A speed is the average over one 1.6 s stretch of one track segment, measured on the pitch plane of a shot whose
calibration could be checked. It is never a match top speed and never a distance covered: a highlight clip shows
moments of a match, not all of it. A stretch is only reported when the positions in it are complete, smooth and
physically possible; everything else is counted by reason and left out.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

METHOD = "sportiq-runs 1.0.0"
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


def fastest_run(observations: list[dict], frame_size: tuple[int, int], interval: float) -> tuple[dict | None, str]:
    """The fastest stretch of one track segment that passes every check, and why there is none."""
    w, h = frame_size
    rows = [(o["timestamp_seconds"], *o["pitch_xy_m"]) for o in observations
            if o.get("pitch_xy_m") and o["bbox_xyxy"][0] > EDGE_PX and o["bbox_xyxy"][2] < w - EDGE_PX
            and o["bbox_xyxy"][3] < h - EDGE_PX]
    if not rows:
        return None, "no_position"
    a = np.array(rows, float)
    best, fast_but_rough, any_stretch = None, False, False
    for i, j in _stretches(a[:, 0], interval):
        any_stretch = True
        ts, xy = a[i:j, 0], a[i:j, 1:]
        kmh, scatter = measure_stretch(ts, xy)
        if kmh < MIN_RUN_KMH:
            continue
        step = np.linalg.norm(np.diff(xy, axis=0), axis=1) / np.diff(ts)
        if scatter > MAX_SCATTER_M or step.max() > MAX_STEP_MPS:
            fast_but_rough = True
            continue
        if best is None or kmh > best["exact"]:
            best = {"exact": kmh, "start_seconds": round(float(ts[0]), 3), "end_seconds": round(float(ts[-1]), 3),
                    "scatter_m": round(scatter, 2)}
    if best is not None:
        best["speed_kmh"] = int(round(best.pop("exact")))
        return best, "reported"
    return None, "uneven_positions" if fast_but_rough else "not_running" if any_stretch else "too_short"


def find_runs(track_rows: list[dict], shot_rows: list[dict], frame_size: tuple[int, int], sample_fps: float) -> dict:
    """Metric block for the results: at most one run per track segment, fastest first."""
    out = {
        "value": None, "unit": "km/h", "method": METHOD, "window_seconds": WINDOW_S,
        "definition": f"Average speed over the fastest {WINDOW_S} s of a track segment, on shots with a checked pitch "
                      "calibration. One player can have several segments. Not a top speed for the match.",
    }
    calib = {s["shot_id"]: s.get("pitch_calibration") or {} for s in shot_rows}
    placed = {k for k, c in calib.items() if c.get("status") == "calibrated"}
    usable = {k for k in placed if calib[k].get("fit_check") == "checked"}
    if not usable:
        return {**out, "status": "requires_checked_calibration" if placed else "requires_pitch_calibration"}
    usable = {k for k in usable if max(calib[k].get("reprojection_error") or 0.0, calib[k].get("holdout_error") or 0.0) <= MAX_CALIBRATION_ERROR_M}
    if not usable:
        return {**out, "status": "requires_closer_calibration"}
    if sample_fps < 5.0:
        return {**out, "status": "requires_5_pictures_a_second"}
    runs, why = [], Counter()
    for r in track_rows:
        if not r.get("stable") or r["shot_id"] not in usable:
            continue
        run, reason = fastest_run(r["observations"], frame_size, 1.0 / sample_fps)
        why[reason] += 1
        if run:
            runs.append({"track_id": r["track_id"], "shot_id": r["shot_id"], "team_cluster": r.get("team_cluster"), **run})
    runs.sort(key=lambda r: (-r["speed_kmh"], r["start_seconds"], r["track_id"]))
    out["left_out"] = {k: why[k] for k in ("not_running", "too_short", "uneven_positions", "no_position") if why[k]}
    return {**out, "value": runs or None, "status": "available" if runs else "no_clear_run"}
