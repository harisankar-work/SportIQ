import numpy as np

from app.pipeline import metrics as M


def test_heatmap_normalised_by_observation_time():
    pts = [(0.5, 0.5)] * 10
    a = M.accumulate_heatmap(pts, 0.2, 2.0)
    b = M.accumulate_heatmap(pts * 3, 0.2, 6.0)  # three times longer, same behaviour
    assert np.allclose(a, b)
    assert np.isclose(a.sum(), 1.0, atol=1e-3)  # one player on screen on average


def test_heatmap_unavailable_without_observations():
    assert M.accumulate_heatmap([], 0.2, 0.0) is None
    assert M.heatmap_to_list(None) is None
    assert M.zone_shares([]) is None


def test_coverage_counts_only_good_shots_with_tracks():
    shots = [
        M.ShotSummary("shot_001", 0, 10, "wide", "good", 5),
        M.ShotSummary("shot_002", 10, 14, "close_up_or_non_pitch", "unusable", 0),
        M.ShotSummary("shot_003", 14, 20, "wide", "good", 1),  # too few stable tracks
    ]
    c = M.coverage(shots, 20.0)
    assert c["usable_shot_seconds"] == 10
    assert c["coverage_ratio"] == 0.5
    assert c["wide_shot_seconds"] == 16
    assert M.coverage_quality(c["coverage_ratio"]) == "good"
    assert M.coverage_quality(None) == "unavailable"
    assert M.coverage_quality(0.0) == "unavailable"


def test_track_flags():
    assert "short_track" in M.track_flags(2, [0, 1], 0.9)
    assert "fragmented" in M.track_flags(4, [0, 1, 5, 6], 0.9)
    assert "low_confidence" in M.track_flags(5, [0, 1, 2, 3, 4], 0.4)
    assert M.track_flags(5, [0, 1, 2, 3, 4], 0.9) == []


def test_unsupported_metrics_are_null_not_zero():
    u = M.unsupported()
    assert u["value"] is None and u["status"] == "not_supported_by_highlights"
