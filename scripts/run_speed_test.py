"""Check SportIQ's running speeds against a second measurement of the same runs (Amendment 23).

Nobody published how fast these players ran, so this can't compare with a known speed. It measures each reported
run again in a way that shares as little as possible with the app:

  the map   the app fits the pitch once and carries it along with the camera; here the painted lines are measured
            again in every picture
  the feet  the app uses the bottom of the detector's box; here the person is cut out from the grass by colour,
            and the box only says which person to look at

Both use the same pictures, so a fault in the footage, or a pitch that is not 105 x 68 m, would not show.
One clip, one camera and one match: this is a check of the method, not an accuracy figure for other footage.

Usage (from repo root, with the CV service's venv, after scripts/fetch_demo_clips.py):
  services/cv/.venv/Scripts/python scripts/run_speed_test.py

Writes docs/evaluation_run_speed.json. Pictures of each measured run go to the git-ignored data/run_speed/.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "cv"))

from app.config import PIPELINE_VERSION, load_settings  # noqa: E402
from app.pipeline.media import inspect_media  # noqa: E402
from app.pipeline.insights import pace_timeline  # noqa: E402
from app.pipeline.runs import MAX_CALIBRATION_ERROR_M, MIN_RUN_KMH, goal_distances, measure_stretch  # noqa: E402
from app.storage.repository import Repository, new_id  # noqa: E402
from app.worker import process_one  # noqa: E402

CLIP = ROOT / "data" / "demo_clips" / "wc22_valencia.webm"
OUT = ROOT / "docs" / "evaluation_run_speed.json"
CHECKS = ROOT / "data" / "run_speed"
START_S, STEP = 14.0, 5  # the picture the lines were first read in; every fifth picture is analysed (25 -> 5 a second)
K = 1920 / 812
# Rough ends of the painted lines at 14.0 s, read off the picture by eye. The script then fits the lines themselves.
ROUGH = {k: np.array(v, float) * K for k, v in {
    "goal": [(125, 90), (14, 352)], "touch": [(145, 71), (715, 62)], "pen_far": [(120, 124), (305, 122)],
    "pen_front": [(315, 132), (301, 345)], "pen_near": [(25, 360), (290, 355)], "six_far": [(95, 174), (157, 174)],
    "six_front": [(161, 182), (136, 270)], "six_near": [(52, 279), (126, 278)], "half": [(733, 68), (805, 175)]}.items()}
# The same lines on the pitch, in metres
LINES = {"goal": [(0, 2.5), (0, 54)], "touch": [(1, 0), (51, 0)], "pen_far": [(1, 13.84), (15.6, 13.84)],
         "pen_front": [(16.5, 14.8), (16.5, 53)], "pen_near": [(1, 54.16), (15.6, 54.16)],
         "six_far": [(.7, 24.84), (5, 24.84)], "six_front": [(5.5, 25.8), (5.5, 42)], "six_near": [(.7, 43.16), (5, 43.16)],
         "half": [(52.5, 1), (52.5, 20)]}
CROSSINGS = {"corner": ("goal", "touch", 0, 0), "pen_goal_far": ("goal", "pen_far", 0, 13.84),
             "pen_far": ("pen_front", "pen_far", 16.5, 13.84), "pen_near": ("pen_front", "pen_near", 16.5, 54.16),
             "pen_goal_near": ("goal", "pen_near", 0, 54.16), "six_goal_far": ("goal", "six_far", 0, 24.84),
             "six_far": ("six_front", "six_far", 5.5, 24.84), "six_near": ("six_front", "six_near", 5.5, 43.16),
             "six_goal_near": ("goal", "six_near", 0, 43.16), "half_touch": ("half", "touch", 52.5, 0)}
CALIBRATE_WITH = ("corner", "pen_far", "pen_near", "pen_goal_near", "half_touch")  # the rest are held out


# ------------------------------------------------------------------ the map, from the painted lines
def fit_line(bright: np.ndarray, p: np.ndarray, q: np.ndarray, reach: float, n: int = 60) -> np.ndarray | None:
    """The straight painted line nearest to p-q, as (a, b, c) with ax + by + c = 0."""
    d = (q - p) / np.linalg.norm(q - p)
    across, off, pts = np.array([-d[1], d[0]]), np.arange(-reach, reach + .01, .5), []
    for s in np.linspace(0, 1, n):
        c = p + (q - p) * s
        xy = (c + off[:, None] * across).astype(np.float32)
        v = cv2.remap(bright, xy[:, 0].reshape(1, -1), xy[:, 1].reshape(1, -1), cv2.INTER_LINEAR)[0]
        ridge = v - np.maximum(np.roll(v, 8), np.roll(v, -8))
        ridge[:8] = ridge[-8:] = -1
        i = int(ridge.argmax())
        near = slice(max(0, i - 3), i + 4)
        w = np.clip(v[near] - np.median(v), 0, None)
        if ridge[i] > 14 and w.sum() > 0:
            pts.append(c + across * (off[near] * w).sum() / w.sum())
    if len(pts) < n * .35:
        return None
    pts, best, rng = np.array(pts), None, np.random.default_rng(0)
    for _ in range(200):
        a, b = pts[rng.choice(len(pts), 2, replace=False)]
        u, length = b - a, np.linalg.norm(b - a)
        if length < 20:
            continue
        on = np.abs((pts - a) @ np.array([-u[1], u[0]]) / length) < 1.0
        if best is None or on.sum() > best.sum():
            best = on
    if best is None or best.sum() < n * .3:
        return None
    vx, vy, x, y = cv2.fitLine(pts[best].astype(np.float32), cv2.DIST_L2, 0, .01, .01).ravel()
    return np.array([-vy, vx, vy * x - vx * y])


def crossings(img: np.ndarray, rough: dict, reach: float) -> dict:
    bright = img.min(axis=2).astype(np.float32)
    lines = {k: fit_line(bright, *v, reach) for k, v in rough.items()}
    out = {}
    for name, (a, b, x, y) in CROSSINGS.items():
        if lines.get(a) is not None and lines.get(b) is not None:
            p = np.cross(lines[a], lines[b])
            out[name] = (p[:2] / p[2], (x, y))
    return out


def fit_map(found: dict):
    img, pitch = (np.array([v[i] for v in found.values()], float) for i in (0, 1))
    H, _ = cv2.findHomography(img, pitch, cv2.RANSAC, .35)
    if H is None:
        return None, np.inf
    return H, float(np.median(np.linalg.norm(cv2.perspectiveTransform(img[:, None], H)[:, 0] - pitch, axis=1)))


def measure_maps(pictures: list[np.ndarray]) -> tuple[list[np.ndarray | None], dict]:
    """Picture -> pitch for every picture, each from its own painted lines, starting at START_S and working outwards."""
    first = round(START_S * 25 / STEP)
    start = crossings(pictures[first], ROUGH, 9)
    H0, _ = fit_map(start)
    maps: list[np.ndarray | None] = [None] * len(pictures)
    small = [cv2.GaussianBlur(cv2.cvtColor(cv2.resize(p, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY),
                              (5, 5), 0).astype(np.float32)[:, 120:] for p in pictures]  # without the channel logo
    window = cv2.createHanningWindow((840, 540), cv2.CV_32F)

    def attempt(img, guess, reach):
        rough = {}
        for k, v in LINES.items():
            p, q = cv2.perspectiveTransform(np.array(v, float)[:, None], np.linalg.inv(guess))[:, 0]
            s = [s for s in np.linspace(0, 1, 80) if 3 < (p + s * (q - p))[0] < 1916 and 3 < (p + s * (q - p))[1] < 1076]
            if len(s) > 25:
                rough[k] = np.array([p + s[0] * (q - p), p + s[-1] * (q - p)])
        found = crossings(img, rough, reach)
        return fit_map(found) if len(found) >= 6 else (None, np.inf)

    for order in (range(first, len(pictures)), range(first - 1, -1, -1)):
        last, before = H0, first
        for i in order:
            (dx, dy), _ = cv2.phaseCorrelate(small[before], small[i], window)
            moved = last @ np.array([[1, 0, -2 * dx], [0, 1, -2 * dy], [0, 0, 1.0]])
            last = moved
            for guess, reach in ((moved, 9), (moved, 16), (moved, 28)):
                H, _ = attempt(pictures[i], guess, reach)
                if H is None:
                    continue
                H, err = attempt(pictures[i], H, 9)  # measure again, close to the lines just fitted
                if H is not None and err < .15:
                    maps[i] = last = H
                    break
            before = i
    return maps, start


# ------------------------------------------------------------------ the feet, from the person's outline
def cut_out_feet(img: np.ndarray, box) -> tuple[np.ndarray, np.ndarray] | None:
    """(point on the ground, outline mask) of the person in the box, or None when they can't be told apart."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    X0, Y0, X1, Y1 = (int(max(0, x0 - .7 * w)), int(max(0, y0 - .25 * h)), int(min(img.shape[1], x1 + .7 * w)), int(min(img.shape[0], y1 + .3 * h)))
    lab = cv2.cvtColor(cv2.GaussianBlur(img[Y0:Y1, X0:X1], (0, 0), .8), cv2.COLOR_BGR2LAB).astype(np.float32)
    rim = np.ones(lab.shape[:2], bool)
    rim[int(max(0, y0 - Y0)):int(y1 - Y0), int(max(0, x0 - X0)):int(x1 - X0)] = False
    grass = np.median(lab[rim], axis=0)
    person = (np.linalg.norm((lab - grass) * (.6, 1.4, 1.4), axis=2) > 17).astype(np.uint8)
    person = cv2.morphologyEx(person, cv2.MORPH_CLOSE, np.ones((5, 3), np.uint8))
    n, labels, stats, centres = cv2.connectedComponentsWithStats(person)
    inside = labels[int(max(0, y0 - Y0)):int(y1 - Y0), int(max(0, x0 - X0)):int(x1 - X0)]
    share = np.bincount(inside.ravel(), minlength=n)
    share[0] = 0
    k = int(share.argmax())
    if share[k] == 0 or stats[k, cv2.CC_STAT_WIDTH] > 1.7 * w or not .55 * h < stats[k, cv2.CC_STAT_HEIGHT] < 1.35 * h:
        return None  # merged with somebody else or with a line, or only part of a person
    ys = np.nonzero(labels == k)[0]
    return np.array([X0 + centres[k][0], Y0 + np.percentile(ys, 98.5)]), labels == k


# ------------------------------------------------------------------ clicking the pitch points less exactly
def click_error(calibration: dict, runs: list[dict], tracks: dict, pixels: float, tries: int = 300) -> dict:
    """How much the speeds change when every pitch point is clicked this many pixels off (1 SD each way)."""
    img, pitch = (np.array(calibration[k], float) for k in ("image_points", "pitch_points"))
    exact, rng, change, refused = cv2.findHomography(img, pitch)[0], np.random.default_rng(0), [], 0
    for _ in range(tries):
        H = cv2.findHomography(img + rng.normal(0, pixels, img.shape), pitch)[0]
        moved = cv2.perspectiveTransform(img[:, None], H)[:, 0]
        if np.linalg.norm(cv2.perspectiveTransform(img[:, None], exact)[:, 0] - moved, axis=1).mean() > MAX_CALIBRATION_ERROR_M:
            refused += 1
            continue
        # The app carries the calibration along with the camera, so a different fit bends the whole pitch the same way.
        bend = H @ np.linalg.inv(exact)
        for run in runs:
            obs = [o for o in tracks[run["track_id"]]["observations"]
                   if o["pitch_xy_m"] and run["start_seconds"] - 1e-3 <= o["timestamp_seconds"] <= run["end_seconds"] + 1e-3]
            ts, xy = np.array([o["timestamp_seconds"] for o in obs]), np.array([o["pitch_xy_m"] for o in obs], float)
            change.append(abs(measure_stretch(ts, cv2.perspectiveTransform(xy[:, None], bend)[:, 0])[0] - measure_stretch(ts, xy)[0]))
    return {"pixels": pixels, "median_kmh": round(float(np.median(change)), 1), "p95_kmh": round(float(np.percentile(change, 95)), 1),
            "refused_as_too_rough": f"{refused} of {tries}"}


def still_running(run: dict, track: dict, place) -> dict | None:
    """Every 1.6 s of a kept-up run measured again: how many there are, and how many are a run in the second measurement too."""
    near = [o["timestamp_seconds"] for o in track["observations"] if o["pitch_xy_m"]]
    whole = [t for t in near if run["kept_up_from"] - 1e-3 <= t <= run["kept_up_from"] + run["kept_up_seconds"] + .05]
    seen = [(t, p) for t in whole if (p := place(track["track_id"], t)) is not None]
    speeds = []
    for a, _ in seen:
        part = [(t, p) for t, p in seen if a - 1e-3 <= t <= a + 1.6 + 1e-3]
        if len(part) >= 6 and part[-1][0] - a >= 1.35:
            speeds.append(measure_stretch(np.array([t for t, _ in part]), np.array([p for _, p in part]))[0])
    return {"stretches": len(speeds), "also_a_run": sum(v >= MIN_RUN_KMH for v in speeds), "slowest_kmh": round(min(speeds), 1)} if speeds else None


# ------------------------------------------------------------------ main
def main() -> dict:
    if not CLIP.exists():
        raise SystemExit("The World Cup demo clip is not here; run scripts/fetch_demo_clips.py first.")
    cap, pictures, k = cv2.VideoCapture(str(CLIP)), [], 0
    while cap.grab():
        if k % STEP == 0:
            pictures.append(cap.retrieve()[1])
        k += 1
    maps, start = measure_maps(pictures)
    held = [n for n in start if n not in CALIBRATE_WITH]
    points = lambda names, i: [[round(float(v), 2) for v in start[n][i]] for n in names]  # noqa: E731
    calibration = {"t": START_S, "image_points": points(CALIBRATE_WITH, 0), "pitch_points": points(CALIBRATE_WITH, 1),
                   "holdout_image_points": points(held, 0), "holdout_pitch_points": points(held, 1)}

    work = Path(tempfile.mkdtemp(prefix="sportiq-runs-"))
    settings = replace(load_settings(), data_dir=work / "data", embedded_worker=False)
    repo = Repository(settings.data_dir)
    vid = new_id("vid")
    dest = repo.video_path(vid, "webm")
    shutil.copyfile(CLIP, dest)
    repo.create_video(vid, CLIP.name, "webm", inspect_media(dest).to_dict())
    aid = repo.create_analysis(vid, {"sample_fps": 5.0, "detector_confidence": .35, "enable_pitch_calibration": True,
                                     "pitch_calibrations_by_time": [calibration], "calibration_source": "user",
                                     "enable_jersey_numbers": False, "enable_broadcast_render": False})["id"]
    process_one(repo, settings)
    res = repo.load_results(aid)
    if res is None:
        raise SystemExit(f"analysis did not complete: {repo.get_analysis(aid)}")
    shutil.rmtree(work, ignore_errors=True)

    metric, tracks = res["metrics"]["runs"], {t["track_id"]: t for t in res["tracks"]}
    CHECKS.mkdir(parents=True, exist_ok=True)
    rows = []

    def place(track_id: str, t: float):
        """Where the second measurement puts this person at time t, or None."""
        o = next((o for o in tracks[track_id]["observations"] if abs(o["timestamp_seconds"] - t) < .05), None)
        i = round((t - .014) * 25 / STEP)
        found = cut_out_feet(pictures[i], o["bbox_xyxy"]) if o and maps[i] is not None else None
        return None if found is None else cv2.perspectiveTransform(found[0][None, None], maps[i])[0, 0]

    for run in metric["value"] or []:
        ts, xy, ours, strip, moved = [], [], [], [], None
        for o in tracks[run["track_id"]]["observations"]:
            t = o["timestamp_seconds"]
            if not run["start_seconds"] - 1e-3 <= t <= run["end_seconds"] + 1e-3:
                continue
            i = round((t - .014) * 25 / STEP)
            found = cut_out_feet(pictures[i], o["bbox_xyxy"]) if maps[i] is not None else None
            x, y = (int(v) for v in o["footpoint_image_xy"])
            crop = pictures[i][max(0, y - 110):y + 40, max(0, x - 60):x + 60].copy()
            if found is not None:
                cv2.circle(crop, (int(found[0][0] - max(0, x - 60)), int(found[0][1] - max(0, y - 110))), 3, (255, 0, 255), -1)
                ts.append(t)
                xy.append(cv2.perspectiveTransform(found[0][None, None], maps[i])[0, 0])
                ours.append(o["pitch_xy_m"])
            strip.append(cv2.resize(cv2.copyMakeBorder(crop, 0, 150 - crop.shape[0], 0, 120 - crop.shape[1], cv2.BORDER_CONSTANT), (240, 300)))
        cv2.imwrite(str(CHECKS / f"{run['track_id']}.jpg"), np.hstack(strip))
        row = {**{k: run[k] for k in ("track_id", "team_cluster", "start_seconds", "end_seconds")}, "sportiq_kmh": run["speed_kmh"],
               "pictures": len(strip), "pictures_measured_again": len(ts), "second_measurement_kmh": None}
        if len(ts) >= 6 and ts[-1] - ts[0] >= 1.15:
            again, scatter = measure_stretch(np.array(ts), np.array(xy))
            same, _ = measure_stretch(np.array(ts), np.array(ours, float))  # SportIQ's own positions, same pictures
            row |= {"second_measurement_kmh": round(again, 1), "second_scatter_m": round(scatter, 2),
                    "sportiq_same_pictures_kmh": round(same, 1), "difference_kmh": round(same - again, 1)}
            whole = abs(ts[0] - run["start_seconds"]) < .01 and abs(ts[-1] - run["end_seconds"]) < .01
            moved = round(float(np.linalg.norm(xy[-1] - xy[0])), 1) if whole else None  # needs the first and last picture
        # Metres to the goal and how long the run was kept up, measured again.
        first, last = place(run["track_id"], run["start_seconds"]), place(run["track_id"], run["end_seconds"])
        goal = goal_distances({"from": first, "to": last}) if first is not None and last is not None else None
        row |= {"sportiq_goal_m": [run["goal_from_m"], run["goal_to_m"]], "second_measurement_goal_m": list(goal) if goal else None,
                "sportiq_kept_up_s": run["kept_up_seconds"], "second_measurement_kept_up": still_running(run, tracks[run["track_id"]], place)}
        rows.append({**row, "sportiq_moved_m": run["moved_m"], "second_measurement_moved_m": moved})
    again = [r for r in rows if "difference_kmh" in r]
    diffs = [abs(r["difference_kmh"]) for r in again]
    shown = [round(abs(r["sportiq_kmh"] - r["second_measurement_kmh"]), 1) for r in again]
    metres = [round(abs(r["sportiq_moved_m"] - r["second_measurement_moved_m"]), 1) for r in rows if r["second_measurement_moved_m"] is not None]
    goals = [abs(a - b) for r in rows if r["second_measurement_goal_m"] and r["sportiq_goal_m"][0] is not None
             for a, b in zip(r["sportiq_goal_m"], r["second_measurement_goal_m"])]
    kept = [r["second_measurement_kept_up"] for r in rows if r["second_measurement_kept_up"]]
    # The people behind "x of y were running", each measured again over the same moment.
    insights = res["metrics"]["insights"]["value"] or []
    contrast, people = next((v for v in insights if v["kind"] == "more_running"), None), []
    if contrast:
        t0 = contrast["timestamp_seconds"]
        frame = pictures[0].shape[1], pictures[0].shape[0]
        kits = next(v for (_, t), v in pace_timeline(res["tracks"], {contrast["shot_id"]}, frame, 5.0).items() if abs(t - t0) < .01)
        for kit, tid, running in ((k, tid, v) for k, who in kits.items() for tid, v in who.items()):
            times = [o["timestamp_seconds"] for o in tracks[tid]["observations"] if abs(o["timestamp_seconds"] - t0) <= 1.61]
            seen = [(t, p) for t in times if (p := place(tid, t)) is not None]
            parts = [[(t, p) for t, p in seen if a - 1e-3 <= t <= a + 1.6 + 1e-3] for a, _ in seen if a <= t0 + 1e-3 and a + 1.6 >= t0 - 1e-3]
            speeds = [measure_stretch(np.array([t for t, _ in q]), np.array([p for _, p in q]))[0] for q in parts if len(q) >= 6 and q[-1][0] - q[0][0] >= 1.35]
            people.append({"track_id": tid, "team_cluster": kit, "running": running, "second_measurement_kmh": round(max(speeds), 1) if speeds else None})
    pair, pair_again = next((v for v in insights if v["kind"] == "ran_together"), None), None
    if pair:
        times = [o["timestamp_seconds"] for o in tracks[pair["track_ids"][0]]["observations"]
                 if pair["timestamp_seconds"] - .01 <= o["timestamp_seconds"] <= pair["timestamp_seconds"] + pair["seconds"] + .01]
        both = [(a, b) for a, b in ([place(k, t) for k in pair["track_ids"]] for t in times) if a is not None and b is not None]
        pair_again = {"said_within_m": pair["within_m"], "largest_gap_m": round(max(float(np.linalg.norm(a - b)) for a, b in both), 1),
                      "pictures": f"{len(both)} of {len(times)}"} if both else None
    checked = [p for p in people if p["second_measurement_kmh"] is not None]
    # The pictures behind every "at least" number, for a person to count in.
    for team, kinds in (res["metrics"]["moments"]["value"] or {}).items():
        for kind, m in kinds.items():
            if m:
                cv2.imwrite(str(CHECKS / f"{team}_{kind}.jpg"), pictures[round((m["timestamp_seconds"] - .014) * 25 / STEP)])
    out = {
        "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pipeline_version": PIPELINE_VERSION,
        "method": metric["method"], "clip": CLIP.name, "detector": res["analysis"]["model_name"],
        "pictures": len(pictures), "pictures_with_lines_measured": sum(m is not None for m in maps),
        "runs_reported": len(rows), "runs_measured_again": len(diffs), "left_out": metric.get("left_out"),
        # On the pictures both could measure; then the whole number SportIQ shows, which can use one or two pictures more.
        "difference_same_pictures_kmh": {"median": round(float(np.median(diffs)), 1), "largest": max(diffs)} if diffs else None,
        "difference_from_the_speed_shown_kmh": {"median": round(float(np.median(shown)), 1), "largest": max(shown)} if shown else None,
        "difference_in_metres_moved": {"runs": len(metres), "median": round(float(np.median(metres)), 1), "largest": max(metres)} if metres else None,
        "difference_in_metres_to_goal": {"distances": len(goals), "largest": max(goals)} if goals else None,
        "kept_up_stretches_that_are_also_a_run": f"{sum(k['also_a_run'] for k in kept)} of {sum(k['stretches'] for k in kept)}, in {len(kept)} of {len(rows)} runs",
        "insights": insights,
        "running_or_not_confirmed": f"{sum((p['second_measurement_kmh'] >= MIN_RUN_KMH) == p['running'] for p in checked)} of {len(checked)} measured again, {len(people)} counted",
        "long_run_measured_again": next(({"said_at_least_s": v["seconds"], **(r["second_measurement_kept_up"] or {})} for v in insights if v["kind"] == "long_run"
                                         for r in rows if r["track_id"] == v["track_id"]), None),
        "people_counted": people, "pair_measured_again": pair_again,
        "moments": res["metrics"]["moments"]["value"],
        "if_the_pitch_is_clicked_less_exactly": [click_error(calibration, metric["value"] or [], tracks, p) for p in (3, 6)],
        "runs": rows,
        "limits": "One clip and one calibration. The second measurement uses the same pictures and the same pitch size, "
                  "so it checks the method and is not a comparison with a known speed.",
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
