"""Running speeds and the runs view (Amendment 23)."""

import cv2
import numpy as np
import pytest

from app.demo import synthetic as S
from app.pipeline import runs as R
from app.pipeline import runs_view as V
from app.pipeline.broadcast import ShotCamera
from app.pipeline.team_clustering import TeamResult, shirt_colours_bgr

SIZE = (1280, 720)
CHECKED = {"status": "calibrated", "fit_check": "checked", "reprojection_error": 0.1, "holdout_error": 0.1}


def _camera(t=2.0):
    pitch = np.float32([[40, 10], [65, 10], [65, 60], [40, 60]])
    img = np.float32([S.project(S.camera_at(t), [tuple(p)]).reshape(2) for p in pitch])
    return cv2.getPerspectiveTransform(img, pitch)


def _track(xy, tid="shot_001_track_01", noise_px=0.0, seed=0, dt=0.2, drop=(), team="team_a"):
    """A track whose feet are seen by the demo camera, with the box bottom off by some pixels."""
    H, rng, obs = _camera(), np.random.default_rng(seed), []
    foot = cv2.perspectiveTransform(np.asarray(xy, float).reshape(-1, 1, 2), np.linalg.inv(H)).reshape(-1, 2)
    foot += rng.normal(0, noise_px, foot.shape) if noise_px else 0
    seen = cv2.perspectiveTransform(foot[:, None], H)[:, 0]
    for i, ((x, y), p) in enumerate(zip(foot, seen)):
        if i not in drop:
            obs.append({"timestamp_seconds": round(i * dt, 3), "bbox_xyxy": [x - 10, y - 50, x + 10, y],
                        "footpoint_image_xy": [x, y], "pitch_xy_m": [float(p[0]), float(p[1])]})
    return {"track_id": tid, "shot_id": "shot_001", "stable": True, "team_cluster": team, "observations": obs}


def _line(kmh, seconds=3.0, start=(44, 25), towards=(1, 0.4), dt=0.2):
    u = np.array(towards, float) / np.linalg.norm(towards)
    return np.array(start, float) + np.arange(0, seconds + 1e-6, dt)[:, None] * u * kmh / 3.6


def _find(tracks, calib=CHECKED, fps=5.0):
    return R.find_runs(tracks, [{"shot_id": "shot_001", "pitch_calibration": calib}], SIZE, fps)


@pytest.mark.parametrize("kmh", [16, 20, 25])
def test_a_known_speed_is_recovered_when_the_boxes_are_a_little_off(kmh):
    errors = []
    for seed in range(20):
        out = _find([_track(_line(kmh), noise_px=1.0, seed=seed)])
        assert out["status"] == "available"
        errors.append(out["value"][0]["speed_kmh"] - kmh)
    assert abs(np.mean(errors)) <= 1.5 and np.max(np.abs(errors)) <= 3


def test_only_the_running_stretch_counts():
    stand = np.repeat(_line(0, 0), 10, axis=0)
    run = _line(20, 2.0)
    out = _find([_track(np.vstack([stand, run, np.repeat(run[-1:], 10, axis=0)]))])
    r = out["value"][0]
    assert abs(r["speed_kmh"] - 20) <= 1 and r["start_seconds"] >= 1.8 and r["end_seconds"] - r["start_seconds"] <= R.WINDOW_S + 0.05


def test_walking_is_not_a_run_and_gives_no_zero():
    out = _find([_track(_line(6))])
    assert out["value"] is None and out["status"] == "no_clear_run" and out["left_out"] == {"not_running": 1}


def test_a_box_that_moves_to_somebody_else_gives_no_speed():
    xy = _line(3, 2.0)
    xy[5:] += (6.0, 0.0)  # six metres in one step
    out = _find([_track(xy)])
    assert out["value"] is None and out["left_out"] == {"uneven_positions": 1}


def test_missing_positions_and_boxes_at_the_edge_give_no_speed():
    assert _find([_track(_line(20), drop=(4, 5, 6, 10, 11))])["value"] is None
    cut = _track(_line(20))
    for o in cut["observations"]:
        o["bbox_xyxy"][3] = SIZE[1] - 1  # the feet may be below the picture
    assert _find([cut])["left_out"] == {"no_position": 1}
    assert _find([_track(_line(20, 1.0))])["left_out"] == {"too_short": 1}


@pytest.mark.parametrize("calib,status", [
    ({"status": "not_attempted"}, "requires_pitch_calibration"),
    ({"status": "rejected", "fit_check": "checked"}, "requires_pitch_calibration"),
    ({**CHECKED, "fit_check": "unverified_minimum_points"}, "requires_checked_calibration"),
    ({**CHECKED, "holdout_error": 0.8}, "requires_closer_calibration"),
])
def test_no_speed_without_a_calibration_that_could_be_checked(calib, status):
    out = _find([_track(_line(20))], calib)
    assert out["value"] is None and out["status"] == status


def test_too_few_pictures_a_second_and_short_segments():
    assert _find([_track(_line(20))], fps=2.0)["status"] == "requires_5_pictures_a_second"
    assert _find([{**_track(_line(20)), "stable": False}])["status"] == "no_clear_run"


def test_paths_are_cut_where_a_box_jumps():
    xy = _line(10, 4.0)
    xy[10:] += (0, 8.0)
    parts = V.build_paths([_track(xy)])["shot_001"]
    assert len(parts) == 2
    assert all(np.linalg.norm(np.diff(p.xy, axis=0), axis=1).max() < R.MAX_STEP_MPS * V.GRID_S for p in parts)
    assert parts[0].index(3.0) is None and parts[1].index(3.0) is not None


def _scene():
    grass = np.full((720, 1280, 3), (50, 140, 70), np.uint8)
    track = _track(_line(20))
    x0, y0, x1, y1 = (int(v) for v in track["observations"][10]["bbox_xyxy"])
    grass[y0:y1, x0:x1] = (40, 40, 200)
    H = _camera()
    results = {"tracks": [track], "shots": [{"shot_id": "shot_001", "start_seconds": 0.0, "end_seconds": 3.0},
                                            {"shot_id": "shot_002", "start_seconds": 3.0, "end_seconds": 6.0}],
               "metrics": {"runs": _find([track])}}
    cams = {"shot_001": ShotCamera([0.0, 0.8, 1.6, 2.4, 3.0], [H] * 5), "shot_002": ShotCamera([3.0, 3.2], [None, None])}
    return grass, results, cams, (x0, y0, x1, y1)


def test_the_view_darkens_the_grass_keeps_people_lit_and_paints_the_run():
    grass, results, cams, (x0, y0, x1, y1) = _scene()
    r = V.RunsRenderer(results, {"team_a": (0, 255, 255), "unresolved": (255, 255, 255)}, SIZE, SIZE, cams)
    out = r.draw(grass, 2.0, hud=False)
    person = out[y0 + 12:y1 - 12, x0 + 6:x1 - 6].reshape(-1, 3).mean(0)
    assert np.abs(person - (40, 40, 200)).max() < 15
    dark = np.median(out.reshape(-1, 3), axis=0)
    assert dark[1] < 0.6 * 140
    painted = (out[..., 1] > 180) & (out[..., 2] > 180)
    assert painted.sum() > 150
    assert np.array_equal(r.draw(grass, 2.0, strength=0.0, hud=False), grass)  # faded out: the plain picture
    assert r.draw(grass, 4.0) is None  # nothing is drawn on a shot without a calibration


def test_someone_sportiq_missed_stays_lit_without_a_ring():
    grass, results, cams, _ = _scene()
    H = _camera()
    x, y = cv2.perspectiveTransform(np.array([[[52.0, 45.0]]]), np.linalg.inv(H))[0, 0].astype(int)
    grass[y - 50:y, x - 10:x + 10] = (200, 60, 40)
    r = V.RunsRenderer(results, {"team_a": (0, 255, 255), "unresolved": (255, 255, 255)}, SIZE, SIZE, cams)
    out = r.draw(grass, 2.0, hud=False)
    assert np.abs(out[y - 38:y - 12, x - 4:x + 4].reshape(-1, 3).mean(0) - (200, 60, 40)).max() < 15
    around = out[y + 2:y + 12, x - 25:x + 25]
    assert not ((around[..., 1] > 180) & (around[..., 2] > 180)).any()


def test_no_video_without_a_calibrated_shot(tmp_path):
    _, results, cams, _ = _scene()
    out = V.render_runs(tmp_path / "missing.webm", tmp_path, results, None, {"shot_002": cams["shot_002"]}, SIZE, 25.0)
    assert out == {"status": "no_calibrated_shots", "path": None} and not list(tmp_path.iterdir())


def test_kit_paint_comes_from_the_shirts():
    red = cv2.cvtColor(np.uint8([[[40, 30, 150]]]), cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)
    team = TeamResult(status="resolved", reason="", assignments={"a": ("team_a", .9), "b": ("team_a", .9), "ref": ("unresolved", .1)})
    paint = shirt_colours_bgr(team, {"a": [red, red], "b": [red], "ref": [red * 0]})
    assert set(paint) == {"team_a"} and np.abs(np.subtract(paint["team_a"], (40, 30, 150))).max() <= 6
