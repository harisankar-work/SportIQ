"""Tests for scripts/tracking_test.py: following, counting, drawing people by lot and the local page."""

from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "tracking_test.py"
spec = importlib.util.spec_from_file_location("tracking_test_script", SCRIPT)
tt = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = tt
spec.loader.exec_module(tt)
at = tt.at

H = tt.HIDDEN
LEFT, RIGHT = [0, 0, 10, 30], [50, 0, 60, 30]
IN_L, IN_R = [5, 10], [55, 10]


def test_follow_gives_the_track_under_each_click():
    ids, several = tt.follow([[IN_L, IN_L, H], [IN_R, IN_R, IN_R]],
                             [[("t1", LEFT), ("t2", RIGHT)], [("t2", RIGHT)], [("t1", LEFT), ("t2", RIGHT)]])
    assert ids == [["t1", None, H], ["t2", "t2", "t2"]]
    assert several == 0


def test_one_box_cannot_hold_two_followed_people():
    ids, _ = tt.follow([[[3, 10]], [[7, 10]]], [[("t1", LEFT)]])
    assert sorted(ids, key=str) == [["t1"], [None]] or sorted(ids, key=str) == [[None], ["t1"]]


def test_a_click_in_two_boxes_takes_the_nearest_and_is_counted():
    ids, several = tt.follow([[IN_L]], [[("wide", [0, 0, 40, 60]), ("own", LEFT)]])
    assert ids == [["own"]] and several == 1


def test_a_steady_person_is_fully_held():
    r = tt.tally([["a"] * 6])
    assert (r["checks"], r["on_their_main_track"], r["track_changes"], r["never_lost_or_changed"]) == (6, 6, 0, 1)


def test_a_change_and_a_gap_cost_checks():
    r = tt.tally([["a", "a", "a", None, "b", "b"]])
    assert (r["on_a_track"], r["on_their_main_track"], r["track_changes"], r["never_lost_or_changed"]) == (5, 3, 1, 0)


def test_swapped_people_are_not_both_held_by_either_track():
    r = tt.tally([["a", "a", "a", "a", "b", "b"], ["b", "b", "b", "b", "a", "a"]])
    assert (r["on_a_track"], r["on_their_main_track"], r["track_changes"]) == (12, 8, 2)
    assert r["tracks_holding_several_people"] == 2


def test_one_track_counts_for_one_person():
    # The track moves from one person to the other: it may only be the main track of one of them.
    r = tt.tally([["a", "a", "a", None], [None, None, None, "a"]])
    assert r["on_their_main_track"] == 3 and r["tracks_holding_several_people"] == 1


def test_hidden_moments_count_neither_way():
    r = tt.tally([["a", H, "a"], ["b", H, H]])
    assert (r["people"], r["seen_too_briefly"], r["checks"], r["never_lost_or_changed"]) == (1, 1, 2, 1)


def test_nobody_tracked_and_nobody_to_count():
    r = tt.tally([[None, None]])
    assert r["never_on_a_track"] == 1 and r["on_their_main_track"] == 0
    total = tt.add_up([tt.tally([])])
    assert total["identity_recall"] is None and total["never_lost_share"] is None


def test_add_up_pools_the_pieces():
    total = tt.add_up([tt.tally([["a"] * 6]), tt.tally([["a", "a", None, None, "b", "b"]])])
    assert total["people"] == 2 and total["identity_recall"] == round(8 / 12, 4) and total["never_lost_share"] == 0.5
    low, high = total["identity_recall_range_95"]
    assert low <= total["identity_recall"] <= high


def test_spread_out_picks_by_position_only():
    assert tt.spread_out(list("abcdefghi"), 3) == ["b", "e", "h"]
    assert tt.spread_out([1, 2], 3) == [1, 2]


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """A 20-second clip with a camera cut at 12 s, two frames of it marked, and one short of time at the end."""
    monkeypatch.setattr(at, "FRAMES_DIR", tmp_path / "frames")
    monkeypatch.setattr(at, "MARKS_DIR", tmp_path / "marks")
    clip = tmp_path / "clip.webm"
    w = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"VP80"), 10, (320, 180))
    rng = np.random.default_rng(1)
    one, two = np.full((180, 320, 3), (40, 140, 40), np.uint8), rng.integers(0, 255, (180, 320, 3), np.uint8)
    for i in range(200):
        im = (one if i < 120 else two).copy()
        cv2.rectangle(im, (20 + i, 60), (32 + i, 100), (255, 255, 255), -1)
        w.write(im)
    w.release()
    data = at.prepare(clip, "clip", 4)  # at 2.5, 7.5, 12.5 and 17.5 s
    for f in data["frames"]:
        f.update(status="done", people=[[25 + 10 * f["t"], 80], [200, 100], [250, 100]])
    at.save_marks("clip", data)
    return clip


def test_prepare_keeps_only_whole_shots_and_draws_the_same_people_each_time(ready):
    data = tt.prepare(ready, "clip", 3, 2, ["002.png"])
    assert data["app_cut_finder_disagreed"] == []
    assert [p["start_frame"] for p in data["pieces"]] == ["001.png", "003.png"]
    assert data["left_out"] == [{"file": "002.png", "why": "camera cut"}, {"file": "004.png", "why": "the clip ends first"}]
    assert all(len(p["people"]) == 2 for p in data["pieces"])
    assert all(q["status"] == "todo" and q["clicks"] == [] for p in data["pieces"] for q in p["people"])
    with pytest.raises(SystemExit, match="already prepared"):
        tt.prepare(ready, "clip", 3, 2)
    tt.follow_path("clip").unlink()
    assert tt.prepare(ready, "clip", 3, 2, ["002.png"]) == data


def test_the_apps_cut_finder_is_noted_but_never_chooses(ready):
    with pytest.raises(SystemExit, match="don't exist"):
        tt.prepare(ready, "clip", 3, 2, ["099.png"])
    data = tt.prepare(ready, "clip", 3, 2, ["001.png"])
    assert [p["start_frame"] for p in data["pieces"]] == ["002.png", "003.png"]
    assert data["app_cut_finder_disagreed"] == ["001.png", "002.png"]


def test_prepare_refuses_another_clip(ready, tmp_path):
    other = tmp_path / "other.webm"
    other.write_bytes(ready.read_bytes() + b"x")
    with pytest.raises(SystemExit, match="not the clip"):
        tt.prepare(other, "clip", 1, 2)


@pytest.mark.parametrize("body", [
    {"clicks": [[1, 1]], "status": "done"}, {"clicks": [[1, 1]] * 6, "status": "todo"}, {"clicks": [[999, 1]], "status": "todo"},
    {"clicks": ["seen"], "status": "todo"}, {"clicks": None, "status": "todo"}, {"clicks": [], "status": "maybe"},
])
def test_bad_clicks_are_refused(ready, body):
    data = tt.prepare(ready, "clip", 1, 2)
    with pytest.raises(ValueError):
        tt.apply_update(data["pieces"][0], 0, body)


def results(tracks):
    return {"analysis": dict.fromkeys(("model_name", "model_version", "detector_confidence", "tracker", "analysis_width", "sample_fps")),
            "tracks": tracks}


def test_score_waits_for_everyone_then_counts(ready):
    data = tt.prepare(ready, "clip", 1, 2)
    with pytest.raises(SystemExit, match="still to follow"):
        tt.score(["clip"])
    one, two = data["pieces"][0]["people"]
    one.update(start=[25, 80], status="done", clicks=[[25, 80]] * 4 + [H])
    two["status"] = "skipped"
    tt.save("clip", data)
    track = {"track_id": "t1", "observations": [{"timestamp_seconds": i / 5, "bbox_xyxy": [20, 60, 30, 100]} for i in range(11)]}
    out = tt.score(["clip"], run=lambda images, settings: results([track]))
    assert out["overall"]["checks"] == 5 and out["overall"]["on_their_main_track"] == 3
    assert out["clips"][0]["people_skipped"] == 1
    picture = tt.pictures("clip", data["pieces"][0])[3]
    cv2.imwrite(str(picture), np.zeros((180, 320, 3), np.uint8))
    with pytest.raises(SystemExit, match="not the ones that were marked"):
        tt.score(["clip"], run=lambda images, settings: results([track]))


def test_the_page_saves_clicks_and_never_offers_detections(ready):
    tt.prepare(ready, "clip", 1, 2)
    server = tt.make_server(["clip"], 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def ask(method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, headers or {})
        r = c.getresponse()
        return r.status, r.read()

    try:
        status, raw = ask("GET", "/api/marks")
        person = json.loads(raw)["people"][0]
        assert status == 200 and set(person) == {"start", "status", "clicks", "piece", "width", "height"}
        assert ask("GET", f"/frames/{person['piece']}/25.png")[0] == 200
        assert ask("GET", f"/frames/{person['piece']}/26.png")[0] == 404
        good = {"index": 1, "status": "done", "clicks": [[1, 2], H, [3, 4], [5, 6], [7, 8]]}
        assert ask("POST", "/api/frame", good)[0] == 403
        assert ask("POST", "/api/frame", {**good, "index": 9}, {"X-SportIQ-Marks": "1"})[0] == 400
        assert ask("POST", "/api/frame", good, {"X-SportIQ-Marks": "1"})[0] == 200
        assert tt.load("clip")["pieces"][0]["people"][1]["clicks"] == good["clicks"]
    finally:
        server.shutdown()
        server.server_close()
