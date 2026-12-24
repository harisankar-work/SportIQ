"""Insights put together from the measured runs (Amendments 26 and 27)."""

import numpy as np
import pytest

from app.pipeline import insights as I
from app.pipeline import runs as R

from test_runs import CHECKED, SIZE, _group, _line, _track

SHOT = [{"shot_id": "shot_001", "pitch_calibration": CHECKED}]


def _insights(tracks, shots=SHOT, fps=5.0):
    out = I.find_insights(tracks, shots, R.find_runs(tracks, shots, SIZE, fps), SIZE, fps)
    return out, {v["kind"]: v for v in out["value"] or []}


def _two_kits(runners, standing):
    return [*_group(runners, "team_a", kmh=20, gap=7.0), *_group(standing, "team_b", kmh=2, gap=7.0, x=58, first=11)]


def test_one_kit_running_while_the_other_is_not():
    _, found = _insights(_two_kits(5, 5))
    v = found["more_running"]
    assert (v["team_cluster"], v["running"], v["measured"], v["other_running"], v["other_measured"]) == ("team_a", 5, 5, 0, 5)


def test_no_contrast_when_too_few_are_measured_or_both_kits_run():
    assert "more_running" not in _insights(_two_kits(5, 4))[1]
    both = [*_group(5, "team_a", kmh=20, gap=7.0), *_group(5, "team_b", kmh=20, gap=7.0, x=58, first=11)]
    assert "more_running" not in _insights(both)[1]


def test_someone_with_uneven_positions_is_unknown_and_not_called_standing():
    jumpy = _line(6, 3.0)
    jumpy[::2] += (0, 1.5)
    pace = I.pace_timeline([_track(jumpy)], {"shot_001"}, SIZE, 5.0)
    assert not any(kits["team_a"] for kits in pace.values())


def test_a_run_that_begins_or_ends_is_running_only_while_it_lasts():
    walk = _line(3, 3.0)
    run = walk[-1] + (_line(22, 2.4) - _line(22, 2.4)[0])[1:]
    pace = I.pace_timeline([_track(np.vstack([walk, run]))], {"shot_001"}, SIZE, 5.0)
    at = {t: kits["team_a"].get("shot_001_track_01") for (_, t), kits in pace.items()}
    assert at[0.4] is False and at[4.8] is True


@pytest.mark.parametrize("gap,together", [(3.0, True), (12.0, False)])
def test_two_that_run_side_by_side(gap, together):
    _, found = _insights(_group(2, kmh=20, gap=gap))
    assert ("ran_together" in found) == together
    if together:
        assert found["ran_together"]["within_m"] == 6 and found["ran_together"]["seconds"] == pytest.approx(3.0, abs=.25)


def test_runs_in_different_kits_are_not_together():
    pair = [_track(_line(20), "shot_001_track_01", team="team_a"), _track(_line(20, start=(44, 28)), "shot_001_track_02", team="team_b")]
    assert "ran_together" not in _insights(pair)[1]


def test_the_longest_run_needs_two_stretches_and_a_known_kit():
    run = lambda s, **kw: {"kept_up_seconds": s, "kept_up_from": 1.0, "team_cluster": "team_b", "speed_kmh": 19, "track_id": f"t{s}", "shot_id": "shot_001", **kw}  # noqa: E731
    assert I._long_run([run(2.6), run(3.0)]) is None and I._long_run([]) is None
    found = I._long_run([run(3.4), run(4.6), run(9.0, team_cluster="unresolved")])
    assert (found["track_id"], found["seconds"]) == ("t4.6", 4.6)


def test_a_long_run_is_found_from_the_tracks_and_a_short_one_is_not():
    long = _insights([_track(_line(24, 5.0))])[1]
    assert 3.2 <= long["long_run"]["seconds"] <= 5.0
    assert "long_run" not in _insights([_track(_line(12, 5.0))])[1]


def test_where_the_runs_went_is_only_said_when_it_is_most_of_them():
    run = lambda **kw: {"start_seconds": 1.0, "goal_from_m": 30, "goal_to_m": 22, "end_area": "middle", **kw}  # noqa: E731
    kinds = lambda runs: {v["kind"]: (v["runs"], v["of"]) for v in I._where(runs)}  # noqa: E731
    assert kinds([run()] * 3) == {"towards_goal": (3, 3)}
    assert kinds([run()] * 2) == {}
    assert kinds([run(end_area="penalty_area", goal_to_m=29)] * 3 + [run(goal_from_m=None, goal_to_m=None)]) == {"ended_in_box": (3, 4)}


def test_no_insights_without_a_checked_calibration():
    out, _ = _insights(_two_kits(5, 5), [{"shot_id": "shot_001", "pitch_calibration": None}])
    assert out["value"] is None and out["status"] == "requires_pitch_calibration"
