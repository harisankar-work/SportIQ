"""Evaluate the full SportIQ pipeline against the synthetic clip's ground truth.

Runs the *product* pipeline (same worker code path as the API) and reports:
  * detection precision / recall / F1 at IoU >= 0.5
  * tracking MOTA, IDF1, ID switches, mostly-tracked / mostly-lost
  * shot-boundary precision / recall / F1 within a +/- 0.5 s tolerance
  * team-colour accuracy on assigned tracks + abstention rate
  * shirt numbers: precision of reported numbers, recall on players large enough
    to read, false reads on small players, and correctness of cross-shot links
  * runtime

IMPORTANT: the synthetic clip is drawn with OpenCV. These numbers check that the
pipeline is wired correctly and catch regressions; they are NOT evidence of
accuracy on real broadcast footage. See docs/EVALUATION.md.

The reference numbers use the classical pitch-blob detector. The synthetic players
are drawn shapes, and a detector trained on photographs of people (YOLOX, the
default when its weights are installed) does not see most of them, so its run
here (--detector yolox, written to evaluation_synthetic_yolox.json) checks the
wiring only and says nothing about real footage either.

Usage (from repo root):
  services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py      # Windows
  services/cv/.venv/bin/python scripts/evaluate_synthetic.py          # macOS/Linux
  ... evaluate_synthetic.py --detector yolox                          # needs scripts/fetch_models.py
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "cv"))

from app.config import PIPELINE_VERSION, load_settings  # noqa: E402
from app.demo.synthetic import demo_analysis_config, ensure_demo_clip  # noqa: E402
from app.pipeline.media import inspect_media  # noqa: E402
from app.pipeline.insights import pace_timeline  # noqa: E402
from app.pipeline.runs import MIN_RUN_KMH, area_of, goal_distances, measure_stretch, opponent_within  # noqa: E402
from app.storage.repository import Repository, new_id  # noqa: E402
from app.worker import process_one  # noqa: E402

IOU = 0.5
CUT_TOLERANCE_S = 0.5


def iou_matrix(a, b):
    if not a or not b:
        return np.zeros((len(a), len(b)))
    A, B = np.array(a, float), np.array(b, float)
    ix1 = np.maximum(A[:, None, 0], B[None, :, 0]); iy1 = np.maximum(A[:, None, 1], B[None, :, 1])
    ix2 = np.minimum(A[:, None, 2], B[None, :, 2]); iy2 = np.minimum(A[:, None, 3], B[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    aa = (A[:, 2] - A[:, 0]) * (A[:, 3] - A[:, 1]); ab = (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1])
    return inter / (aa[:, None] + ab[None, :] - inter + 1e-9)


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return round(p, 4), round(r, 4), round(2 * p * r / (p + r) if p + r else 0.0, 4)


DETECTOR_OUTPUTS = {"pitch_blob": "evaluation_synthetic.json", "yolox": "evaluation_synthetic_yolox.json"}


def _fastest_around(who, t: float, boxes_at: dict) -> float | None:
    """The drawn player's true average speed over the fastest 1.6 s that includes this moment."""
    path = [(u, b["pitch_xy_m"]) for u in sorted(boxes_at) if abs(u - t) <= 1.61 for b in boxes_at[u] if b["gt_id"] == who]
    ts, xy = np.array([u for u, _ in path]), np.array([p for _, p in path], float)
    parts = [(ts >= a - 1e-6) & (ts <= a + 1.6 + 1e-6) for a in ts if a <= t <= a + 1.6 and a + 1.5 < ts[-1]]
    return max((measure_stretch(ts[k], xy[k])[0] for k in parts), default=None)


def _really_kept_up(run: dict, who, boxes_at: dict) -> float:
    """How many seconds the drawn player ran for, by the same rule but from the true positions."""
    path = [(t, b["pitch_xy_m"]) for t in sorted(boxes_at) for b in boxes_at[t] if b["gt_id"] == who]
    ts, xy = np.array([t for t, _ in path]), np.array([p for _, p in path], float)
    ran = set()
    for a in ts[ts + 1.6 <= ts[-1] + 1e-6]:
        k = (ts >= a - 1e-6) & (ts <= a + 1.6 + 1e-6)
        if ts[k][-1] - a > 1.5 and measure_stretch(ts[k], xy[k])[0] >= MIN_RUN_KMH:
            ran |= set(ts[k])
    near = [t for t in ts if run["start_seconds"] - 1e-3 <= t <= run["end_seconds"] + 1e-3]
    if not near or not set(near) <= ran:
        return 0.0
    first = last = int(np.searchsorted(ts, near[0]))
    while first > 0 and ts[first - 1] in ran:
        first -= 1
    while last + 1 < len(ts) and ts[last + 1] in ran:
        last += 1
    return round(float(ts[last] - ts[first]), 1)


def main(detector: str = "pitch_blob") -> dict:
    base = load_settings()
    if detector == "yolox" and not base.yolox_model_path:
        raise SystemExit("YOLOX weights are not installed; run scripts/fetch_models.py first.")
    work = Path(tempfile.mkdtemp(prefix="sportiq-eval-"))
    clip = ensure_demo_clip(work / "demo")
    truth = json.loads(next((work / "demo").glob("*.groundtruth.json")).read_text())

    settings = replace(base, data_dir=work / "data", embedded_worker=False, detector=detector, detector_fallback=None)
    repo = Repository(settings.data_dir)
    vid = new_id("vid")
    dest = repo.video_path(vid, "webm")
    shutil.copyfile(clip, dest)
    repo.create_video(vid, clip.name, "webm", inspect_media(dest).to_dict())
    # The demo generator supplies its exact pitch landmarks, as the demo button does; uploads never get these.
    cfg = {"sample_fps": 5, "detector_confidence": 0.35, "enable_team_clustering": True, **demo_analysis_config()}
    aid = repo.create_analysis(vid, cfg)["id"]
    t0 = time.perf_counter()
    process_one(repo, settings)
    runtime = time.perf_counter() - t0
    res = repo.load_results(aid)
    if res is None:
        raise SystemExit(f"analysis did not complete: {repo.get_analysis(aid)}")

    # Predictions keyed by sampled timestamp
    preds = defaultdict(list)
    for t in res["tracks"]:
        for o in t["observations"]:
            preds[round(o["timestamp_seconds"], 2)].append((t["track_id"], o["bbox_xyxy"], t["team_cluster"]))
    gt_by_t = {round(f["timestamp_seconds"], 2): f["boxes"] for f in truth["frames"]}
    eval_times = sorted({round(o_t, 2) for o_t in preds} | {t for t in gt_by_t if abs(t * 5 - round(t * 5)) < 1e-6})

    tp = fp = fn = idsw = 0
    last_match: dict[str, str] = {}
    gt_frames_seen: Counter = Counter()
    gt_frames_matched: Counter = Counter()
    pair_counts: Counter = Counter()
    pred_counts: Counter = Counter()
    team_votes: dict[str, Counter] = defaultdict(Counter)
    for t in eval_times:
        g = gt_by_t.get(t, [])
        p = preds.get(t, [])
        for b in g:
            gt_frames_seen[b["gt_id"]] += 1
        for tid, _, _ in p:
            pred_counts[tid] += 1
        M = iou_matrix([b["bbox_xyxy"] for b in g], [x[1] for x in p])
        matched = 0
        if M.size:
            r, c = linear_sum_assignment(-M)
            for i, j in zip(r, c):
                if M[i, j] < IOU:
                    continue
                matched += 1
                gid, tid = g[i]["gt_id"], p[j][0]
                gt_frames_matched[gid] += 1
                pair_counts[(gid, tid)] += 1
                if gid in last_match and last_match[gid] != tid:
                    idsw += 1
                last_match[gid] = tid
                if g[i]["team"] in {"A", "B"}:
                    team_votes[tid][g[i]["team"]] += 1
        tp += matched
        fp += len(p) - matched
        fn += len(g) - matched

    total_gt = tp + fn
    mota = 1 - (fn + fp + idsw) / total_gt if total_gt else 0.0
    # IDF1: one-to-one assignment of GT identities to predicted tracks maximising co-occurrence.
    gids = sorted(gt_frames_seen); tids = sorted(pred_counts)
    W = np.zeros((len(gids), len(tids)))
    for (g_, t_), n in pair_counts.items():
        W[gids.index(g_), tids.index(t_)] = n
    r, c = linear_sum_assignment(-W)
    idtp = float(W[r, c].sum())
    idf1 = 2 * idtp / (sum(gt_frames_seen.values()) + sum(pred_counts.values()))
    ratios = [gt_frames_matched[g_] / gt_frames_seen[g_] for g_ in gids]
    mt = sum(x >= 0.8 for x in ratios); ml = sum(x < 0.2 for x in ratios)

    # Shot boundaries
    pred_cuts = [s["start_seconds"] for s in res["shots"][1:]]
    true_cuts = truth["cuts_seconds"]
    used = set(); ctp = 0
    for pc in pred_cuts:
        hit = next((i for i, tc in enumerate(true_cuts) if i not in used and abs(pc - tc) <= CUT_TOLERANCE_S), None)
        if hit is not None:
            used.add(hit); ctp += 1

    # Team colour: majority GT kit of each assigned track
    team_map = res["metrics"]["team_activity"]
    assigned = correct = abstained = 0
    track_team = {t["track_id"]: t["team_cluster"] for t in res["tracks"] if t["stable"]}
    cluster_to_kit: dict[str, Counter] = defaultdict(Counter)
    for tid, votes in team_votes.items():
        if tid in track_team and track_team[tid] in {"team_a", "team_b"}:
            cluster_to_kit[track_team[tid]][votes.most_common(1)[0][0]] += 1
    mapping = {k: v.most_common(1)[0][0] for k, v in cluster_to_kit.items()}
    for tid, votes in team_votes.items():
        if tid not in track_team:
            continue
        if track_team[tid] in mapping:
            assigned += 1
            correct += mapping[track_team[tid]] == votes.most_common(1)[0][0]
        else:
            abstained += 1

    # Shirt numbers: each stable track is matched to the GT identity it overlaps most.
    gt_number, gt_team, gt_height = {}, {}, defaultdict(float)
    for f in truth["frames"]:
        for b in f["boxes"]:
            gt_number[b["gt_id"]] = b.get("number")
            gt_team[b["gt_id"]] = b["team"]
            gt_height[b["gt_id"]] = max(gt_height[b["gt_id"]], b["bbox_xyxy"][3] - b["bbox_xyxy"][1])
    best_gid: dict[str, str] = {}
    for (g_, t_), n in pair_counts.items():
        if t_ not in best_gid or n > pair_counts[(best_gid[t_], t_)]:
            best_gid[t_] = g_
    READABLE_PX = 80  # GT player height above which digits are >= ~10 px tall
    num_reported = num_correct = readable = readable_correct = small_reads = 0
    for t in res["tracks"]:
        if not t["stable"] or t["track_id"] not in best_gid:
            continue
        gid = best_gid[t["track_id"]]
        big = gt_height[gid] >= READABLE_PX and gt_number.get(gid) is not None
        value = t["jersey_number"]["value"]
        readable += big
        if value is not None:
            num_reported += 1
            num_correct += value == gt_number.get(gid)
            readable_correct += big and value == gt_number.get(gid)
            small_reads += not big
    # Pitch projection: calibration on one frame per shot + optical-flow camera tracking.
    pitch_err = []
    projected = total_obs = 0
    for t in res["tracks"]:
        for o in t["observations"]:
            total_obs += 1
            g = gt_by_t.get(round(o["timestamp_seconds"], 2), [])
            if not g:
                continue
            ious = iou_matrix([o["bbox_xyxy"]], [b["bbox_xyxy"] for b in g])[0]
            j = int(np.argmax(ious))
            if ious[j] < IOU:
                continue
            if o["pitch_xy_m"] is None:
                continue
            projected += 1
            pitch_err.append(float(np.linalg.norm(np.subtract(o["pitch_xy_m"], g[j]["pitch_xy_m"]))))
    # The clip's players move along known paths, so every reported run has a true average speed.
    boxes_at = {round(f["timestamp_seconds"], 2): f["boxes"] for f in truth["frames"]}
    run_errors, runs_on_one_player, metre_errors, within, goal_errors, kept = [], 0, [], [], [], []
    for run in res["metrics"]["runs"]["value"] or []:
        track = next(t for t in res["tracks"] if t["track_id"] == run["track_id"])
        stretch = [(round(o["timestamp_seconds"], 2), o["pitch_xy_m"]) for o in track["observations"]
                   if o["pitch_xy_m"] and run["start_seconds"] - 1e-3 <= o["timestamp_seconds"] <= run["end_seconds"] + 1e-3]
        nearest = [min(boxes_at[t], key=lambda b: np.linalg.norm(np.subtract(b["pitch_xy_m"], xy)))["gt_id"] for t, xy in stretch]
        who = max(set(nearest), key=nearest.count)
        runs_on_one_player += nearest.count(who) == len(nearest)
        path = [(t, b["pitch_xy_m"]) for t, _ in stretch for b in boxes_at[t] if b["gt_id"] == who]
        true_kmh, _ = measure_stretch(np.array([t for t, _ in path]), np.array([p for _, p in path], float))
        run_errors.append(abs(run["speed_kmh"] - true_kmh))
        metre_errors.append(abs(run["moved_m"] - float(np.linalg.norm(np.subtract(path[-1][1], path[0][1])))))
        if run["goal_from_m"] is not None:
            true_goal = goal_distances({"from": np.array(path[0][1], float), "to": np.array(path[-1][1], float)})
            goal_errors += [abs(run["goal_from_m"] - true_goal[0]), abs(run["goal_to_m"] - true_goal[1])] if true_goal else []
        kept.append((run["kept_up_seconds"], _really_kept_up(run, who, boxes_at)))
    # "An opponent was within N metres": too few runs start near one, so the rule is checked at every tracked position.
    for track in (t for t in res["tracks"] if t["stable"]):
        for o in track["observations"]:
            t = round(o["timestamp_seconds"], 2)
            if not o["pitch_xy_m"] or t not in boxes_at:
                continue
            said = opponent_within({"from": np.array(o["pitch_xy_m"], float), "start_seconds": o["timestamp_seconds"]},
                                   track["team_cluster"], track["shot_id"], res["tracks"], 0.2)
            me = min(boxes_at[t], key=lambda b: np.linalg.norm(np.subtract(b["pitch_xy_m"], o["pitch_xy_m"])))
            others = [b for b in boxes_at[t] if {b["team"], me["team"]} == {"A", "B"}]
            if said is not None and others:
                within.append(bool(min(np.linalg.norm(np.subtract(b["pitch_xy_m"], me["pitch_xy_m"])) for b in others) <= said))
    # Insights: whether each person called running, or not running, really was; and whether a pair stayed as near as said.
    usable = {s["shot_id"] for s in res["shots"] if s["pitch_calibration"]["status"] == "calibrated"}
    pace: Counter = Counter()
    where_at = {t["track_id"]: {round(o["timestamp_seconds"], 2): o["pitch_xy_m"] for o in t["observations"] if o["pitch_xy_m"]} for t in res["tracks"]}

    def drawn(tid: str, t: float):
        """The drawn player nearest to where this track segment was."""
        return min(boxes_at[t], key=lambda b: np.linalg.norm(np.subtract(b["pitch_xy_m"], where_at[tid][t])))["gt_id"]

    for (_, t), kits in pace_timeline(res["tracks"], usable, (1280, 720), 5.0).items():
        t = round(t, 2)
        for tid, running in ((k, v) for kit in kits.values() for k, v in kit.items()):
            if t not in boxes_at or t not in where_at[tid]:
                continue
            fastest = _fastest_around(drawn(tid, t), t, boxes_at)
            if fastest is not None:
                near_limit = abs(fastest - MIN_RUN_KMH) <= 1.5
                pace["near the limit" if near_limit else "clear", (fastest >= MIN_RUN_KMH) == running] += 1
    insights = res["metrics"]["insights"]["value"] or []
    pair, pair_true = next((v for v in insights if v["kind"] == "ran_together"), None), None
    if pair:
        t0 = round(pair["timestamp_seconds"], 2)
        ids = [drawn(k, t0) for k in pair["track_ids"]]
        spots = [[b["pitch_xy_m"] for i in ids for b in boxes_at[t] if b["gt_id"] == i] for t in boxes_at if t0 - 0.01 <= t <= t0 + pair["seconds"] + 0.01]
        pair_true = round(max(float(np.linalg.norm(np.subtract(*s))) for s in spots if len(s) == 2), 1)
    # Every "at least" number should be no larger than the true one at that moment.
    def drawn_team(kit: str):
        votes = sum((team_votes[t["track_id"]] for t in res["tracks"] if t["team_cluster"] == kit), Counter())
        return votes.most_common(1)[0][0] if votes else None

    def true_number(kind: str, team, t: float, limit: float = MIN_RUN_KMH) -> int:
        here = {b["gt_id"]: np.array(b["pitch_xy_m"], float) for b in boxes_at[t] if b["team"] == team}
        if kind in ("in_end_third", "in_penalty_area"):
            inside = (lambda p: min(p[0], 105 - p[0]) <= 35) if kind == "in_end_third" else (lambda p: area_of(p) == "penalty_area")
            ends = [p[0] < 52.5 for p in here.values() if inside(p)]
            return int(max(sum(ends), len(ends) - sum(ends)))
        true = 0
        for who in here:
            path = [(u, b["pitch_xy_m"]) for u in sorted(boxes_at) if abs(u - t) <= 1.61 for b in boxes_at[u] if b["gt_id"] == who]
            ts, xy = np.array([u for u, _ in path]), np.array([p for _, p in path], float)
            parts = [(ts >= a - 1e-6) & (ts <= a + 1.6 + 1e-6) for a in ts if a <= t <= a + 1.6 and a + 1.6 <= ts[-1] + 1e-6]
            true += any(measure_stretch(ts[k], xy[k])[0] >= limit for k in parts)
        return int(true)

    moments = []
    for kit, kinds in (res["metrics"]["moments"]["value"] or {}).items():
        for kind, m in kinds.items():
            if not m:
                continue
            moments.append({"kit": kit, "kind": kind, "at_least": m["at_least"], "true": true_number(kind, drawn_team(kit), round(m["timestamp_seconds"], 2))})
    # The same for every number a marker can show (two or more), at every analysed picture (Amendment 29).
    over_time, too_large = {kind: [0, 0] for kind in ("running_together", "in_penalty_area")}, []
    for row in res["metrics"]["moments"].get("over_time", []):
        for kind, tally in over_time.items():
            for t, n in zip(row["timestamps"], row[kind]):
                if n >= 2 and round(t, 2) in boxes_at:
                    team, at = drawn_team(row["team_cluster"]), round(t, 2)
                    true = true_number(kind, team, at)
                    tally[0] += n <= true
                    tally[1] += 1
                    if n > true:
                        # For running: how many there are when people up to 1.5 km/h under the limit count too.
                        near = true_number(kind, team, at, MIN_RUN_KMH - 1.5) if kind == "running_together" else None
                        too_large.append({"kit": row["team_cluster"], "kind": kind, "timestamp_seconds": at, "at_least": n, "true": true, "true_with_near_the_limit": near})
    calibrated_shots = [s for s in res["shots"] if s["pitch_calibration"]["status"] == "calibrated"]

    jm = res["metrics"]["jersey_numbers"]
    groups = (jm["value"] or {}).get("groups", [])
    multi = [g for g in groups if len(g["shot_ids"]) > 1]
    multi_ok = sum(
        all(t in best_gid and gt_number.get(best_gid[t]) == g["number"] for t in g["track_ids"])
        and len({gt_team.get(best_gid.get(t)) for t in g["track_ids"]}) == 1
        for g in multi
    )

    dp, dr, df = prf(tp, fp, fn)
    cp, cr, cf = prf(ctp, len(pred_cuts) - ctp, len(true_cuts) - ctp)
    report = {
        "dataset": f"SportIQ synthetic clip v{truth['generator_version']} (OpenCV-rendered, {truth['duration_seconds']:.0f} s, 1280x720, 25 fps, {len(truth['cuts_seconds'])} cuts, two 11-player teams + referee on a panning wide camera, 8 numbered players per closer shot)",
        "warning": "Synthetic data only. Not evidence of real-world broadcast accuracy.",
        "pipeline_version": PIPELINE_VERSION,
        "detector": f"{res['analysis']['model_name']} {res['analysis']['model_version']}",
        "tracker": res["analysis"]["tracker"].split(" (")[0],
        "kit_change_splits": len(res["analysis"].get("kit_change_splits", [])),
        "sample_fps": res["analysis"]["sample_fps"],
        "detection": {"iou_threshold": IOU, "precision": dp, "recall": dr, "f1": df, "tp": tp, "fp": fp, "fn": fn},
        "tracking": {"mota": round(mota, 4), "idf1": round(idf1, 4), "id_switches": idsw, "gt_identities": len(gids),
                     "predicted_tracks": len(tids), "mostly_tracked": mt, "mostly_lost": ml},
        "shot_boundaries": {"tolerance_s": CUT_TOLERANCE_S, "precision": cp, "recall": cr, "f1": cf,
                            "predicted": pred_cuts, "truth": true_cuts},
        "team_colour": {"status": team_map["status"], "tracks_assigned": assigned, "accuracy_on_assigned": round(correct / assigned, 4) if assigned else None,
                        "abstained_tracks": abstained, "abstention_rate": round(abstained / (assigned + abstained), 4) if assigned + abstained else None},
        "jersey_numbers": {
            "reader": jm.get("reader"),
            "note": "Demo digits use an OpenCV Hershey font, the same family the reader is trained on, so this flatters the reader.",
            "tracks_with_number": num_reported,
            "precision": round(num_correct / num_reported, 4) if num_reported else None,
            "readable_tracks": readable,
            "recall_on_readable": round(readable_correct / readable, 4) if readable else None,
            "false_reads_on_small_players": small_reads,
            "cross_shot_groups": len(multi),
            "cross_shot_groups_correct": multi_ok,
        },
        "pitch_projection": {
            "method": "one landmark calibration per wide shot (generator geometry) + KLT/RANSAC camera-motion tracking; footpoint = bbox bottom centre",
            "note": "Calibration landmarks come from the generator, so this measures camera tracking and footpoint error, not a person's clicking accuracy.",
            "calibrated_shots": len(calibrated_shots),
            "lost_camera_frames": sum(s["pitch_calibration"]["camera_motion"]["lost_frames"] for s in calibrated_shots),
            "matched_observations_projected": projected,
            "median_error_m": round(float(np.median(pitch_err)), 3) if pitch_err else None,
            "p90_error_m": round(float(np.percentile(pitch_err, 90)), 3) if pitch_err else None,
            "max_error_m": round(float(np.max(pitch_err)), 3) if pitch_err else None,
        },
        "running_speeds": {
            "method": res["metrics"]["runs"]["method"],
            "note": "Drawn players on known paths, with the generator's landmarks as calibration. Says nothing about real footage.",
            "runs_reported": len(run_errors),
            "runs_on_one_player_throughout": runs_on_one_player,
            "median_error_kmh": round(float(np.median(run_errors)), 1) if run_errors else None,
            "max_error_kmh": round(float(np.max(run_errors)), 1) if run_errors else None,
            "max_error_metres_moved": round(float(np.max(metre_errors)), 1) if metre_errors else None,
            "opponent_really_within": f"{sum(within)} of {len(within)} positions",
            "max_error_metres_to_goal": max(goal_errors) if goal_errors else None,
            "kept_up_no_longer_than_the_truth": f"{sum(a <= b for a, b in kept)} of {len(kept)} runs",
            "kept_up_seconds_reported_and_true": kept,
            "longest_reported_is_the_longest_true": max(kept)[1] == max(b for _, b in kept),
        },
        "insights": {
            "method": res["metrics"]["insights"]["method"], "value": insights,
            "running_or_not_right": f"{pace['clear', True]} of {pace['clear', True] + pace['clear', False]} (person, picture) pairs whose true pace is more than 1.5 km/h from the limit",
            "running_or_not_right_near_the_limit": f"{pace['near the limit', True]} of {pace['near the limit', True] + pace['near the limit', False]}",
            "pair_said_within_m": pair and pair["within_m"], "pair_really_within_m": pair_true,
        },
        "moments": {"method": res["metrics"]["moments"]["method"], "numbers": moments,
                    "not_larger_than_the_true_number": f"{sum(m['at_least'] <= m['true'] for m in moments)} of {len(moments)}",
                    "over_time_not_larger_than_the_true_number": {k: f"{ok} of {n}" for k, (ok, n) in over_time.items()},
                    "over_time_too_large": too_large},
        "runs_view_render": {k: res.get("runs_view", {}).get(k) for k in ("status", "renderer", "codec", "fps", "frames")},
        "broadcast_render": {k: res.get("broadcast", {}).get(k) for k in ("status", "renderer", "codec", "fps", "size", "mini_map")},
        "coverage": res["coverage"],
        "runtime": {"seconds": round(runtime, 2), "source_seconds": truth["duration_seconds"],
                    "seconds_per_source_minute": round(runtime / truth["duration_seconds"] * 60, 2),
                    "includes": "analysis + broadcast-view and runs-view rendering (VP8 encoding dominates the render)",
                    "machine": f"{platform.processor() or platform.machine()} · {platform.system()} {platform.release()} · Python {platform.python_version()}"},
    }
    if detector == "yolox":
        report["warning"] += (" The synthetic players are drawn shapes; YOLOX is trained on photographs of people and"
                              " is not expected to find most of them, so this run checks the wiring only.")
    out = ROOT / "docs" / DETECTOR_OUTPUTS[detector]
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    shutil.rmtree(work, ignore_errors=True)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Evaluate the pipeline on the synthetic clip.")
    ap.add_argument("--detector", choices=sorted(DETECTOR_OUTPUTS), default="pitch_blob")
    main(ap.parse_args().detector)
