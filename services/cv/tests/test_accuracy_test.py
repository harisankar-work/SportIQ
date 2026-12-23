"""Tests for scripts/accuracy_test.py: matching, rates, frame picking and the local marking page."""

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

from app.pipeline.detection import Detection

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "accuracy_test.py"
spec = importlib.util.spec_from_file_location("accuracy_test_script", SCRIPT)
at = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = at
spec.loader.exec_module(at)

A, B, C = [0, 0, 10, 30], [50, 0, 60, 30], [100, 0, 110, 30]
IN_A, IN_B = [5, 10], [55, 10]


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(at, "FRAMES_DIR", tmp_path / "frames")
    monkeypatch.setattr(at, "MARKS_DIR", tmp_path / "marks")
    clip = tmp_path / "clip.webm"
    w = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"VP80"), 10, (320, 180))
    for i in range(100):
        w.write(np.full((180, 320, 3), (40, 100 + i, 40), np.uint8))
    w.release()
    return clip


def test_one_box_per_person_and_one_person_per_box():
    assert at.match_frame([IN_A], [], [A, [1, 0, 11, 30]])[0].count("right") == 1
    verdicts, found = at.match_frame([[3, 10], [7, 10]], [], [A])
    assert verdicts == ["right"] and len(found) == 1


def test_a_click_outside_the_box_is_not_found():
    assert at.match_frame([[5, 31]], [], [A]) == (["wrong"], set())
    assert at.match_frame([], [], [A]) == (["wrong"], set())
    assert at.match_frame([IN_A], [], []) == ([], set())


def test_a_wide_box_does_not_take_the_person_another_box_needs():
    # The wide box holds both people and the narrow one only the first: both people are found.
    assert at.match_frame([IN_A, IN_B], [], [[0, 0, 60, 30], A]) == (["right", "right"], {0, 1})


def test_boxes_in_unsure_areas_count_neither_way():
    assert at.match_frame([IN_A], [[45, 0, 65, 40]], [A, B, C])[0] == ["right", "ignored", "wrong"]


def test_summary_counts():
    s = at.summarise([{"people": [IN_A, IN_B, [200, 50]], "unsure": [[95, 0, 120, 40]],
                       "boxes": [A, C, [300, 0, 310, 30]]}])
    assert (s["people_marked"], s["found"], s["missed"], s["wrong_boxes"], s["boxes_in_unsure_areas"]) == (3, 1, 2, 1, 1)
    assert (s["precision"], s["recall"], s["f1"]) == (0.5, 0.3333, 0.4)
    assert s["boxes_holding_several_people"] == 0
    assert at.summarise([{"people": [IN_A, IN_B], "unsure": [], "boxes": [[0, 0, 60, 30]]}])["boxes_holding_several_people"] == 1


def test_nothing_to_divide_by_is_null_not_zero():
    assert at.rates(0, 0, 0) == {"precision": None, "recall": None, "f1": None}
    s = at.summarise([{"people": [], "unsure": [], "boxes": []}])
    assert s["precision"] is None and s["recall"] is None


def test_spread_is_repeatable_and_holds_the_estimate():
    counts = np.array([[9, 1, 1], [5, 5, 5], [8, 2, 2], [7, 0, 3]])
    r = at.spread(counts)
    assert r == at.spread(counts)
    assert r["recall"][0] < 29 / 40 < r["recall"][1]


def test_frames_are_evenly_spaced_and_never_overwritten(dirs):
    data = at.prepare(dirs, "clip", 5)
    assert [f["t"] for f in data["frames"]] == pytest.approx([1, 3, 5, 7, 9], abs=0.05)
    assert all(f["status"] == "todo" for f in data["frames"])
    with pytest.raises(SystemExit, match="already prepared"):
        at.prepare(dirs, "clip", 5)
    part = at.prepare(dirs, "part", 2, 4.0, 8.0)
    assert [f["t"] for f in part["frames"]] == [5.0, 7.0]
    # The clip gets one grey level brighter each frame: the picture really is from that moment.
    shade = cv2.imread(str(at.FRAMES_DIR / "part" / "001.png"))[..., 1].mean()
    assert shade == pytest.approx(150, abs=6)
    with pytest.raises(SystemExit, match="must come before"):
        at.prepare(dirs, "empty", 2, 8.0, 4.0)
    with pytest.raises(SystemExit, match="lower-case"):
        at.prepare(dirs, "../x", 5)


@pytest.mark.parametrize("body", [
    {"index": 9, "status": "done", "people": [], "unsure": []},
    {"index": 0, "status": "yes", "people": [], "unsure": []},
    {"index": 0, "status": "done", "people": [[1, 2, 3]], "unsure": []},
    {"index": 0, "status": "done", "people": [[1, 999]], "unsure": []},
    {"index": 0, "status": "done", "people": [[1, float("nan")]], "unsure": []},
    {"index": 0, "status": "done", "people": [], "unsure": [[5, 5, 5, 50]]},
    {"index": 0, "status": "done", "people": "x", "unsure": []},
])
def test_bad_updates_change_nothing(dirs, body):
    data = at.prepare(dirs, "clip", 2)
    with pytest.raises(ValueError):
        at.apply_update(data, body)
    assert data == at.load_marks("clip")


class FakeDetector:
    name, version = "fake", "1"

    def predict(self, image):
        return [Detection((10, 10, 30, 60), 0.9), Detection((200, 10, 220, 60), 0.8)]


def test_no_numbers_until_every_frame_is_marked(dirs):
    data = at.prepare(dirs, "clip", 2)
    at.apply_update(data, {"index": 0, "status": "done", "people": [[20, 25]], "unsure": []})
    at.save_marks("clip", data)
    with pytest.raises(SystemExit, match="1 of 2 frames still to mark"):
        at.score(["clip"], FakeDetector())
    at.apply_update(data, {"index": 1, "status": "skipped", "people": [], "unsure": []})
    at.save_marks("clip", data)
    r = at.score(["clip"], FakeDetector())
    assert (r["overall"]["precision"], r["overall"]["recall"]) == (0.5, 1.0)
    assert r["clips"][0]["frames_skipped"] == 1
    assert (at.FRAMES_DIR / "clip" / "review" / "001.png").is_file()
    cv2.imwrite(str(at.FRAMES_DIR / "clip" / "001.png"), np.zeros((180, 320, 3), np.uint8))
    with pytest.raises(SystemExit, match="not the frame that was marked"):
        at.score(["clip"], FakeDetector())


def test_marking_page_saves_and_refuses_other_sites(dirs):
    at.prepare(dirs, "clip", 2)
    at.prepare(dirs, "second", 2)
    server = at.make_server(["clip", "second"], 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(method, path, body, headers)
        r = c.getresponse()
        return r.status, r.read()

    try:
        assert ask("GET", "/")[0] == 200
        assert ask("GET", "/frames/clip/001.png")[1][:4] == b"\x89PNG"
        assert ask("GET", "/frames/clip/../../marks/clip.marks.json")[0] == 404
        assert ask("GET", "/api/marks", Host="evil.example")[0] == 403
        good = json.dumps({"index": 0, "status": "done", "people": [[10, 20]], "unsure": [[1, 1, 20, 40]]})
        assert ask("POST", "/api/frame", good)[0] == 403  # no custom header
        assert ask("POST", "/api/frame", "[]", **{"X-SportIQ-Marks": "1"})[0] == 400
        assert at.load_marks("clip")["frames"][0]["status"] == "todo"
        assert ask("POST", "/api/frame", good, **{"X-SportIQ-Marks": "1"})[0] == 200
        assert at.load_marks("clip")["frames"][0]["people"] == [[10, 20]]
        # The page numbers frames across clips: its fourth is the second clip's second.
        assert [f["file"] for f in json.loads(ask("GET", "/api/marks")[1])["frames"]] == [
            "clip/001.png", "clip/002.png", "second/001.png", "second/002.png"]
        fourth = json.dumps({"index": 3, "status": "skipped", "people": [], "unsure": []})
        assert ask("POST", "/api/frame", fourth, **{"X-SportIQ-Marks": "1"})[0] == 200
        assert [f["status"] for f in at.load_marks("second")["frames"]] == ["todo", "skipped"]
        assert [f["status"] for f in at.load_marks("clip")["frames"]] == ["done", "todo"]
        beyond = json.dumps({"index": 4, "status": "done", "people": [], "unsure": []})
        assert ask("POST", "/api/frame", beyond, **{"X-SportIQ-Marks": "1"})[0] == 400
    finally:
        server.shutdown()
        server.server_close()
