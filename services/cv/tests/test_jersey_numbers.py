"""Shirt-number reading: classifier, single-frame reads, voting and cross-shot linking."""

import numpy as np
import pytest

from app.demo.synthetic import KIT_A, KIT_B, _draw_player, _pitch_background
from app.pipeline import jersey_numbers as JN


@pytest.fixture(scope="module")
def clf():
    return JN.get_classifier()


def player_frame(number, scale, kit=KIT_A, team="A"):
    img = _pitch_background(0.0)
    bbox = _draw_player(img, 640, 600, kit, team, scale=scale, number=number)
    return img, bbox


def test_classifier_on_held_out_renders(clf):
    rng = np.random.default_rng(2024)  # different seed from training
    ok = n = 0
    for d in range(10):
        for _ in range(40):
            g = JN.normalise_glyph(JN._augment_render(str(d), rng))
            if g is None:
                continue
            label, _ = clf.classify(g)
            n += 1
            ok += label == d
    assert ok / n >= 0.9


@pytest.mark.parametrize("number,kit,team", [(7, KIT_A, "A"), (10, KIT_A, "A"), (23, KIT_B, "B"), (6, KIT_B, "B")])
def test_reads_number_on_large_player(clf, number, kit, team):
    img, bbox = player_frame(number, 2.8, kit, team)
    r = JN.read_number(img, bbox, clf)
    assert r.status == "read" and r.value == number


def test_small_player_is_too_small_not_guessed(clf):
    img, bbox = player_frame(10, 1.0)
    assert JN.read_number(img, bbox, clf) == JN.NumberRead("too_small")


def test_plain_shirt_has_no_digits(clf):
    img, bbox = player_frame(None, 2.8)
    assert JN.read_number(img, bbox, clf).value is None


def test_merged_box_is_rejected(clf):
    img, bbox = player_frame(10, 2.8)
    wide = [bbox[0] - 60, bbox[1], bbox[2] + 60, bbox[3]]  # aspect of two players side by side
    assert JN.read_number(img, wide, clf).status == "unreadable"


def R(v, c=0.9):
    return JN.NumberRead("read", v, c)


def test_aggregate_requires_agreement():
    assert JN.aggregate_reads([R(10)] * 4 + [R(1)])["value"] == 10
    assert JN.aggregate_reads([R(10), R(10)])["status"] == "unreadable"
    # Three agreeing frames are no longer enough (every wrong real-footage read had exactly 3).
    three = JN.aggregate_reads([R(10)] * 3)
    assert three["status"] == "unreadable" and three["value"] is None
    assert JN.aggregate_reads([R(10)] * 4)["value"] == 10
    amb = JN.aggregate_reads([R(10)] * 4 + [R(16)] * 4)
    assert amb["status"] == "ambiguous" and amb["value"] is None
    small = JN.aggregate_reads([JN.NumberRead("too_small")] * 5)
    assert small["status"] == "too_small" and small["value"] is None
    assert JN.aggregate_reads([])["status"] == "not_attempted"


def test_shape_below_a_clipped_number_is_not_read():
    # A large shape cut off by the top edge sits right above the candidate: the real number is
    # outside the crop, so the candidate is not trusted.
    mask = np.zeros((72, 60), bool)
    mask[0:26, 18:42] = True          # clipped print at the top edge
    mask[30:64, 20:40] = True         # blob below it
    mask[34:60, 25:35] = False
    assert JN._digit_components(mask) is None
    # Same blob with nothing clipped above it is still a candidate.
    mask[0:26] = False
    assert JN._digit_components(mask)


def test_a_lone_one_is_never_reported():
    # Arms, posts and seams read as "1" across many frames; agreement does not make it trustworthy.
    r = JN.aggregate_reads([R(1)] * 8)
    assert r["status"] == "unreadable" and r["value"] is None and r["reason"].startswith("lone_one")
    assert JN.aggregate_reads([R(11)] * 4)["value"] == 11  # two digits are still fine
    assert JN.aggregate_reads([R(10)] * 4)["value"] == 10


def track(tid, shot, team, number, t0, t1, status="read"):
    return {
        "track_id": tid, "shot_id": shot, "team_cluster": team, "stable": True, "observed_duration_seconds": t1 - t0,
        "jersey_number": {"status": status, "value": number if status == "read" else None},
        "observations": [{"timestamp_seconds": t0}, {"timestamp_seconds": t1}],
    }


def test_link_numbers_across_shots_and_flags_conflicts():
    rows = [
        track("s1_t1", "s1", "team_a", 10, 0, 5),
        track("s3_t2", "s3", "team_a", 10, 20, 25),
        track("s3_t3", "s3", "team_b", 10, 20, 25),  # same number, other kit: separate group
        track("s3_t4", "s3", "team_b", 7, 20, 24),
        track("s3_t5", "s3", "team_b", 7, 22, 25),  # overlaps s3_t4 in time -> conflict
        track("s3_t6", "s3", "unresolved", 9, 20, 25),
        track("s3_t7", "s3", "team_a", None, 20, 25, status="too_small"),
    ]
    groups, unlinked = JN.link_numbers(rows)
    by_key = {(g["kit_group"], g["number"]): g for g in groups}
    assert by_key[("team_a", 10)]["shot_ids"] == ["s1", "s3"] and not by_key[("team_a", 10)]["conflict"]
    assert by_key[("team_b", 10)]["track_ids"] == ["s3_t3"]
    assert by_key[("team_b", 7)]["conflict"] is True
    assert unlinked == ["s3_t6"]
    assert len(groups) == 3
