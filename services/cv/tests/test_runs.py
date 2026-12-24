"""Running speeds and the runs view (Amendment 23)."""

import cv2
import numpy as np
import pytest

from app.demo import synthetic as S
from app.pipeline import moments as M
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


# ------------------------------------------------------------------ details of a run and the "at least" numbers (Amendment 24)
def test_a_run_says_how_far_and_from_where_to_where():
    r = _find([_track(_line(18, 1.6, start=(44, 25), towards=(1, 0)))])["value"][0]
    assert r["moved_m"] == 8 and r["start_area"] == r["end_area"] == "middle" and r["opponent_within_m"] is None


@pytest.mark.parametrize("xy,area", [((5, 34), "penalty_area"), ((100, 34), "penalty_area"), ((16.6, 34), "middle"), ((5, 10), "wing"),
                                     ((50, 60), "wing"), ((52, 34), "middle"), ((-1, 34), "off_the_pitch")])
def test_parts_of_the_pitch(xy, area):
    assert R.area_of(xy) == area


def test_opponent_distance_leaves_room_for_error_and_only_uses_the_other_kit():
    run = _track(_line(20, 1.6, start=(44, 25), towards=(1, 0)))
    still = lambda x, tid, team: _track(np.repeat([[x, 25.0]], 9, axis=0), tid, team=team)  # noqa: E731
    others = [still(47.4, "shot_001_track_02", "team_b"), still(45.0, "shot_001_track_03", "team_a"), still(45.5, "shot_001_track_04", "unresolved")]
    assert _find([run, *others])["value"][0]["opponent_within_m"] == 6  # 3.4 m, and 2.3 m of room
    assert _find([run, still(54.0, "shot_001_track_02", "team_b")])["value"][0]["opponent_within_m"] is None  # too far to matter
    assert _find([{**run, "team_cluster": "unresolved"}, *others])["value"][0]["opponent_within_m"] is None


def _moments(tracks, calib=CHECKED, fps=5.0):
    return M.find_moments(tracks, [{"shot_id": "shot_001", "pitch_calibration": calib}], SIZE, fps)


def _group(n, team="team_a", kmh=0, gap=8.0, first=1, x=44, **kw):
    return [_track(_line(kmh, 3.0, start=(x, 20 + gap * i), towards=(1, 0)), f"shot_001_track_{first + i:02d}", team=team, **kw) for i in range(n)]


def test_people_are_counted_per_kit_and_only_when_they_run():
    out = _moments([*_group(3, kmh=20), *_group(2, "team_b", kmh=6, x=52, first=11), *_group(4, "unresolved", kmh=20, x=48, first=21)])
    assert out["status"] == "available"
    assert out["value"]["team_a"]["running_together"]["at_least"] == 3
    assert not any(out["value"]["team_b"].values())


def test_numbers_over_time_agree_with_the_busiest_moment():
    out = _moments([*_group(3, kmh=20), *_group(2, "team_b", kmh=6, x=52, first=11)])
    rows = {r["team_cluster"]: r for r in out["over_time"]}
    assert set(rows) == {"team_a", "team_b"} and all(r["shot_id"] == "shot_001" for r in rows.values())
    a = rows["team_a"]
    assert len(a["timestamps"]) == len(a["running_together"]) == len(a["in_penalty_area"]) == 16
    assert max(a["running_together"]) == out["value"]["team_a"]["running_together"]["at_least"] == 3
    assert "over_time" not in _moments(_group(3), {**CHECKED, "fit_check": "unverified_minimum_points"})


def test_a_missed_person_can_only_lower_the_numbers():
    everyone = _group(4, kmh=20)
    full = _moments(everyone)["value"]["team_a"]
    for i in range(4):
        fewer = _moments(everyone[:i] + everyone[i + 1:])["value"]["team_a"]
        assert fewer["running_together"]["at_least"] == full["running_together"]["at_least"] - 1


def test_two_boxes_on_one_person_count_once_and_a_flicker_does_not_count():
    assert _moments(_group(2, kmh=20, gap=0.2))["value"] is None
    counts = [(i * 0.2, n) for i, n in enumerate((1, 3, 3, 1, 2, 2, 2, 1))]
    assert [n for _, n in M._steady(counts, 0.2)] == [1, 1, 1, 1, 2, 2, 2, 1]
    assert [n for _, n in M._steady([(0.0, 2), (0.2, 2), (1.4, 2)], 0.2)] == [0, 0, 0]  # pictures missing in between


def test_overlapping_boxes_are_not_counted():
    tracks = _group(3, kmh=20)
    for a, b in zip(tracks[0]["observations"], tracks[1]["observations"]):  # one box that covers both people
        a["bbox_xyxy"] = [min(a["bbox_xyxy"][0], b["bbox_xyxy"][0]), min(a["bbox_xyxy"][1], b["bbox_xyxy"][1]),
                          max(a["bbox_xyxy"][2], b["bbox_xyxy"][2]), max(a["bbox_xyxy"][3], b["bbox_xyxy"][3])]
    assert _moments(tracks)["value"] is None


def test_only_a_single_missed_picture_is_filled_in():
    times = {0.0, 0.2, 0.4, 0.6, 0.8, 1.0}
    seen = [(0.0, [0, 0]), (0.4, [4, 0]), (1.0, [5, 0])]
    filled = {t: p.tolist() for t, p in M._without_short_gaps(seen, times)}
    assert filled == {0.0: [0, 0], 0.2: [2, 0], 0.4: [4, 0], 1.0: [5, 0]}


def test_people_on_the_line_of_the_box_are_not_counted_as_inside():
    assert M._well_inside_a_box((15.9, 34)) and M._well_inside_a_box((95, 34))
    assert not any(M._well_inside_a_box(p) for p in ((16.3, 34), (10, 14.0), (-0.2, 34), (50, 34)))


def test_no_team_numbers_without_a_checked_calibration():
    out = _moments(_group(3), {**CHECKED, "fit_check": "unverified_minimum_points"})
    assert out["value"] is None and out["status"] == "requires_checked_calibration"


def test_the_video_shows_the_numbers_as_at_least():
    frame, results, cams, _ = _scene()
    results = {**results, "tracks": _group(3, kmh=20), "analysis": {"sample_fps": 5.0}}
    results["shots"][0]["pitch_calibration"] = CHECKED
    r = V.RunsRenderer(results, V.team_palette(None), SIZE, SIZE, cams)
    assert r.counts_at("shot_001", 1.0) == [("team_a", "3+ running")]
    assert r.counts_at("shot_002", 4.0) == [] and r.draw(frame, 1.0) is not None


# ------------------------------------------------------------------ how long, how near the goal, and the end thirds (Amendment 25)
def test_metres_to_the_goal_are_for_the_goal_the_run_ended_near():
    d = lambda a, b: R.goal_distances({"from": np.array(a, float), "to": np.array(b, float)})  # noqa: E731
    assert d((30, 34), (20, 34)) == (30, 20)
    assert d((75, 34), (85, 34)) == (30, 20)  # the other end
    assert d((0, 34 + 3.66 + 8), (2, 34)) == (8, 2)  # from the post, not the middle of the goal
    assert d((60, 34), (52, 34)) is None  # near halfway it isn't clearly about either goal


def test_a_run_is_kept_up_only_while_it_goes_on():
    run = _line(20, 3.0)
    stand = np.repeat(run[-1:], 12, axis=0)
    r = _find([_track(np.vstack([np.repeat(run[:1], 8, axis=0), run, stand]))])["value"][0]
    assert 2.4 <= r["kept_up_seconds"] <= 3.8 and 1.0 <= r["kept_up_from"] <= r["start_seconds"]


def test_two_runs_with_a_rest_in_between_are_not_joined():
    first = _line(20, 2.0)
    rest = np.repeat(first[-1:], 12, axis=0)
    second = first[-1] + (_line(20, 2.0) - _line(20, 2.0)[0])
    assert _find([_track(np.vstack([first, rest, second]))])["value"][0]["kept_up_seconds"] < 3.2


def test_a_gap_in_the_positions_ends_the_kept_up_time():
    whole = _find([_track(_line(18, 5.0))])["value"][0]["kept_up_seconds"]
    broken = _find([_track(_line(18, 5.0), drop=(12, 13, 14))])["value"][0]["kept_up_seconds"]
    assert whole == 5.0 and broken <= 2.4


def test_people_in_the_end_third_need_to_be_well_inside_it():
    assert M._well_inside_an_end_third((34.4, 5)) and M._well_inside_an_end_third((71, 60))
    assert not any(M._well_inside_an_end_third(p) for p in ((34.8, 34), (52, 34), (-1, 34), (10, 69)))
    both_ends = [np.array([x, 30.0]) for x in (10, 20, 30, 90)]
    assert M._most_at_one_end(both_ends, M._well_inside_an_end_third) == 3
