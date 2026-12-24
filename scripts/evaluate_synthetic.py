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
from app.pipeline.runs import measure_stretch  # noqa: E402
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
    run_errors, runs_on_one_player = [], 0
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
        },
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
