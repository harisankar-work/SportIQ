import pytest

from app.pipeline import metrics as M
from app.pipeline.shot_corrections import decide_shots, match_corrections
from app.pipeline.shot_detection import Shot, ShotSegmenter

WIDE, MEDIUM, CLOSE = "wide", "medium_or_unknown", "close_up_or_non_pitch"


def shot(i, start, end, green):
    return Shot(i, start, end, green_ratios=[green], frame_count=1)


SHOTS = [shot(0, 0, 10, 0.6), shot(1, 10, 14, 0.05), shot(2, 14, 20, 0.25), shot(3, 20, 21, 0.6)]


def decide(*corrections):
    return decide_shots(ShotSegmenter(), SHOTS, list(corrections))


def test_without_corrections_the_automatic_decision_stands():
    out, unmatched = decide()
    assert [(d.shot_type, d.quality) for d in out.values()] == [
        (WIDE, "good"), (CLOSE, "unusable"), (MEDIUM, "limited"), (WIDE, "limited")]
    assert unmatched == [] and all(d.correction_row() is None for d in out.values())


@pytest.mark.parametrize("change,quality,row", [
    ({"start_seconds": 0, "end_seconds": 10, "use": False}, "unusable", {"shot_type": None, "use": False}),
    ({"start_seconds": 0, "end_seconds": 10, "shot_type": MEDIUM}, "limited", {"shot_type": MEDIUM, "use": None}),
    ({"start_seconds": 0, "end_seconds": 10, "shot_type": CLOSE}, "unusable", {"shot_type": CLOSE, "use": None}),
    ({"start_seconds": 10, "end_seconds": 14, "use": True}, "limited", {"shot_type": None, "use": True}),
    ({"start_seconds": 10, "end_seconds": 14, "shot_type": WIDE}, "good", {"shot_type": WIDE, "use": None}),
    ({"start_seconds": 14, "end_seconds": 20, "shot_type": WIDE, "use": False}, "unusable", {"shot_type": WIDE, "use": False}),
    # A shot too short to be good stays limited, whatever its type.
    ({"start_seconds": 20, "end_seconds": 21, "shot_type": WIDE, "use": True}, "limited", None),
    # Repeating what SportIQ decided is not a correction.
    ({"start_seconds": 10, "end_seconds": 14, "use": False}, "unusable", None),
])
def test_a_correction_changes_its_shot_only(change, quality, row):
    out, unmatched = decide(change)
    target = next(s.shot_id for s in SHOTS if s.start_seconds == change["start_seconds"])
    assert unmatched == []
    assert out[target].quality == quality and out[target].correction_row() == row
    auto, _ = decide()
    assert out[target].auto_quality == auto[target].quality and out[target].auto_shot_type == auto[target].shot_type
    assert all(out[s] == auto[s] for s in out if s != target)


def test_corrections_are_matched_by_time_span():
    slightly_off = {"start_seconds": 10.2, "end_seconds": 14.0, "use": True}
    half_a_shot = {"start_seconds": 0, "end_seconds": 4, "use": False}  # a different cut: not this shot
    later = {"start_seconds": 10, "end_seconds": 14, "shot_type": WIDE}
    matched, unmatched = match_corrections(SHOTS, [slightly_off, half_a_shot, later])
    assert matched == {"shot_002": later} and unmatched == [half_a_shot]
    assert match_corrections([], [later]) == ({}, [later])


def test_a_left_out_wide_shot_is_not_usable_wide_footage():
    rows = [M.ShotSummary("shot_001", 0, 10, WIDE, "unusable", 0), M.ShotSummary("shot_002", 10, 16, WIDE, "good", 5)]
    c = M.coverage(rows, 20.0)
    assert c["wide_shot_seconds"] == 6 and c["usable_shot_seconds"] == 6
