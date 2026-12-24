"""Camera-motion compensation, calibration propagation and broadcast rendering."""

import json

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from app.demo import synthetic as S
from app.pipeline import broadcast as BC
from app.pipeline.camera_motion import CameraMotionEstimator, PictureShift
from app.pipeline.runner import _propagate_calibration
from app.schemas import AnalysisConfig


def _frame(t: float) -> np.ndarray:
    return S.render_pitch(S.camera_at(t))


def test_camera_motion_recovers_pan():
    est = CameraMotionEstimator()
    t0, t1 = 2.0, 2.4  # wide shot 1, camera panning right
    assert est.update(_frame(t0)).status == "reference"
    step = est.update(_frame(t1))
    assert step.status == "tracked" and step.inliers >= 12
    # A pitch point seen at t1 must map back to where it was in the t0 frame.
    for p in [(40.0, 20.0), (60.0, 50.0), (52.5, 34.0)]:
        img1 = S.project(S.camera_at(t1), [p])
        img0 = S.project(S.camera_at(t0), [p])
        back = cv2.perspectiveTransform(img1.reshape(-1, 1, 2), step.H_ref_from_cur).reshape(-1, 2)
        assert np.linalg.norm(back - img0) < 1.5


def test_camera_motion_reports_lost_on_non_pitch_frames():
    est = CameraMotionEstimator()
    est.update(_frame(1.0))
    blank = np.zeros((720, 1280, 3), np.uint8)
    assert est.update(blank).status == "lost"


def test_picture_shift_follows_the_pan_and_is_unknown_when_nothing_matches():
    shift, t0, t1 = PictureShift(), 2.0, 2.2
    assert shift.update(_frame(t0)) is None  # nothing to compare with yet
    M = shift.update(_frame(t1))
    for p in [(40.0, 20.0), (60.0, 50.0), (52.5, 34.0)]:
        then, now = (S.project(S.camera_at(t), [p]).reshape(2) for t in (t0, t1))
        assert np.linalg.norm(M[:, :2] @ then + M[:, 2] - now) < 3
    assert shift.update(np.zeros((720, 1280, 3), np.uint8)) is None
    shift.reset()
    assert shift.update(_frame(t1)) is None  # a new shot starts afresh


def test_propagation_skips_frames_beyond_a_lost_step():
    I = np.eye(3)
    samples = [(0.0, I, "reference", 0), (0.2, I, "tracked", 50), (0.4, I, "lost", 0), (0.6, I, "tracked", 50)]
    out = _propagate_calibration(np.eye(3), samples, 0.0, 1.0, 0.2)
    assert sorted(out) == [0.0, 0.2]
    # calibration frame must have been sampled
    assert _propagate_calibration(np.eye(3), samples, 5.0, 1.0, 0.2) == {}


def test_timed_calibration_schema():
    cfg = AnalysisConfig(enable_pitch_calibration=True, pitch_calibrations_by_time=[
        {"t": 1.5, "image_points": [[0, 0], [1, 0], [1, 1], [0, 1]], "pitch_points": [[0, 0], [1, 0], [1, 1], [0, 1]]}])
    assert cfg.pitch_calibrations_by_time[0].t == 1.5
    with pytest.raises(ValidationError):
        AnalysisConfig(pitch_calibrations_by_time=[{"t": -1, "image_points": [[0, 0]] * 4, "pitch_points": [[0, 0]] * 4}])
    with pytest.raises(ValidationError):
        AnalysisConfig(calibration_source="anything")


def test_demo_calibrations_are_exact():
    from app.pipeline.pitch_calibration import calibrate

    cfg = S.demo_analysis_config()
    assert cfg["calibration_source"] == "demo_generator" and len(cfg["pitch_calibrations_by_time"]) == 4
    for c in cfg["pitch_calibrations_by_time"]:
        assert calibrate(c["image_points"], c["pitch_points"]).reprojection_error_m < 0.05


def test_vivid_palette_and_minimap_render():
    pal = BC.team_palette({"team_a": (40, 40, 160), "team_b": (160, 100, 30)})
    assert pal["unresolved"] == BC.NEUTRAL and pal["team_a"] != pal["team_b"]
    # near-identical measured colours fall back to a distinguishable pair
    assert BC.team_palette({"team_a": (100, 100, 100), "team_b": (104, 100, 100)})["team_a"] == BC.FALLBACK["team_a"]
    pc = BC.PitchCanvas(320)
    view = np.array([[30, 0], [75, 0], [80, 68], [25, 68]], float)
    img = pc.render([("team_a", 10, (40, 30)), ("team_b", None, (60, 40)), ("team_a", 7, None)], pal, view)
    assert img.shape == (pc.h, 320, 3)
    x, y = pc.px([(40, 30)])[0].astype(int)
    assert np.linalg.norm(img[y, x].astype(int) - np.array(pal["team_a"])) < 40  # the dot is drawn in kit colour
    # outside the camera view is dimmed, zones only inside it
    assert img[pc.h // 2, 5].mean() < pc.base[pc.h // 2, 5].mean()


def test_camera_view_polygon_matches_demo_geometry():
    Hc = S.camera_at(1.0)  # pitch -> image
    poly = BC.camera_view_polygon(np.linalg.inv(Hc), 1280, 720)
    assert poly is not None
    xs, ys = poly[:, 0], poly[:, 1]
    assert ys.min() <= 1 and ys.max() >= 67  # wide camera sees both touchlines
    assert xs.min() < 20 and xs.max() > 85  # far edge spans most of the pitch length
    near = poly[poly[:, 1] > 60]
    assert 10 < near[:, 0].min() < 25 and 80 < near[:, 0].max() < 95  # near edge is narrower (perspective)


def test_a_skipped_shot_says_who_left_it_out(monkeypatch):
    """A shot the user left out (Amendment 15) is not described as a close-up, which SportIQ would have decided."""
    drawn = []
    monkeypatch.setattr(BC.cv2, "putText", lambda img, text, *a, **k: drawn.append(text))
    shot = {"shot_id": "shot_001", "start_seconds": 0.0, "end_seconds": 5.0, "shot_type": "wide", "quality": "unusable"}

    def message(correction):
        drawn.clear()
        r = BC.BroadcastRenderer({"tracks": [], "shots": [{**shot, "user_correction": correction}]}, {}, (1280, 720), (1280, 720), {})
        r._hud(np.zeros((720, 1280, 3), np.uint8), r.state(1.0))
        return [t for t in drawn if t.startswith("No player overlay")]

    assert message({"shot_type": None, "use": False}) == ["No player overlay: shot left out by the user"]
    assert message(None) == ["No player overlay: close-up or replay"]


def test_timeline_interpolates_and_respects_gaps():
    row = {"track_id": "shot_001_track_01", "shot_id": "shot_001", "stable": True, "team_cluster": "team_a",
           "jersey_number": {"status": "read", "value": 9},
           "observations": [
               {"timestamp_seconds": 0.0, "bbox_xyxy": [0, 0, 10, 30], "pitch_xy_m": [10, 10]},
               {"timestamp_seconds": 0.2, "bbox_xyxy": [10, 0, 20, 30], "pitch_xy_m": [12, 10]},
               {"timestamp_seconds": 2.0, "bbox_xyxy": [50, 0, 60, 30], "pitch_xy_m": None}]}
    tl = BC.build_timelines([row])["shot_001"][0]
    box, pxy = tl.at(0.1)
    assert box[0] == pytest.approx(5) and pxy[0] == pytest.approx(11)
    assert tl.at(1.0) is None  # 1.8 s gap: not interpolated
    assert tl.at(3.0) is None
    assert tl.number == 9


def test_demo_broadcast_render_with_calibration(client_factory, demo_clip):
    """Integration: demo + generator calibration -> calibrated shots, accurate pitch positions, rendered artefacts."""
    client, upload, process_one = client_factory
    v = upload(client, demo_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"], "config": S.demo_analysis_config()}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()

    calibrated = [s for s in res["shots"] if s["pitch_calibration"]["status"] == "calibrated"]
    assert len(calibrated) == 4
    assert all(s["pitch_calibration"]["camera_motion"]["lost_frames"] == 0 for s in calibrated)
    assert all(s["pitch_calibration"]["fit_check"] == "checked" for s in calibrated)  # demo gives 5+ landmarks

    # projected positions vs ground truth (nearest GT player in the same frame)
    truth = json.loads(demo_clip.with_name(demo_clip.name.replace(".webm", ".groundtruth.json")).read_text())
    gt = {round(f["timestamp_seconds"], 2): [b["pitch_xy_m"] for b in f["boxes"]] for f in truth["frames"]}
    errs = []
    for t in res["tracks"]:
        if not t["stable"]:
            continue
        for o in t["observations"]:
            if o["pitch_xy_m"] and gt.get(round(o["timestamp_seconds"], 2)):
                d = np.linalg.norm(np.array(gt[round(o["timestamp_seconds"], 2)]) - np.array(o["pitch_xy_m"]), axis=1)
                errs.append(d.min())
    assert len(errs) > 1000
    assert np.median(errs) < 0.75 and np.percentile(errs, 90) < 2.0

    b = res["broadcast"]
    assert b["status"] == "rendered" and b["mini_map"] == "calibrated_shots_only"
    assert b["snapshot"]["team_shape_visible"]["team_a"]["visible_players"] >= 3
    # the runs view shows the four calibrated shots only, and the speeds match the generator's known paths
    assert res["runs_view"]["status"] == "rendered"
    placed = sum(s["end_seconds"] - s["start_seconds"] for s in calibrated)
    assert abs(res["runs_view"]["frames"] - placed * res["runs_view"]["fps"]) <= 10
    runs = res["metrics"]["runs"]
    assert runs["status"] == "available" and len(runs["value"]) >= 8
    path = {(round(f["timestamp_seconds"], 2), b["gt_id"]): b["pitch_xy_m"] for f in truth["frames"] for b in f["boxes"]}
    for run in runs["value"]:
        obs = [o for o in next(t for t in res["tracks"] if t["track_id"] == run["track_id"])["observations"]
               if o["pitch_xy_m"] and run["start_seconds"] - 1e-3 <= o["timestamp_seconds"] <= run["end_seconds"] + 1e-3]
        t0, t1 = (round(o["timestamp_seconds"], 2) for o in (obs[0], obs[-1]))
        who = min((g for t, g in path if t == t0), key=lambda g: np.linalg.norm(np.subtract(path[t0, g], obs[0]["pitch_xy_m"])))
        true_kmh = 3.6 * np.linalg.norm(np.subtract(path[t1, who], path[t0, who])) / (t1 - t0)
        assert abs(run["speed_kmh"] - true_kmh) < 3
    for key in ("broadcast_video_url", "tactical_snapshot_url", "runs_view_url"):
        r = client.get(res["artifacts"][key])
        assert r.status_code == 200 and len(r.content) > 10_000
    cap = cv2.VideoCapture(str(client.repo.artifact_path(a["analysis_id"], "broadcast.webm")))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[1] == 1280 and (n == 0 or n >= 400)


def test_uncalibrated_upload_renders_without_minimap(client_factory, short_clip):
    client, upload, process_one = client_factory
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    assert res["broadcast"]["status"] == "rendered"
    assert res["broadcast"]["mini_map"] == "no_calibrated_shots"
    assert res["artifacts"]["tactical_snapshot_url"] is None
    assert res["runs_view"]["status"] == "no_calibrated_shots" and res["artifacts"]["runs_view_url"] is None
    assert res["metrics"]["runs"]["value"] is None and res["metrics"]["runs"]["status"] == "requires_pitch_calibration"
    assert all(o["pitch_xy_m"] is None for t in res["tracks"] for o in t["observations"])


def test_broadcast_can_be_switched_off(client_factory, short_clip):
    client, upload, process_one = client_factory
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"], "config": {"enable_broadcast_render": False}}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    assert res["broadcast"] == {"status": "disabled"} and res["runs_view"] == {"status": "disabled"}
    assert res["artifacts"]["broadcast_video_url"] is None


def test_demo_endpoint_suggests_generator_calibration(client_factory):
    client, _, _ = client_factory
    r = client.post("/api/v1/demo")
    assert r.status_code == 201
    cfg = r.json()["suggested_config"]
    assert cfg["calibration_source"] == "demo_generator" and cfg["enable_pitch_calibration"] is True
    AnalysisConfig(**cfg)  # valid against the public schema


def test_close_up_calibration_is_rejected(client_factory, demo_clip):
    client, upload, process_one = client_factory
    v = upload(client, demo_clip).json()
    pts = {"image_points": [[100, 100], [1100, 100], [1100, 600], [100, 600]], "pitch_points": [[40, 10], [65, 10], [65, 58], [40, 58]]}
    cfg = {"enable_pitch_calibration": True, "enable_broadcast_render": False, "enable_jersey_numbers": False,
           "pitch_calibrations_by_time": [{"t": 10.0, **pts}]}  # 10 s is inside the replay close-up
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"], "config": cfg}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    replay = next(s for s in res["shots"] if s["start_seconds"] <= 10.0 < s["end_seconds"])
    assert replay["pitch_calibration"]["status"] == "rejected_not_wide"


@pytest.fixture
def client_factory(tmp_path):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from app.config import load_settings
    from app.main import create_app
    from app.worker import process_one

    from test_api import upload

    settings = replace(load_settings(), data_dir=tmp_path, embedded_worker=False)
    app = create_app(settings)
    with TestClient(app) as c:
        c.repo = app.state.repo
        c.settings = settings
        yield c, upload, process_one
