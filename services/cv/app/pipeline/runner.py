"""End-to-end analysis of one uploaded video. Called by the background worker."""

from __future__ import annotations

import copy
import csv
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ..config import PIPELINE_VERSION, SCHEMA_VERSION, Settings
from ..storage.repository import Repository
from . import metrics as M
from .annotation import AnnotatedVideoWriter, draw_annotations, render_heatmap, save_thumbnail
from . import jersey_numbers as JN
from .detection import build_detector, filter_detections
from .media import inspect_media
from .pitch_calibration import CalibrationError, calibrate, image_to_pitch, on_pitch
from .insights import find_insights
from .moments import find_moments
from .runs import find_runs
from . import broadcast as BC
from . import runs_view as RV
from .camera_motion import CameraMotionEstimator, PictureShift, ShotMotionSummary
from .sampling import sample_frames
from .shot_detection import ShotSegmenter, green_ratio
from . import shot_corrections as SC
from . import kit_changes as KC
from . import team_clustering as TC
from .team_clustering import TeamResult, cluster_teams, cluster_teams_by_shot, torso_feature
from .tracking import ShotLocalTracker, TrackerConfig


class AnalysisCancelled(Exception):
    pass


# Torso colours are medians in OpenCV's 8-bit Lab. Rival kits are normally far further apart than this;
# the same shirt under changing light and blur stays within it.
REJOIN_MAX_KIT_DISTANCE = 30.0
# Shirt-colour samples kept per track. They are spread over the whole track (see sample_colour_now):
# taking only the first ones let a track that began in a box shared with another player take that
# player's kit even when it showed its own player alone for the rest of the shot.
MAX_COLOUR_SAMPLES = 12


def sample_colour_now(n_observations: int, samples: list, stride: int) -> tuple[bool, int]:
    """Whether to sample a track's shirt colour at its n-th observation, and the sampling stride to keep.

    Samples every `stride`-th observation. When `samples` is full, every other sample is dropped (in
    place) and the stride doubles, so the samples always cover the track from start to end.
    """
    if n_observations % stride != 1 % stride:
        return False, stride
    if len(samples) >= MAX_COLOUR_SAMPLES:
        del samples[1::2]
        stride *= 2
    return True, stride


def _grouping_samples(colours: list[tuple[int, np.ndarray | None]]) -> list[np.ndarray]:
    """The colour samples sample_colour_now would have kept for a track with these per-frame colours."""
    kept: list[np.ndarray] = []
    stride = 2
    for i, colour in colours:
        due, stride = sample_colour_now(i + 1, kept, stride)
        if due and colour is not None:
            kept.append(colour)
    return kept


def _cluster_kits(tracks: list, features: dict[str, list[np.ndarray]],
                  kit_samples: dict[str, list[np.ndarray]] | None = None) -> TeamResult:
    """The whole clip first, each shot on its own if that abstains. With ``kit_samples`` (shirt colours of
    players the user picked, Amendment 14) every track is compared with those two kits instead."""
    if kit_samples is not None:
        return TC.assign_to_kits({t.track_id: features.get(t.track_id, []) for t in tracks}, kit_samples)
    presence = {t.track_id: float(len(t.observations)) for t in tracks}
    team = cluster_teams({t.track_id: features.get(t.track_id, []) for t in tracks}, presence=presence)
    if team.status == "unresolved":
        # Whole-clip grouping abstained: try each camera shot on its own (see cluster_teams_by_shot).
        by_shot: dict[str, dict[str, list]] = defaultdict(dict)
        for t in tracks:
            by_shot[t.shot_id][t.track_id] = features.get(t.track_id, [])
        # Use its result either way: when it abstains, its reason says why (no shot separates,
        # or shots disagree on the kit pair) and results keep the per-shot statuses.
        team = cluster_teams_by_shot(by_shot, presence=presence)
    return team


CROWD_ROUNDS = 3


def _group_kits(stable_tracks: list, features: dict[str, list[np.ndarray]], quality_by_shot: dict[str, str],
                sample_fps: float, kit_samples: dict[str, list[np.ndarray]] | None = None,
                shirts: dict[str, list[np.ndarray]] | None = None) -> TeamResult:
    """Kit grouping of the stable tracks in usable shots.

    A shot where one kit group has more people on screen at once than a team fields is not match play (a
    ceremony, a bench): the whole shot is set aside, its tracks stay unresolved, and the rest are grouped again,
    so those people neither become a team nor pull a kit colour towards theirs (team_clustering.crowded_kit_groups).

    Before a shot is set aside, a second look checks whether the crowd is a team plus people in a third shirt colour
    (a goalkeeper, officials) who were nearest to its kit: if leaving those out clears the shot, it is match play.
    A third look (Amendment 28) does the same with the people whose own shirt is far from that kit (``shirts``,
    team_clustering.set_aside_odd_shirts), such as a referee in black counted with a maroon team.

    When the clip does not group at all, the crowd itself may be the reason: shots that are a crowd on their own are
    set aside and the rest is grouped once more. Without a result from that, the first answer stands.
    """
    eligible_tracks = [t for t in stable_tracks if quality_by_shot.get(t.shot_id) != "unusable"]
    appearances = {t.track_id: (t.shot_id, [o.timestamp_seconds for o in t.observations]) for t in eligible_tracks}
    min_frames = max(2, round(TC.CROWD_MIN_SECONDS * sample_fps))
    set_aside: set[str] = set()
    crowded_shots: dict[str, dict] = {}
    ungrouped: TeamResult | None = None
    for _ in range(CROWD_ROUNDS):
        team = _cluster_kits([t for t in eligible_tracks if t.track_id not in set_aside], features, kit_samples)
        crowded = TC.crowded_kit_groups(team.assignments, appearances, min_frames)
        if crowded and kit_samples is None and team.method == "global" and not team.third_colour:
            left = [t for t in eligible_tracks if t.track_id not in set_aside]
            second = cluster_teams({t.track_id: features.get(t.track_id, []) for t in left},
                                   presence={t.track_id: float(len(t.observations)) for t in left},
                                   try_third_colour=True)
            looks = [team]
            if second.third_colour:
                looks = [second, team]
                still = TC.crowded_kit_groups(second.assignments, appearances, min_frames)
                if {shot_id for shot_id, _ in still} < {shot_id for shot_id, _ in crowded}:
                    team, crowded = second, still
            for look in looks if crowded and shirts else []:
                look = copy.deepcopy(look)
                TC.set_aside_odd_shirts(look, shirts, {t.track_id: float(len(t.observations)) for t in left})
                still = TC.crowded_kit_groups(look.assignments, appearances, min_frames)
                if {shot_id for shot_id, _ in still} < {shot_id for shot_id, _ in crowded}:
                    team, crowded = look, still
                    break
        if team.status == "unresolved" and not set_aside and kit_samples is None:
            ungrouped = team
            for shot_id in sorted({t.shot_id for t in eligible_tracks}):
                own = cluster_teams({t.track_id: features.get(t.track_id, []) for t in eligible_tracks if t.shot_id == shot_id})
                crowded |= TC.crowded_kit_groups(own.assignments, appearances, min_frames)
        crowded_ids = {shot_id for shot_id, _ in crowded}
        newly = {t.track_id for t in eligible_tracks if t.shot_id in crowded_ids} - set_aside
        if not newly:
            break
        set_aside |= newly
        for (shot_id, _), info in crowded.items():
            prev = crowded_shots.get(shot_id, {"max_on_screen": 0, "frames_over_limit": 0})
            crowded_shots[shot_id] = {k: max(prev[k], info[k]) for k in prev}
    if ungrouped is not None and team.status != "resolved":
        return ungrouped
    if set_aside:
        if len(set_aside) == len(eligible_tracks):  # nothing left to group: say why, not "0 tracks had clear crops"
            team.reason = (
                f"In every usable shot, one kit colour had more people on screen at once than a team fields "
                f"({TC.MAX_PLAYERS_PER_TEAM}). That happens in a ceremony, but also when officials or a goalkeeper are "
                "counted with a team. Picking the kits yourself can help.")
        for tid in set_aside:
            team.assignments[tid] = ("unresolved", 0.0)
        for shot_id, info in crowded_shots.items():
            info["tracks_set_aside"] = sum(1 for tid in set_aside if appearances[tid][0] == shot_id)
        team.crowded_shots = dict(sorted(crowded_shots.items()))
    return team


SHOT_TYPE_NAMES = {"wide": "wide view", "medium_or_unknown": "medium view", "close_up_or_non_pitch": "close-up"}


def _describe_correction(shot_id: str, d: SC.ShotDecision) -> str:
    parts = []
    if d.changed_type:
        parts.append(f"{SHOT_TYPE_NAMES[d.auto_shot_type]} changed to {SHOT_TYPE_NAMES[d.shot_type]}")
    if d.use is not None:
        parts.append("used anyway" if d.use else "left out")
    return f"{shot_id} ({', '.join(parts)})"


# Below this the detector finds clearly fewer people (docs/RELEASE_REPORT.md, low resolution).
LOW_RESOLUTION_LINES = 720
STANDARD_LIMITATIONS = [
    "Track IDs are local to camera shots and do not identify real players.",
    "Highlights are an incomplete sample of a match; nothing here is a full-match statistic.",
    "Positions are screen-space unless a shot has a validated pitch calibration.",
]


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_analysis(repo: Repository, settings: Settings, analysis_id: str) -> dict:
    started_at = _iso()
    t0 = time.perf_counter()
    analysis = repo.get_analysis(analysis_id)
    if analysis is None:
        raise AnalysisCancelled()
    video = repo.get_video(analysis["video_id"])
    path = repo.stored_video_file(analysis["video_id"])
    if video is None or path is None:
        raise AnalysisCancelled()
    cfg = analysis["config"]
    sample_fps = float(cfg.get("sample_fps", settings.sample_fps))
    conf_threshold = float(cfg.get("detector_confidence", settings.detector_confidence))
    enable_team = bool(cfg.get("enable_team_clustering", True))
    enable_pitch = bool(cfg.get("enable_pitch_calibration", False))
    enable_numbers = bool(cfg.get("enable_jersey_numbers", True))
    enable_rejoin = bool(cfg.get("enable_track_rejoin", True))
    enable_broadcast = bool(cfg.get("enable_broadcast_render", True))
    # Rendering takes about as long as the analysis itself, so it gets about half of the progress bar.
    report_pct = 50 if enable_broadcast else 90
    is_demo_video = str(video["original_filename"]).startswith("sportiq_synthetic_demo")
    # The "demo_generator" label is only honoured for the registered demo clip.
    calibration_source = "demo_generator" if is_demo_video and cfg.get("calibration_source") == "demo_generator" else "user"
    detector_kind = cfg.get("detector", settings.detector)
    out_dir = repo.analysis_dir(analysis_id)

    def check_cancel():
        if repo.is_cancel_requested(analysis_id):
            raise AnalysisCancelled()

    repo.update_progress(analysis_id, "inspecting", "Inspecting video.", 1)
    info = inspect_media(path)
    duration = info.duration_seconds
    check_cancel()

    detector = build_detector(detector_kind, settings.onnx_model_path, settings.yolox_model_path, settings.yolox_scale)
    segmenter = ShotSegmenter(sample_interval=1.0 / sample_fps)
    tracker = ShotLocalTracker(
        TrackerConfig(
            low_threshold=conf_threshold,
            high_threshold=min(0.9, conf_threshold + 0.2),
            new_track_threshold=min(0.9, conf_threshold + 0.2),
            rejoin_enabled=enable_rejoin,
        )
    )
    features: dict[str, list[np.ndarray]] = defaultdict(list)  # spread-out samples used for kit grouping
    colour_stride: dict[str, int] = defaultdict(lambda: 2)
    colours: dict[str, list[tuple[int, np.ndarray | None]]] = defaultdict(list)  # every frame, for kit changes
    shirts: dict[str, list[tuple[int, np.ndarray | None]]] = defaultdict(list)  # every frame, to spot officials
    number_reads: dict[str, list[tuple[int, JN.NumberRead]]] = defaultdict(list)  # (observation index, read)
    digit_classifier = JN.get_classifier() if enable_numbers else None
    trails: dict[str, deque] = defaultdict(lambda: deque(maxlen=15))
    writer: AnnotatedVideoWriter | None = None
    shot_frames: dict[str, np.ndarray] = {}
    best_bg: dict[str, tuple[float, np.ndarray]] = {}  # each shot's greenest frame, for the heatmap background
    raw_detection_count = 0
    sampled = 0
    scale = 1.0
    frame_size = (info.width, info.height)
    motion = CameraMotionEstimator() if enable_pitch else None
    picture_shift = PictureShift()  # so the tracker can allow for the camera moving
    cam_samples: dict[str, list[tuple[float, np.ndarray, str, int]]] = defaultdict(list)
    # Players the user picked as each kit (Amendment 14): found by box on the analysed frame, then
    # measured over the track segment that box belongs to (TC.picked_kit_samples).
    kit_picks = list(cfg.get("kit_picks") or []) if enable_team else []
    picks_seen: dict[int, dict] = {}

    repo.update_progress(analysis_id, "analysing_frames", "Detecting camera cuts and players; tracking within each shot.", 3)
    for f in sample_frames(path, sample_fps, settings.analysis_width, info.fps):
        if f.index % 5 == 0:
            check_cancel()
        sampled += 1
        scale = f.scale
        if segmenter.update(f.timestamp_seconds, f.image):
            tracker.reset(segmenter.current.shot_id)
            trails.clear()
            picture_shift.reset()
            if motion is not None:
                motion.reset()
        shot = segmenter.current
        for i, p in enumerate(kit_picks):
            if i not in picks_seen and abs(f.timestamp_seconds - float(p["t"])) <= 0.5 / sample_fps + 1e-6:
                box = [v * f.scale for v in p["bbox_xyxy"]]
                picks_seen[i] = {"kit": p["kit"], "t": f.timestamp_seconds, "bbox": box,
                                 "colour": torso_feature(f.image, box)}
        if shot.shot_id not in shot_frames or shot.frame_count == 3:
            shot_frames[shot.shot_id] = f.image.copy()

        g = green_ratio(f.image)
        if shot.shot_id not in best_bg or g > best_bg[shot.shot_id][0]:
            best_bg[shot.shot_id] = (g, f.image.copy())

        min_area = 0.00012 * f.image.shape[0] * f.image.shape[1]
        dets = filter_detections(detector.predict(f.image), conf_threshold, min_area)
        raw_detection_count += len(dets)
        if motion is not None:
            step = motion.update(f.image, [d.bbox_xyxy for d in dets])
            cam_samples[shot.shot_id].append((f.timestamp_seconds, step.H_ref_from_cur, step.status, step.inliers))
        # A lost track may only be rejoined by a detection whose kit colour matches what that track wore.
        det_colour: dict[int, np.ndarray | None] = {}

        def same_kit(track, det, image=f.image) -> bool:
            seen = features.get(track.track_id)
            if not seen:
                return True
            key = id(det)
            if key not in det_colour:
                det_colour[key] = torso_feature(image, det.bbox_xyxy)
            c = det_colour[key]
            return c is None or float(np.linalg.norm(np.median(np.stack(seen), axis=0) - c)) <= REJOIN_MAX_KIT_DISTANCE

        camera = picture_shift.update(f.image, [d.bbox_xyxy for d in dets])
        updated = tracker.update(dets, f.timestamp_seconds, f.index, compatible=same_kit if enable_team else None, camera=camera)

        boxes = []
        for t in updated:
            ob = t.observations[-1]
            boxes.append((t.track_id, ob.bbox_xyxy, ob.confidence))
            trails[t.track_id].append(tuple(int(v) for v in ob.footpoint))
            if enable_team:
                feat = torso_feature(f.image, ob.bbox_xyxy)
                colours[t.track_id].append((len(t.observations) - 1, feat))
                shirts[t.track_id].append((len(t.observations) - 1, TC.shirt_core(f.image, ob.bbox_xyxy)))
                due, colour_stride[t.track_id] = sample_colour_now(
                    len(t.observations), features[t.track_id], colour_stride[t.track_id])
                if due and feat is not None:
                    features[t.track_id].append(feat)
            if digit_classifier is not None and len(number_reads[t.track_id]) < JN.MAX_READS_PER_TRACK:
                number_reads[t.track_id].append(
                    (len(t.observations) - 1, JN.read_number(f.image, ob.bbox_xyxy, digit_classifier)))

        if writer is None:
            h, w = f.image.shape[:2]
            writer = AnnotatedVideoWriter(out_dir / "annotated_preview", sample_fps, (w, h), threaded=True)
        writer.write(draw_annotations(f.image, boxes, {}, {}, dict(trails), f.timestamp_seconds, shot.shot_id))

        if f.index % 10 == 0 and duration > 0:
            pct = 3 + (report_pct - 5) * min(1.0, f.timestamp_seconds / duration)
            repo.update_progress(
                analysis_id, "analysing_frames",
                f"Detecting players and tracking movement ({f.timestamp_seconds:.0f}s of {duration:.0f}s).", pct,
            )
    if writer:
        writer.close()
    if sampled == 0:
        raise RuntimeError("No frames could be decoded from this video.")
    check_cancel()

    # ---------- shots ----------
    repo.update_progress(analysis_id, "building_report", "Grouping kit colours and building the visual report.", report_pct)
    shots = segmenter.finalize(duration)
    # The user's shot corrections (Amendment 15). A shot they left out contributes nothing below: no track
    # segments, kits, numbers or metrics. Its tracks are kept aside only to measure a kit picked in it.
    decisions, unmatched_corrections = SC.decide_shots(segmenter, shots, list(cfg.get("shot_corrections") or []))
    quality_by_shot = {sid: d.quality for sid, d in decisions.items()}
    all_tracks = tracker.all_tracks()
    tracks = [t for t in all_tracks if not decisions[t.shot_id].left_out]
    left_out_tracks = [t for t in all_tracks if decisions[t.shot_id].left_out]
    # ---------- kit changes ----------
    # Group once to learn the two kits, cut tracks whose shirt switches from one kit to the other, and
    # group again below with the pieces (pipeline/kit_changes.py). Only within a track, never across cuts.
    kit_splits: dict[str, tuple[list[int], list[str]]] = {}
    kit_samples = TC.picked_kit_samples(list(picks_seen.values()), all_tracks, colours) if kit_picks else None

    def shirts_of(of: list) -> dict[str, list[np.ndarray]]:
        return {t.track_id: [c for _, c in shirts.get(t.track_id, []) if c is not None] for t in of}

    if enable_team:
        centres = KC.centres_if_resolved(_group_kits(
            [t for t in tracks if len(t.observations) >= M.MIN_TRACK_OBSERVATIONS], features, quality_by_shot,
            sample_fps, kit_samples, shirts_of(tracks)))
        if centres is not None:
            tracks, kit_splits = KC.split_tracks_at_kit_changes(
                tracks, colours, centres, max(3, round(KC.MIN_PIECE_SECONDS * sample_fps)),
                eligible=lambda t: (len(t.observations) >= M.MIN_TRACK_OBSERVATIONS
                                    and quality_by_shot.get(t.shot_id) != "unusable"))
            for tid, (cuts, piece_ids) in kit_splits.items():
                for pid, part in zip(piece_ids, KC.split_samples(colours.pop(tid), cuts)):
                    colours[pid] = part
                    features[pid] = _grouping_samples(part)
                for pid, part in zip(piece_ids, KC.split_samples(shirts.pop(tid, []), cuts)):
                    shirts[pid] = part
                for pid, part in zip(piece_ids, KC.split_samples(number_reads.pop(tid, []), cuts)):
                    number_reads[pid] = part
            if kit_picks and kit_splits:  # a picked segment may have been cut: measure only the picked piece
                kit_samples = TC.picked_kit_samples(list(picks_seen.values()), tracks + left_out_tracks, colours)
    stable = [t for t in tracks if len(t.observations) >= M.MIN_TRACK_OBSERVATIONS]
    stable_by_shot: dict[str, int] = defaultdict(int)
    for t in stable:
        stable_by_shot[t.shot_id] += 1
    peak = M.peak_visible(stable)

    calibrations_cfg = cfg.get("pitch_calibrations") or {}
    timed_calibrations = sorted(cfg.get("pitch_calibrations_by_time") or [], key=lambda c: c.get("t", 0.0))
    inv_scale = 1.0 / scale if scale else 1.0
    cameras: dict[str, BC.ShotCamera] = {}
    shot_rows, summaries, shot_meta = [], [], {}
    for s in shots:
        decision = decisions[s.shot_id]
        shot_type, quality, flags = decision.shot_type, decision.quality, decision.flags
        calib = {"status": "not_attempted", "reprojection_error": None, "holdout_error": None}
        samples = cam_samples.get(s.shot_id, [])
        pts = calibrations_cfg.get(s.shot_id)
        t_cal = samples[0][0] if samples else s.start_seconds
        if pts is None:
            pts = next((c for c in timed_calibrations if s.start_seconds - 1e-6 <= c.get("t", -1) < s.end_seconds), None)
            if pts is not None:
                t_cal = float(pts["t"])
        H_by_ts: dict[float, np.ndarray] = {}
        motion_summary = ShotMotionSummary(frames=len(samples), lost=sum(1 for x in samples if x[2] == "lost"),
                                           inliers=[x[3] for x in samples if x[2] == "tracked"])
        if enable_pitch and pts is not None:
            if shot_type != "wide":
                calib = {"status": "rejected_not_wide", "reprojection_error": None, "holdout_error": None}
            else:
                try:
                    c = calibrate(pts["image_points"], pts["pitch_points"], pts.get("holdout_image_points"), pts.get("holdout_pitch_points"))
                    calib = {"status": c.status, "reprojection_error": c.reprojection_error_m, "holdout_error": c.holdout_error_m,
                             "calibrated_at_seconds": round(t_cal, 3), "source": calibration_source,
                             "points": len(pts["image_points"]),
                             # Four points always fit exactly, so the error says nothing; five or more (or a holdout) can be checked.
                             "fit_check": "checked" if len(pts["image_points"]) > 4 or pts.get("holdout_image_points") else "unverified_minimum_points"}
                    if c.status == "calibrated" and samples:
                        H_by_ts = _propagate_calibration(c.homography, samples, t_cal, inv_scale, 1.0 / sample_fps)
                        calib["camera_motion"] = motion_summary.to_dict()
                        calib["projected_frames"] = len(H_by_ts)
                        if not H_by_ts:
                            calib["status"] = "calibration_frame_not_sampled"
                except (CalibrationError, KeyError, TypeError, ValueError) as exc:
                    calib = {"status": "failed", "reprojection_error": None, "holdout_error": None, "reason": str(exc)}
        elif enable_pitch:
            calib["status"] = "not_provided"
        if samples:
            cameras[s.shot_id] = BC.ShotCamera([x[0] for x in samples], [H_by_ts.get(x[0]) for x in samples])
        H = H_by_ts or None
        shot_meta[s.shot_id] = (shot_type, quality, H)
        thumb_name = f"thumb_{s.shot_id}.jpg"
        if s.shot_id in shot_frames:
            save_thumbnail(shot_frames[s.shot_id], out_dir / thumb_name)
        summaries.append(M.ShotSummary(s.shot_id, s.start_seconds, s.end_seconds, shot_type, quality, stable_by_shot[s.shot_id]))
        shot_rows.append({
            "shot_id": s.shot_id,
            "start_seconds": round(s.start_seconds, 3),
            "end_seconds": round(s.end_seconds, 3),
            "duration_seconds": round(s.duration, 3),
            "shot_type": shot_type,
            "tracking_reset": True,
            "quality": quality,
            "flags": flags,
            "automatic": {"shot_type": decision.auto_shot_type, "quality": decision.auto_quality},
            "user_correction": decision.correction_row(),
            "mean_pitch_green_ratio": round(s.mean_green_ratio, 4),
            "cut_score": s.cut_score,
            "stable_tracks": stable_by_shot[s.shot_id],
            "peak_visible_tracks": peak["by_shot"].get(s.shot_id),
            "thumbnail": f"/api/v1/artifacts/{analysis_id}/{thumb_name}" if s.shot_id in shot_frames else None,
            "pitch_calibration": calib,
        })

    # ---------- team grouping ----------
    kit_paint = None  # kit colours for the rendered videos
    if enable_team:
        shirt_colours = shirts_of(stable)
        team = _group_kits(stable, features, quality_by_shot, sample_fps, kit_samples, shirt_colours)
        if kit_samples is None and not team.odd_shirts:  # picked kits are the user's decision; never taken out twice
            TC.set_aside_odd_shirts(team, shirt_colours, {t.track_id: float(len(t.observations)) for t in stable})
        if team.status == "resolved":
            kit_paint = {**team.cluster_colors_bgr, **TC.shirt_colours_bgr(team, shirt_colours)}
    else:
        team = None

    # ---------- tracks ----------
    inv = 1.0 / scale if scale else 1.0
    frame_w, frame_h = frame_size
    track_rows = []
    points_all: list[tuple[float, float]] = []
    points_team: dict[str, list[tuple[float, float]]] = defaultdict(list)
    pitch_points: list[tuple[float, float]] = []
    observed_seconds_team: dict[str, float] = defaultdict(float)
    interval = 1.0 / sample_fps
    track_by_id = {t.track_id: t for t in tracks}
    for t in tracks:
        shot_type, quality, H = shot_meta.get(t.shot_id, ("unknown", "unusable", None))
        obs = t.observations
        confs = [o.confidence for o in obs]
        mean_conf = float(np.mean(confs)) if confs else 0.0
        flags = M.track_flags(len(obs), [o.sample_index for o in obs], mean_conf)
        team_label, team_conf = ("unresolved", 0.0)
        if team and t.track_id in team.assignments:
            team_label, team_conf = team.assignments[t.track_id]
        obs_rows = []
        foot_src = np.array([[o.footpoint[0] * inv, o.footpoint[1] * inv] for o in obs]) if obs else np.zeros((0, 2))
        for i, o in enumerate(obs):
            bb = [round(v * inv, 1) for v in o.bbox_xyxy]
            fp = [round(foot_src[i][0], 1), round(foot_src[i][1], 1)]
            pxy = None
            Hs = H.get(o.timestamp_seconds) if H else None
            if Hs is not None:
                p = image_to_pitch(Hs, foot_src[i:i + 1])
                if on_pitch(p)[0]:
                    pxy = [round(float(p[0][0]), 2), round(float(p[0][1]), 2)]
            obs_rows.append({
                "timestamp_seconds": o.timestamp_seconds,
                "bbox_xyxy": bb,
                "footpoint_image_xy": fp,
                "pitch_xy_m": pxy,
                "confidence": round(o.confidence, 4),
            })
        usable_for_maps = len(obs) >= M.MIN_TRACK_OBSERVATIONS and quality != "unusable"
        if usable_for_maps:
            for row in obs_rows:
                nx, ny = row["footpoint_image_xy"][0] / frame_w, row["footpoint_image_xy"][1] / frame_h
                points_all.append((nx, ny))
                if team and team.status == "resolved":
                    points_team[team_label].append((nx, ny))
                if row["pitch_xy_m"] is not None:
                    pitch_points.append(tuple(row["pitch_xy_m"]))
            observed_seconds_team[team_label] += len(obs) * interval
        span = (obs[-1].timestamp_seconds - obs[0].timestamp_seconds + interval) if obs else 0.0
        track_rows.append({
            "track_id": t.track_id,
            "shot_id": t.shot_id,
            "team_cluster": team_label if team else None,
            "team_confidence": team_conf if team else None,
            "observed_duration_seconds": round(span, 2),
            "observed_frames": len(obs),
            "mean_detection_confidence": round(mean_conf, 4),
            "quality_flags": flags,
            "rejoins": t.rejoins,
            "split_from": t.split_from,
            "stable": len(obs) >= M.MIN_TRACK_OBSERVATIONS,
            "jersey_number": JN.aggregate_reads([r for _, r in number_reads.get(t.track_id, [])]) if enable_numbers else {
                "value": None, "confidence": None, "status": "disabled", "reads": 0, "attempts": 0, "candidates": []},
            "observations": obs_rows,
        })

    # ---------- metrics ----------
    cov = M.coverage(summaries, duration)
    total_obs_seconds = len(points_all) * interval
    hm_all = M.accumulate_heatmap(points_all, interval, total_obs_seconds)
    heatmap_urls = []
    usable_bg = [v for sid, v in best_bg.items() if quality_by_shot.get(sid) != "unusable"] or list(best_bg.values())
    bg = max(usable_bg, key=lambda v: v[0])[1] if usable_bg else None
    if hm_all is not None:
        render_heatmap(hm_all, bg, out_dir / "heatmap_all.png")
        heatmap_urls.append({"label": "All tracked appearances", "key": "all", "url": f"/api/v1/artifacts/{analysis_id}/heatmap_all.png"})
    team_heatmaps = {}
    if team and team.status == "resolved":
        for name in ("team_a", "team_b"):
            pts = points_team.get(name, [])
            hm = M.accumulate_heatmap(pts, interval, len(pts) * interval)
            if hm is not None:
                render_heatmap(hm, bg, out_dir / f"heatmap_{name}.png")
                heatmap_urls.append({"label": f"Kit group {name[-1].upper()}", "key": name, "url": f"/api/v1/artifacts/{analysis_id}/heatmap_{name}.png"})
                team_heatmaps[name] = M.heatmap_to_list(hm)

    stable_count = len(stable)
    appearances_quality = "unavailable" if stable_count == 0 else ("good" if cov["usable_shot_seconds"] > 0 else "limited")
    team_activity = None
    if team and team.status == "resolved":
        team_activity = {
            name: {
                "tracked_appearances": sum(1 for r in track_rows if r["stable"] and r["team_cluster"] == name),
                "observed_track_seconds": round(observed_seconds_team.get(name, 0.0), 2),
                "screen_zone_shares": M.zone_shares(points_team.get(name, [])),
            }
            for name in ("team_a", "team_b", "unresolved")
        }

    if enable_numbers:
        number_groups, unlinked_numbers = JN.link_numbers(track_rows)
        stable_rows = [r for r in track_rows if r["stable"]]
        with_number = sum(1 for r in stable_rows if r["jersey_number"]["status"] == "read")
        too_small = sum(1 for r in stable_rows if r["jersey_number"]["status"] == "too_small")
        jersey_metric = {
            "value": {
                "groups": number_groups,
                "unlinked_track_ids": unlinked_numbers,
                "tracks_with_number": with_number,
                "stable_tracks": len(stable_rows),
                "too_small_tracks": too_small,
            } if with_number else None,
            "quality": "limited" if with_number else "unavailable",
            "status": "experimental" if with_number else ("too_small" if too_small and too_small >= 0.5 * max(1, len(stable_rows)) else "no_numbers_read"),
            "reader": f"{JN.READER_NAME} {JN.READER_VERSION}",
            "definition": "Shirt numbers read only where several frames of a track agree. Tracks with the same kit group and number are linked across shots. A number is not a name or an identity. Experimental: not evaluated on real footage.",
        }
    else:
        too_small = 0
        jersey_metric = {"value": None, "quality": "unavailable", "status": "disabled", "reader": None,
                         "definition": "Shirt-number reading was switched off for this analysis."}

    metric_block = {
        "tracked_appearances": {
            "value": stable_count if stable_count else None,
            "quality": appearances_quality,
            "short_tracks_excluded": len(tracks) - stable_count,
            "definition": (
                "Track segments: unbroken stretches in which one person was followed, observed in at least 3 sampled frames. "
                "Not the number of players: the same player starts a new segment after every camera cut, and when lost "
                "for more than about 1.6 seconds."
            ),
        },
        "peak_visible_tracks": {
            "value": peak["value"],
            "quality": "good" if peak["value"] else "unavailable",
            "at_seconds": peak["at_seconds"],
            "shot_id": peak["shot_id"],
            "definition": (
                "Most track segments seen in a single analysed frame: players, referees and any false detections the camera showed "
                "at once. Broadcast cameras rarely show the whole pitch, so this is usually below 22."
            ),
        },
        "usable_footage_coverage": {
            "value": cov["coverage_ratio"],
            "quality": M.coverage_quality(cov["coverage_ratio"]),
            "definition": "Seconds in wide, good-quality shots with at least two stable tracks, divided by clip duration.",
        },
        "usable_wide_shot_seconds": {
            "value": cov["wide_shot_seconds"] if cov["wide_shot_seconds"] > 0 else None,
            "quality": "good" if cov["wide_shot_seconds"] >= 10 else ("limited" if cov["wide_shot_seconds"] > 0 else "unavailable"),
            "definition": "Total duration of wide camera views, where much of the frame is pitch, without shots the user left out.",
        },
        "screen_space_activity": {
            "value": M.heatmap_to_list(hm_all),
            "grid": list(M.HEATMAP_GRID),
            "quality": "unavailable" if hm_all is None else ("good" if total_obs_seconds >= 20 else "limited"),
            "zone_shares": M.zone_shares(points_all),
            "definition": "Footpoint density on screen, normalised by observed time (average tracked players per cell). Screen-space, not pitch-space.",
        },
        "pitch_space_activity": {
            "value": None if not pitch_points else [list(p) for p in pitch_points],
            "quality": "unavailable" if not pitch_points else "limited",
            "status": "no_validated_calibration" if not pitch_points else "calibrated_shots_only",
            "definition": "Footpoints projected to metres on a 105 x 68 m pitch, only for shots with a validated homography.",
        },
        "team_activity": {
            "value": team_activity,
            "quality": "unavailable" if team_activity is None else "limited",
            "status": "disabled" if team is None else team.status,
            "reason": None if team is None else team.reason,
            "separation": None if team is None else team.separation,
            "method": None if team is None else team.method,
            "per_shot": None if team is None or team.method != "per_shot" else team.shots,
            "crowded_shots": None if team is None else team.crowded_shots,
            "third_colour": None if team is None or not team.third_colour else team.third_colour,
            "odd_shirts": None if team is None or not team.odd_shirts else team.odd_shirts,
            "user_kits": None if team is None or kit_samples is None else {
                k: {"picked": sum(1 for p in kit_picks if p["kit"] == k), "measured": len(kit_samples[k])}
                for k in ("team_a", "team_b")},
            "cluster_colors_hex": None if team is None else {k: "#%02x%02x%02x" % (c[2], c[1], c[0]) for k, c in team.cluster_colors_bgr.items()},
            "heatmaps": team_heatmaps or None,
            "definition": "Tracked appearances split by kit-colour group. Groups are colour clusters, not named teams.",
        },
        "jersey_numbers": jersey_metric,
        "possession_percentage": M.unsupported(),
        "pass_count": M.unsupported(),
        "distance_covered_m": M.unsupported("requires_validated_calibration_and_motion_compensation"),
        "runs": find_runs(track_rows, shot_rows, frame_size, sample_fps),
        "moments": find_moments(track_rows, shot_rows, frame_size, sample_fps),
        "top_speed_kmh": M.unsupported("requires_validated_calibration_and_motion_compensation"),
        "player_ratings": M.unsupported("out_of_scope"),
    }

    metric_block["insights"] = find_insights(track_rows, shot_rows, metric_block["runs"], frame_size, sample_fps)

    limitations = list(STANDARD_LIMITATIONS)
    if 0 < min(info.width, info.height) < LOW_RESOLUTION_LINES:
        limitations.append(
            f"The video is only {info.width}×{info.height}. Below {LOW_RESOLUTION_LINES} lines players in wide views get too "
            "small to find, so many or all of them can be missing. Use a larger copy of the video if there is one.")
    if cov["coverage_ratio"] is not None and cov["coverage_ratio"] < 0.95:
        limitations.append(f"Only {cov['coverage_ratio'] * 100:.0f}% of the clip duration met the usable-footage criteria.")
    unusable = [r["shot_id"] for r in shot_rows if r["quality"] == "unusable"]
    not_match_views = [sid for sid in unusable if not decisions[sid].left_out]
    if not_match_views:
        limitations.append(f"{len(not_match_views)} shot(s) were close-ups or non-pitch views and were excluded from spatial metrics.")
    corrected = [sid for sid, d in decisions.items() if d.corrected]
    if corrected:
        limitations.append(
            f"The user corrected {len(corrected)} shot(s), so what was analysed there is their decision, not an automatic "
            f"one: {', '.join(_describe_correction(sid, decisions[sid]) for sid in corrected)}.")
    if unmatched_corrections:
        limitations.append(
            f"{len(unmatched_corrections)} shot correction(s) matched no shot in this analysis and were not applied.")
    if team is not None and team.status != "resolved":
        limitations.append(f"Kit-colour grouping unresolved: {team.reason}")
    if team is not None and team.status == "resolved" and team.method == "per_shot":
        limitations.append(team.reason)
    if team is not None and team.status == "resolved" and team.method == "user_kits":
        limitations.append(
            "Kit groups were set from players picked by the user, not found automatically: each track segment joined "
            "the picked kit its shirt colour is clearly closest to. Officials and staff dressed like a kit can still "
            "join it.")
    if team is not None and team.odd_shirts:
        limitations.append(
            f"{sum(team.odd_shirts.values())} track segment(s) were left out of the kit groups because their shirt does not "
            "look like the rest of that kit. They are usually officials or staff, but a player can be left out too.")
    if team is not None and team.third_colour:
        limitations.append(team.reason)
    if team is not None and team.crowded_shots:
        n = len(team.crowded_shots)
        limitations.append(
            f"In {n} shot{'s' if n != 1 else ''} one kit group had more people on screen at once than a team fields "
            f"({TC.MAX_PLAYERS_PER_TEAM}), such as a ceremony or a bench, so no track segment there was given a "
            f"kit group: {', '.join(team.crowded_shots)}.")
    if info.variable_frame_rate:
        limitations.append("Variable frame rate detected; timestamps come from presentation timestamps.")
    if enable_numbers:
        limitations.append(
            "Shirt numbers come from an experimental OpenCV digit reader that has not been evaluated on real footage; "
            "numbers are shown only when several frames agree. Names are never inferred; they appear only from a squad list "
            "the user enters in their browser."
        )
        if too_small:
            limitations.append(f"{too_small} stable track(s) were too small on screen for their shirt number to be read.")
    if detector_kind == "pitch_blob":
        limitations.append("The detector is a classical colour-segmentation method; players merging in crowds may be counted as one box.")
        if settings.detector_fallback and "detector" not in cfg:
            limitations.append(settings.detector_fallback)
    if detector_kind == "yolox":
        limitations.append(
            "The detector is YOLOX-S, trained on everyday photos (COCO), not on football: small or blurred distant players, "
            "and players in front of a busy background, can be missed. Everyone on the grass is boxed (officials, stewards, bench "
            "staff, ceremony volunteers), and people dressed close to a kit colour can join that kit group.")

    status = "completed" if (cov["coverage_ratio"] or 0) >= 0.8 and not unusable and (team is None or team.status == "resolved") else "completed_with_limitations"
    results = {
        "schema_version": SCHEMA_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "analysis_id": analysis_id,
        "video_id": video["id"],
        "source": {
            "type": "uploaded_file",
            "filename": video["original_filename"],
            "duration_seconds": round(duration, 3),
            "width": info.width,
            "height": info.height,
            "fps": round(info.fps, 3),
            "video_codec": info.video_codec,
            "probe": info.probe,
        },
        "analysis": {
            "status": status,
            "sample_fps": sample_fps,
            "detector_confidence": conf_threshold,
            "model_name": detector.name,
            "model_version": detector.version,
            "model_weights": getattr(detector, "model_file", None),
            "tracker": "sportiq-bytetrack-style 0.4.0 (shot-local, cv2.KalmanFilter + Hungarian, allows for camera movement, rejoin within shot, "
                       "split at kit-colour changes)",
            "track_rejoin": enable_rejoin,
            "track_rejoins": tracker.rejoin_count,
            "kit_change_splits": [
                {"track_id": tid, "pieces": piece_ids,
                 "at_seconds": [track_by_id[pid].observations[0].timestamp_seconds for pid in piece_ids[1:]]}
                for tid, (_, piece_ids) in kit_splits.items()
            ],
            "shot_corrections": {
                "given": len(cfg.get("shot_corrections") or []),
                "corrected_shots": corrected,
                "not_matched": unmatched_corrections,
            },
            "jersey_number_reader": f"{JN.READER_NAME} {JN.READER_VERSION}" if enable_numbers else None,
            "analysis_width": settings.analysis_width,
            "yolox_scale": getattr(detector, "scale", None),  # how large a picture YOLOX sees (Amendment 28)
            "sampled_frames": sampled,
            "raw_detections": raw_detection_count,
            "processing_seconds": round(time.perf_counter() - t0, 2),
            "started_at": started_at,
            "completed_at": _iso(),
        },
        "coverage": cov,
        "shots": shot_rows,
        "tracks": track_rows,
        "metrics": metric_block,
        "limitations": limitations,
        "artifacts": {
            "annotated_preview_url": f"/api/v1/artifacts/{analysis_id}/{writer.path.name}" if writer and writer.path else None,
            "annotated_preview_codec": writer.codec if writer else None,
            "source_video_url": f"/api/v1/videos/{video['id']}/stream",
            "heatmap_urls": heatmap_urls,
            "observations_csv_url": f"/api/v1/artifacts/{analysis_id}/observations.csv",
            "results_json_url": f"/api/v1/artifacts/{analysis_id}/results.json",
        },
    }
    _write_csv(out_dir / "observations.csv", track_rows)

    results["artifacts"]["broadcast_video_url"] = None
    results["artifacts"]["tactical_snapshot_url"] = None
    results["artifacts"]["runs_view_url"] = None
    results["broadcast"] = {"status": "disabled"}
    results["runs_view"] = {"status": "disabled"}
    if enable_broadcast:
        def render_progress(seconds: float) -> None:
            share = min(1.0, seconds / duration) if duration > 0 else 0.0
            repo.update_progress(analysis_id, "rendering", f"Rendering the broadcast view ({seconds:.0f}s of {duration:.0f}s).",
                                 report_pct + 3 + (96 - report_pct) * share)

        render_progress(0.0)
        try:
            out = BC.render_broadcast(
                path, out_dir, results, kit_paint,
                cameras, frame_size, info.fps, is_demo=is_demo_video, check_cancel=check_cancel,
                on_progress=render_progress,
            )
            if out["path"] is not None:
                results["artifacts"]["broadcast_video_url"] = f"/api/v1/artifacts/{analysis_id}/{out['path'].name}"
            if out["snapshot"]:
                results["artifacts"]["tactical_snapshot_url"] = f"/api/v1/artifacts/{analysis_id}/tactical_snapshot.png"
            results["broadcast"] = {
                "status": "rendered" if out["path"] is not None else "writer_unavailable",
                "renderer": out["renderer"], "codec": out["codec"], "fps": out["fps"], "size": out["size"],
                "snapshot": out["snapshot"], "mini_map": "calibrated_shots_only" if any(
                    any(h is not None for h in c.H) for c in cameras.values()) else "no_calibrated_shots",
            }
        except AnalysisCancelled:
            raise
        except Exception as exc:  # rendering is optional; never fail the analysis for it
            results["broadcast"] = {"status": "failed", "reason": type(exc).__name__}
        repo.update_progress(analysis_id, "rendering", "Rendering the runs view.", 97)
        try:
            out = RV.render_runs(path, out_dir, results, kit_paint, cameras, frame_size, info.fps, check_cancel=check_cancel)
            rendered = out.pop("path")
            results["runs_view"] = out
            if rendered is not None:
                results["artifacts"]["runs_view_url"] = f"/api/v1/artifacts/{analysis_id}/{rendered.name}"
        except AnalysisCancelled:
            raise
        except Exception as exc:
            results["runs_view"] = {"status": "failed", "reason": type(exc).__name__}
    results["analysis"]["processing_seconds"] = round(time.perf_counter() - t0, 2)
    return results


def _propagate_calibration(H_cal, samples, t_cal, inv_scale, interval):
    """Pitch <- source-pixel homography for every sampled frame of a shot.

    H_cal maps the source frame at t_cal to the pitch. Camera motion maps every
    sampled frame back to the shot's reference frame (analysis pixels). Frames
    on the far side of a lost motion estimate are left unprojected.
    """
    times = np.array([x[0] for x in samples])
    c = int(np.argmin(np.abs(times - t_cal)))
    if abs(times[c] - t_cal) > interval + 1e-6:
        return {}
    S = np.diag([inv_scale, inv_scale, 1.0])
    S_inv = np.diag([1.0 / inv_scale, 1.0 / inv_scale, 1.0])
    Hr_c_inv = np.linalg.inv(samples[c][1])
    out = {}
    for j, (ts, Hr, *_rest) in enumerate(samples):
        lo, hi = (c + 1, j) if j > c else (j + 1, c)
        if any(samples[k][2] == "lost" for k in range(lo, hi + 1)) and j != c:
            continue
        Hj = H_cal @ S @ Hr_c_inv @ Hr @ S_inv
        out[ts] = Hj / Hj[2, 2]
    return out


def _write_csv(path: Path, track_rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["track_id", "shot_id", "team_cluster", "jersey_number", "timestamp_seconds", "x1", "y1", "x2", "y2",
                    "foot_x", "foot_y", "pitch_x_m", "pitch_y_m", "confidence"])
        for t in track_rows:
            number = (t.get("jersey_number") or {}).get("value")
            for o in t["observations"]:
                px, py = (o["pitch_xy_m"] or [None, None])
                w.writerow([t["track_id"], t["shot_id"], t["team_cluster"], number, o["timestamp_seconds"], *o["bbox_xyxy"],
                            *o["footpoint_image_xy"], px, py, o["confidence"]])
