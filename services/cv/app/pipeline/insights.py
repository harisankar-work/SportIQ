"""What the measured runs say about the clip, as a few checked facts (Amendments 26 and 27).

Nothing new is measured here: each insight combines numbers from runs.py and is left out when they can't carry it. Every
"x of y" is about the people who could be measured, never about the whole team, and says so wherever it is shown.
Left out on purpose: how many were running before and after a marked moment (people standing close together are often missed,
so the two counts are of different people), who started to run first (a track segment can begin in the middle of a run) and how far
a runner got from the nearest opponent (somebody SportIQ missed may have been nearer).
"""

from __future__ import annotations

from collections import defaultdict
from math import ceil, sqrt

import numpy as np

from .runs import MAX_OVERLAP, POSITION_ERROR_M, overlap, pace_stretches, usable_shots

METHOD = "sportiq-insights 1.1.0"
TEAMS = ("team_a", "team_b")
HOLD = 3  # analysed pictures in a row
MIN_MEASURED = 5  # people of each kit whose pace is known, before the two kits are compared
MIN_RUNNERS = 3
MIN_SHARE_GAP = 0.5  # one kit's share of runners must be this much larger than the other's
MIN_TOGETHER_S = 1.6
MAX_TOGETHER_M = 10
MIN_LONG_RUN_S = 3.2  # two measured stretches of 1.6 s, one after the other
MIN_RUNS = 3  # fewer runs than this are not summed up
MIN_CLOSER_M = 2.0  # "towards the goal": nearer to it by more than the rounding and the calibration can explain


def pace_timeline(track_rows: list[dict], usable: set[str], frame_size: tuple[int, int], sample_fps: float) -> dict:
    """{(shot id, time): {kit: {track id: running or not}}} for everybody whose pace is known at that picture.

    Running: inside a 1.6 s stretch that is a run and passes every check. Not running: inside a complete, smooth stretch, and
    in none that is fast. Anybody else, and anybody whose box overlaps another, is unknown and isn't counted.
    """
    boxes = defaultdict(list)
    for r in track_rows:
        for o in r["observations"]:
            boxes[r["shot_id"], o["timestamp_seconds"]].append((r["track_id"], o["bbox_xyxy"]))
    out: dict = defaultdict(lambda: {k: {} for k in TEAMS})
    for r in track_rows:
        if not r.get("stable") or r["shot_id"] not in usable or r.get("team_cluster") not in TEAMS:
            continue
        stretches = pace_stretches(r["observations"], frame_size, 1.0 / sample_fps)
        for o in r["observations"]:
            t = o["timestamp_seconds"]
            kinds = {s["pace"] for s in stretches if s["start"] - 1e-3 <= t <= s["end"] + 1e-3}
            known = "running" in kinds or ("slower" in kinds and "uneven" not in kinds)
            if known and not any(k != r["track_id"] and overlap(b, o["bbox_xyxy"]) > MAX_OVERLAP for k, b in boxes[r["shot_id"], t]):
                out[r["shot_id"], t][r["team_cluster"]][r["track_id"]] = "running" in kinds
    return out


def _contrast(timeline: dict, interval: float) -> dict | None:
    """The moment when the two kits differed most in how many of their measured people were running."""
    best, series = None, defaultdict(list)
    for (shot_id, t), kits in sorted(timeline.items()):
        a, b = (list(kits[k].values()) for k in TEAMS)
        gap = sum(a) / len(a) - sum(b) / len(b) if min(len(a), len(b)) >= MIN_MEASURED else 0.0
        series[shot_id].append((t, gap, kits))
    for shot_id, rows in series.items():
        for i in range(len(rows) - HOLD + 1):
            part = rows[i:i + HOLD]
            gaps = [g for _, g, _ in part]
            same_kit = all(g >= MIN_SHARE_GAP for g in gaps) or all(g <= -MIN_SHARE_GAP for g in gaps)
            if not same_kit or part[-1][0] - part[0][0] > interval * (HOLD - 0.5):
                continue
            t, gap, kits = part[HOLD // 2]
            more, less = TEAMS if gap > 0 else TEAMS[::-1]
            runners = sum(kits[more].values())
            if runners >= MIN_RUNNERS and (best is None or (abs(gap), runners) > best[0]):
                best = (abs(gap), runners), {
                    "kind": "more_running", "team_cluster": more, "running": runners, "measured": len(kits[more]),
                    "other_running": sum(kits[less].values()), "other_measured": len(kits[less]),
                    "timestamp_seconds": round(t, 3), "shot_id": shot_id}
    return best[1] if best else None


def _together(runs: list[dict], tracks: dict, interval: float) -> dict | None:
    """The two runs of one kit that went on side by side the longest."""
    best = None
    for i, a in enumerate(runs):
        for b in runs[i + 1:]:
            if a["shot_id"] != b["shot_id"] or a["team_cluster"] != b["team_cluster"] or a["team_cluster"] not in TEAMS:
                continue
            start = max(a["kept_up_from"], b["kept_up_from"])
            end = min(a["kept_up_from"] + a["kept_up_seconds"], b["kept_up_from"] + b["kept_up_seconds"])
            pa, pb = ({round(o["timestamp_seconds"], 3): o["pitch_xy_m"] for o in tracks[r["track_id"]]["observations"] if o.get("pitch_xy_m")}
                      for r in (a, b))
            both = [t for t in sorted(pa.keys() & pb.keys()) if start - interval / 4 <= t <= end + interval / 4]
            if len(both) < 5 or both[-1] - both[0] < MIN_TOGETHER_S - interval / 4:
                continue
            within = ceil(max(float(np.hypot(*np.subtract(pa[t], pb[t]))) for t in both) + sqrt(2) * POSITION_ERROR_M)
            seconds = round(both[-1] - both[0], 1)
            if within <= MAX_TOGETHER_M and (best is None or (seconds, -within) > (best["seconds"], -best["within_m"])):
                best = {"kind": "ran_together", "team_cluster": a["team_cluster"], "track_ids": [a["track_id"], b["track_id"]],
                        "seconds": seconds, "within_m": within, "timestamp_seconds": both[0], "shot_id": a["shot_id"]}
    return best


def _long_run(runs: list[dict]) -> dict | None:
    """The run that could be followed for the longest. Somebody else may have run for longer: a time is only ever "at least"."""
    known = [r for r in runs if r["team_cluster"] in TEAMS and r["kept_up_seconds"] >= MIN_LONG_RUN_S]
    if not known:
        return None
    r = max(known, key=lambda r: (r["kept_up_seconds"], r["speed_kmh"]))
    return {"kind": "long_run", "team_cluster": r["team_cluster"], "track_id": r["track_id"], "seconds": r["kept_up_seconds"],
            "timestamp_seconds": r["kept_up_from"], "shot_id": r["shot_id"]}


def _where(runs: list[dict]) -> list[dict]:
    """How many of the reported runs went towards the goal, and how many ended in a penalty area."""
    out, first = [], min((r["start_seconds"] for r in runs), default=0.0)
    if len(runs) >= MIN_RUNS:
        closer = sum(r["goal_from_m"] is not None and r["goal_from_m"] - r["goal_to_m"] >= MIN_CLOSER_M for r in runs)
        inside = sum(r["end_area"] == "penalty_area" for r in runs)
        for kind, n in (("towards_goal", closer), ("ended_in_box", inside)):
            if 2 * n > len(runs):  # only worth saying when it is most of them
                out.append({"kind": kind, "runs": n, "of": len(runs), "timestamp_seconds": first})
    return out


def find_insights(track_rows: list[dict], shot_rows: list[dict], runs: dict, frame_size: tuple[int, int], sample_fps: float) -> dict:
    """Metric block for the results: the insights that hold, the most telling first."""
    out = {"value": None, "method": METHOD,
           "definition": "Facts put together from the measured runs. Counts are about the people whose pace could be measured, not the whole team."}
    usable, status = usable_shots(shot_rows, sample_fps)
    if not usable:
        return {**out, "status": status}
    interval, found = 1.0 / sample_fps, runs.get("value") or []
    value = [_contrast(pace_timeline(track_rows, usable, frame_size, sample_fps), interval),
             _together(found, {r["track_id"]: r for r in track_rows}, interval), _long_run(found), *_where(found)]
    value = [v for v in value if v]
    return {**out, "value": value or None, "status": "available" if value else "nothing_clear"}
