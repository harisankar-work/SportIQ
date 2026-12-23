"""Tests for scripts/render_tracking_video.py: reading segments, matching colours, drawing only tracked people."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.storage.repository import Repository, new_id

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "render_tracking_video.py"
spec = importlib.util.spec_from_file_location("render_tracking_video_script", SCRIPT)
rv = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = rv
spec.loader.exec_module(rv)


def test_segments_are_read_or_refused():
    assert rv.parse_segment("an_x") == ("an_x", 0.0, float("inf"), None)
    assert rv.parse_segment("an_x:2-5.5:ff0000,#0000ff") == ("an_x", 2.0, 5.5, [(0, 0, 255), (255, 0, 0)])
    for bad in ("an_x:5-2", "an_x:5", "an_x:1-2:ff0000", "an_x:1-2:red,blue"):
        with pytest.raises(SystemExit):
            rv.parse_segment(bad)


def test_demo_colours_follow_the_measured_kits():
    red, yellow = (0, 0, 255), (0, 255, 255)
    assert rv.match_colours([red, yellow], {"team_a": "#802020", "team_b": "#d6ed3f"}) == [red, yellow]
    assert rv.match_colours([red, yellow], {"team_a": "#d6ed3f", "team_b": "#802020"}) == [yellow, red]
    assert rv.match_colours([red, yellow], {}) == [red, yellow]


class Frames(list):
    def write(self, img):
        self.append(img.copy())


@pytest.fixture
def repo_with_result(tmp_path):
    repo, vid = Repository(tmp_path), new_id("vid")
    out = cv2.VideoWriter(str(repo.video_path(vid, "webm")), cv2.VideoWriter_fourcc(*"VP80"), 25, (640, 360))
    for _ in range(25):
        out.write(np.zeros((360, 640, 3), np.uint8))
    out.release()
    repo.create_video(vid, "mine.webm", "webm", {})
    aid = repo.create_analysis(vid, {})["id"]
    obs = [{"timestamp_seconds": t, "bbox_xyxy": [100, 100, 140, 200], "pitch_xy_m": None} for t in (0.2, 0.4)]
    repo.save_results(aid, {
        "video_id": vid, "source": {"filename": "mine.webm", "width": 640, "height": 360, "fps": 25.0},
        "metrics": {"team_activity": {"cluster_colors_hex": None}},
        "shots": [{"shot_id": "shot_001", "start_seconds": 0.0, "end_seconds": 1.0}],
        "tracks": [{"track_id": "shot_001_track_01", "shot_id": "shot_001", "stable": True,
                    "team_cluster": "unresolved", "observations": obs}],
    })
    return repo, aid


def test_a_box_is_drawn_only_between_its_detections(repo_with_result):
    repo, aid = repo_with_result
    frames = Frames()
    assert rv.render_segment(repo, (aid, 0.0, 1.0, None), "Filmed by me", frames) == 25
    drawn = [bool(f[300:600, 290:430].max() > 100) for f in frames]
    assert drawn[7] and not any(drawn[:4]) and not any(drawn[12:])


def test_other_peoples_footage_needs_a_credit(repo_with_result):
    repo, aid = repo_with_result
    with pytest.raises(SystemExit, match="--credit"):
        rv.render_segment(repo, (aid, 0.0, 1.0, None), None, Frames())
    with pytest.raises(SystemExit, match="nafta_rakoczi"):
        rv.demo_segments(repo)
