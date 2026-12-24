import numpy as np
import pytest

import math
from pathlib import Path

import cv2

from app.config import DEFAULT_YOLOX_MODEL, load_settings
from app.pipeline.detection import (Detection, PitchBlobDetector, YoloxDetector, decode_yolox, footpoint_of,
                                    yolox_grids)
from app.pipeline.pitch_calibration import CalibrationError, calibrate, image_to_pitch
from app.pipeline.shot_detection import ShotConfig, ShotSegmenter
from app.pipeline.team_clustering import cluster_teams, cluster_teams_by_shot
from app.pipeline.tracking import ShotLocalTracker, TrackerConfig


def solid(bgr, h=90, w=160):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = bgr
    return img


GREEN, RED, WHITE = (50, 150, 50), (40, 40, 200), (250, 250, 250)


# ---------------- shot detection ----------------
def test_hard_cut_detected_and_shots_typed():
    seg = ShotSegmenter(sample_interval=0.2)
    cuts = []
    for i in range(30):
        t = i * 0.2
        frame = solid(GREEN) if t < 3 else solid(RED)
        if seg.update(t, frame) and i > 0:
            cuts.append(t)
    shots = seg.finalize(6.0)
    assert cuts == [pytest.approx(3.0)]
    assert [seg.classify(s)[0] for s in shots] == ["wide", "close_up_or_non_pitch"]


def test_min_shot_duration_debounce_suppresses_flash():
    seg = ShotSegmenter(ShotConfig(min_shot_seconds=1.0), sample_interval=0.2)
    starts = 0
    for i in range(30):
        t = i * 0.2
        # a single white flash frame right after a real cut at 2.0 s
        frame = solid(GREEN) if t < 2.0 else (solid(WHITE) if i == 11 else solid(RED))
        starts += seg.update(t, frame)
    shots = seg.finalize(6.0)
    assert starts == len(shots) == 2  # flash at 2.2 s did not create a micro-shot


# ---------------- detection ----------------
def test_footpoint_is_bottom_centre():
    assert footpoint_of((10, 20, 30, 80)) == (20, 80)
    assert Detection((0, 0, 4, 10), 0.9).area == 40


def test_pitch_blob_detector_finds_players_and_ignores_closeups():
    img = solid(GREEN, 360, 640)
    for x in (100, 300, 500):
        img[200:240, x:x + 14] = (40, 40, 200)
    dets = PitchBlobDetector().predict(img)
    assert len(dets) == 3
    assert all(0 <= d.confidence <= 1 for d in dets)
    assert PitchBlobDetector().predict(solid(RED, 360, 640)) == []


def test_yolox_grids_cover_every_output_row():
    grids, strides = yolox_grids(640, 640)
    assert grids.shape == (8400, 2) and strides.shape == (8400, 1)
    assert grids[0].tolist() == [0, 0] and strides[0, 0] == 8
    assert grids[80].tolist() == [0, 1]  # second row of the stride-8 grid
    assert grids[-1].tolist() == [19, 19] and strides[-1, 0] == 32
    assert yolox_grids(544, 960)[0].shape[0] == 68 * 120 + 34 * 60 + 17 * 30  # non-square input


def _yolox_row(raw, grids, strides, cx, cy, w, h, score, stride=8):
    """Write a raw YOLOX row that decodes to a person box centred at (cx, cy), w x h, in input pixels."""
    gx, gy = int(cx // stride), int(cy // stride)
    i = int(np.flatnonzero((strides[:, 0] == stride) & (grids[:, 0] == gx) & (grids[:, 1] == gy))[0])
    raw[i, :4] = (cx / stride - gx, cy / stride - gy, math.log(w / stride), math.log(h / stride))
    raw[i, 4], raw[i, 5] = 1.0, score  # objectness x person score = score
    return i


def test_decode_yolox_turns_raw_rows_into_person_boxes():
    grids, strides = yolox_grids(640, 640)
    raw = np.zeros((8400, 85), np.float32)
    _yolox_row(raw, grids, strides, 28.0, 20.0, 32.0, 64.0, 0.72)
    _yolox_row(raw, grids, strides, 400.0, 300.0, 64.0, 128.0, 0.6, stride=32)
    _yolox_row(raw, grids, strides, 200.0, 200.0, 20.0, 40.0, 0.05)  # below min_score
    boxes, scores = decode_yolox(raw, grids, strides, min_score=0.1)
    assert scores.tolist() == pytest.approx([0.72, 0.6])
    assert boxes[0].tolist() == pytest.approx([12, -12, 44, 52])
    assert boxes[1].tolist() == pytest.approx([368, 236, 432, 364])
    raw[:, 6] = 0.9  # another class scoring high does not count as a person
    assert decode_yolox(raw, grids, strides, class_index=0, min_score=0.1)[1].size == 2


class _FakeYoloxNet:
    """Stands in for cv2.dnn: returns rows placed in frame coordinates, mapped into the model input."""

    def __init__(self, people, band_top, scale):
        self.people, self.band_top, self.scale = people, band_top, scale
        self.input_shape = None

    def setInput(self, blob):
        self.input_shape = blob.shape

    def forward(self):
        _, _, H, W = self.input_shape
        grids, strides = yolox_grids(H, W)
        raw = np.zeros((grids.shape[0], 85), np.float32)
        for (x1, y1, x2, y2), score in self.people:
            cx, cy = (x1 + x2) / 2 * self.scale, ((y1 + y2) / 2 - self.band_top) * self.scale
            _yolox_row(raw, grids, strides, cx, cy, (x2 - x1) * self.scale, (y2 - y1) * self.scale, score)
        return raw[None]


def test_yolox_detector_keeps_people_on_the_pitch_and_maps_boxes_back():
    img = solid(GREEN, 360, 640)
    img[:120] = (128, 128, 128)  # stands above the pitch
    # The pitch starts at row 120, so the model sees rows from 120 - 0.1 * 360 = 84 down.
    net = _FakeYoloxNet([((300, 200, 316, 240), 0.81),  # a player on the pitch
                         ((500, 86, 512, 100), 0.81)],  # a spectator: feet in the stands
                        band_top=84, scale=0.75)
    det = YoloxDetector("stand-in.onnx", scale=0.75, net=net)
    dets = det.predict(img)
    assert net.input_shape == (1, 3, 224, 480)  # 276 x 640 band at 0.75, rounded up to multiples of 32
    assert len(dets) == 1
    assert dets[0].bbox_xyxy == pytest.approx((300, 200, 316, 240), abs=0.5)
    assert dets[0].confidence == pytest.approx(0.81)
    assert det.predict(solid(RED, 360, 640)) == []  # no pitch in view: no boxes


def test_detector_auto_falls_back_when_yolox_weights_are_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTIQ_YOLOX_MODEL_PATH", str(tmp_path / "missing.onnx"))
    monkeypatch.setenv("SPORTIQ_DETECTOR", "auto")
    s = load_settings()
    assert s.detector == "pitch_blob" and s.yolox_model_path is None and "not installed" in s.detector_fallback
    weights = tmp_path / "yolox.onnx"
    weights.write_bytes(b"stand-in")
    monkeypatch.setenv("SPORTIQ_YOLOX_MODEL_PATH", str(weights))
    s = load_settings()
    assert s.detector == "yolox" and s.yolox_model_path == str(weights) and s.detector_fallback is None
    monkeypatch.setenv("SPORTIQ_DETECTOR", "yolox")
    monkeypatch.setenv("SPORTIQ_YOLOX_MODEL_PATH", str(tmp_path / "missing.onnx"))
    with pytest.raises(ValueError, match="fetch_models"):
        load_settings()


_NAFTA = DEFAULT_YOLOX_MODEL.parents[1] / "demo_clips" / "nafta_rakoczi.webm"


@pytest.mark.skipif(not (DEFAULT_YOLOX_MODEL.is_file() and _NAFTA.is_file()),
                    reason="needs the YOLOX weights (scripts/fetch_models.py) and the demo clips (scripts/fetch_demo_clips.py)")
def test_yolox_finds_the_players_on_a_real_demo_frame():
    # Hand-checked frame (docs/EVALUATION.md): 3.8 s into the Nafta clip, about 21 people on the pitch.
    cap = cv2.VideoCapture(str(_NAFTA))
    cap.set(cv2.CAP_PROP_POS_MSEC, 3800)
    ok, frame = cap.read()
    cap.release()
    assert ok
    frame = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
    dets = [d for d in YoloxDetector(DEFAULT_YOLOX_MODEL).predict(frame) if d.confidence >= 0.35]
    assert 17 <= len(dets) <= 24
    assert all(d.bbox_xyxy[3] > 250 for d in dets)  # nobody in the stands or the trees


def test_trees_behind_the_pitch_are_not_players():
    # Pitch at the bottom, a band of darker "trees" above it, joined by grass so the broad green mask
    # treats them as one area. Gaps in the foliage (sky) used to come out as player-shaped blobs.
    img = solid(GREEN, 360, 640)
    img[0:140] = (25, 70, 30)  # foliage: same hue as the grass but much darker, as trees are
    for x in (60, 200, 340, 480):
        img[40:80, x:x + 14] = (235, 225, 210)  # sky showing through the trees
    for x in (150, 400):
        img[250:290, x:x + 14] = (200, 80, 40)  # two players on the pitch
    dets = PitchBlobDetector().predict(img)
    assert len(dets) == 2 and all(d.bbox_xyxy[1] >= 200 for d in dets)


def test_players_standing_in_a_worn_strip_are_split_out():
    # A thin strip of worn, dirt-coloured ground across the far side joins the players standing in it into
    # one blob far wider than a person; it used to be rejected whole, losing every far-side player.
    img = solid(GREEN, 360, 640)
    img[100:106, 20:620] = (70, 100, 130)  # worn run-off, thinner than a distant player is tall
    for x in (150, 300, 450):
        img[80:130, x:x + 14] = (200, 80, 40)  # three players standing in it
    dets = PitchBlobDetector().predict(img)
    assert len(dets) == 3
    assert sorted(round(d.bbox_xyxy[0]) for d in dets) == [150, 300, 450]


def test_a_lump_of_the_strip_itself_is_not_a_player():
    # A taller patch of the same worn ground is upright after the split, but it looks like the strip it
    # was joined to, so it is not reported.
    img = solid(GREEN, 360, 640)
    img[100:106, 20:620] = (70, 100, 130)
    img[90:130, 300:316] = (70, 100, 130)
    img[80:130, 450:464] = (200, 80, 40)  # one real player
    dets = PitchBlobDetector().predict(img)
    assert [round(d.bbox_xyxy[0]) for d in dets] == [450]


def test_a_box_far_taller_than_the_rest_of_the_frame_is_dropped():
    # Advertising boards or a goal frame inside the pitch outline can pass as one huge "player".
    def frame(n_players):
        img = solid(GREEN, 720, 1280)
        for k in range(n_players):
            img[400:440, 300 + 90 * k:314 + 90 * k] = (200, 80, 40)
        img[100:350, 40:110] = (40, 40, 200)  # 250 px tall, six times the players' 40 px
        return img
    tall = lambda dets: [d for d in dets if d.bbox_xyxy[3] - d.bbox_xyxy[1] > 200]
    dets = PitchBlobDetector().predict(frame(7))
    assert len(dets) == 7 and not tall(dets)
    # With too few boxes to judge what is typical, nothing is dropped.
    assert len(tall(PitchBlobDetector().predict(frame(3)))) == 1


def _hsv_image(rows):
    import cv2 as _cv2
    img = np.zeros((360, 640, 3), np.uint8)
    for (y1, y2, x1, x2), hsv in rows:
        img[y1:y2, x1:x2] = hsv
    return _cv2.cvtColor(img, _cv2.COLOR_HSV2BGR)


def test_a_fluorescent_yellow_shirt_is_not_grass():
    # A referee's yellow shirt sits inside the green hue range. Taken for grass, it cut the referee down to
    # black shorts, and the "shirt colour" then came from the shorts.
    img = _hsv_image([
        ((0, 360, 0, 640), (40, 125, 136)),    # pitch
        ((100, 130, 300, 316), (35, 170, 235)),  # yellow shirt: brighter and yellower than the grass
        ((130, 150, 300, 316), (0, 0, 20)),      # black shorts
    ])
    dets = PitchBlobDetector().predict(img)
    assert len(dets) == 1
    assert dets[0].bbox_xyxy[1] <= 101 and dets[0].bbox_xyxy[3] >= 149


def test_sunlit_half_of_a_shadowed_pitch_is_still_grass():
    # Sunlit grass is much brighter than the shadowed grass at the bottom of the frame, but not yellower.
    img = _hsv_image([
        ((0, 180, 0, 640), (40, 120, 210)),  # sunlit far half
        ((180, 360, 0, 640), (40, 130, 120)),  # shadowed near half
    ])
    img[100:140, 200:214] = (200, 80, 40)
    img[250:290, 400:414] = (40, 40, 200)
    dets = PitchBlobDetector().predict(img)
    assert sorted(round(d.bbox_xyxy[0]) for d in dets) == [200, 400]


def test_green_kit_is_not_mistaken_for_grass():
    # A dark green shirt on a lighter pitch: the shirt colour must come from the shirt itself.
    from app.pipeline.team_clustering import torso_feature
    import cv2 as _cv2
    img = solid(GREEN, 360, 640)
    kit = (20, 90, 25)  # dark green (BGR), inside the broad "grass" hue range
    img[200:260, 300:320] = kit
    feat = torso_feature(img, (300, 200, 320, 260))
    want = _cv2.cvtColor(np.uint8([[kit]]), _cv2.COLOR_BGR2LAB)[0, 0].astype(float)
    assert feat is not None and np.linalg.norm(feat - want) < 3


# ---------------- tracking ----------------
def test_single_moving_box_keeps_one_track():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(10):
        trk.update([Detection((100 + 4 * k, 100, 116 + 4 * k, 144), 0.9)], k * 0.2, k)
    tracks = trk.all_tracks()
    assert len(tracks) == 1 and len(tracks[0].observations) == 10
    assert tracks[0].track_id == "shot_001_track_01"


def test_tracker_resets_at_shot_boundary():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(3):
        trk.update([Detection((100, 100, 116, 144), 0.9)], k * 0.2, k)
    trk.reset("shot_002")  # camera cut: same pixel location must NOT continue the track
    for k in range(3, 6):
        trk.update([Detection((100, 100, 116, 144), 0.9)], k * 0.2, k)
    ids = sorted(t.track_id for t in trk.all_tracks())
    assert ids == ["shot_001_track_01", "shot_002_track_01"]


def test_low_confidence_detection_recovers_existing_track_but_never_starts_one():
    trk = ShotLocalTracker(TrackerConfig(high_threshold=0.6, low_threshold=0.3, new_track_threshold=0.6))
    trk.reset("shot_001")
    trk.update([Detection((100, 100, 116, 144), 0.9)], 0.0, 0)
    trk.update([Detection((102, 100, 118, 144), 0.4)], 0.2, 1)  # occluded: low score
    trk.update([Detection((400, 100, 416, 144), 0.4)], 0.4, 2)  # low score elsewhere: ignored
    tracks = trk.all_tracks()
    assert len(tracks) == 1 and len(tracks[0].observations) == 2


def _box(x, y=100, w=16, h=44):
    return (x, y, x + w, y + h)


def _walk_hide_return(cfg, return_x, hidden=6, compatible=None, shot_change=False):
    """A player walks right 5 px per frame, is hidden for `hidden` frames, then a detection appears at return_x."""
    trk = ShotLocalTracker(cfg)
    trk.reset("shot_001")
    for k in range(5):
        trk.update([Detection(_box(100 + 5 * k), 0.9)], k * 0.2, k)
    for k in range(5, 5 + hidden):
        trk.update([], k * 0.2, k)
    if shot_change:
        trk.reset("shot_002")
    for k in range(5 + hidden, 8 + hidden):
        trk.update([Detection(_box(return_x + 5 * (k - 5 - hidden)), 0.9)], k * 0.2, k, compatible=compatible)
    return trk


def test_lost_player_is_rejoined_where_they_should_be():
    # Hidden 1.2 s (a 1.4 s gap): longer than the lost-track buffer, so plain ByteTrack would start a second track.
    trk = _walk_hide_return(TrackerConfig(), return_x=155)
    tracks = trk.all_tracks()
    assert len(tracks) == 1 and tracks[0].rejoins == 1 and len(tracks[0].observations) == 8
    assert trk.rejoin_count == 1
    plain = _walk_hide_return(TrackerConfig(rejoin_enabled=False), return_x=155).all_tracks()
    assert len(plain) == 2


def test_rejoin_refuses_far_late_vetoed_or_other_shot():
    assert len(_walk_hide_return(TrackerConfig(), return_x=400).all_tracks()) == 2  # too far away
    assert len(_walk_hide_return(TrackerConfig(), return_x=155, hidden=10).all_tracks()) == 2  # gap over 1.6 s
    assert len(_walk_hide_return(TrackerConfig(), return_x=155, compatible=lambda t, d: False).all_tracks()) == 2  # kit differs
    ids = sorted(t.track_id for t in _walk_hide_return(TrackerConfig(), return_x=155, shot_change=True).all_tracks())
    assert ids == ["shot_001_track_01", "shot_002_track_01"]  # never across a camera cut


def test_rejoin_refuses_a_very_different_box_size():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(4):
        trk.update([Detection(_box(100), 0.9)], k * 0.2, k)
    for k in range(4, 11):
        trk.update([], k * 0.2, k)
    trk.update([Detection(_box(100, y=60, w=32, h=88), 0.9)], 11 * 0.2, 11)  # twice as tall: someone nearer the camera
    assert len(trk.all_tracks()) == 2


def _slide(dx, dy=0.0):
    return np.array([[1, 0, dx], [0, 1, dy]], float)


def _whip_pan(told):
    """Two players 60 px apart stand still; then the camera pans so each lands where the other just was, and beyond."""
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    x = 600.0
    for k in range(8):
        pan = -60.0 if k >= 4 else 0.0
        x += pan
        trk.update([Detection(_box(x), 0.9), Detection(_box(x + 60), 0.9)], k * 0.2, k, camera=_slide(pan) if told else None)
    return trk


def test_players_keep_their_tracks_through_a_fast_pan():
    tracks = _whip_pan(told=True).all_tracks()
    assert len(tracks) == 2 and all(len(t.observations) == 8 for t in tracks)
    first = [o.bbox_xyxy[0] for o in tracks[0].observations]
    assert first == [600, 600, 600, 600, 540, 480, 420, 360]  # the same player all along, not the one beside them
    unaware = _whip_pan(told=False).all_tracks()  # what the camera did to the tracks before
    assert [o.bbox_xyxy[0] for o in unaware[0].observations] != first


def test_player_running_along_with_the_camera_keeps_their_track():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(6):  # the pan starts at once and the player stays in the middle of the picture
        trk.update([Detection(_box(600), 0.9)], k * 0.2, k, camera=_slide(-90) if k >= 2 else _slide(0))
    assert len(trk.all_tracks()) == 1 and len(trk.all_tracks()[0].observations) == 6 and trk.rejoin_count == 0


def test_lost_player_is_rejoined_after_the_camera_moved():
    def run(camera):
        trk = ShotLocalTracker(TrackerConfig())
        trk.reset("shot_001")
        for k in range(5):
            trk.update([Detection(_box(400), 0.9)], k * 0.2, k)
        for k in range(5, 11):  # hidden while the camera pans 40 px a picture
            trk.update([], k * 0.2, k, camera=camera)
        trk.update([Detection(_box(400 - 6 * 40), 0.9)], 11 * 0.2, 11)
        return trk
    assert len(run(_slide(-40)).all_tracks()) == 1
    assert len(run(None).all_tracks()) == 2


def test_camera_zoom_scales_what_the_tracker_expects():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(3):
        trk.update([Detection(_box(200), 0.9)], k * 0.2, k)
    trk.active[0].predict()
    trk.active[0].move_with_camera(np.array([[1.2, 0, 0], [0, 1.2, 0]]))
    assert np.allclose(trk.active[0].predicted_box, [v * 1.2 for v in _box(200)], atol=1.0)
    assert trk.active[0].last_motion() == (0.0, 0.0)


def test_two_hidden_players_each_get_their_own_track_back():
    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(4):
        trk.update([Detection(_box(100), 0.9), Detection(_box(220), 0.9)], k * 0.2, k)
    for k in range(4, 11):
        trk.update([], k * 0.2, k)
    trk.update([Detection(_box(214), 0.9), Detection(_box(108), 0.9)], 11 * 0.2, 11)
    tracks = sorted(trk.all_tracks(), key=lambda t: t.local_id)
    assert len(tracks) == 2
    assert tracks[0].observations[-1].bbox_xyxy[0] == 108 and tracks[1].observations[-1].bbox_xyxy[0] == 214


def test_peak_visible_counts_tracks_in_one_frame():
    from app.pipeline.metrics import peak_visible

    trk = ShotLocalTracker(TrackerConfig())
    trk.reset("shot_001")
    for k in range(4):
        trk.update([Detection(_box(100 + 100 * i), 0.9) for i in range(3 if k < 2 else 2)], k * 0.2, k)
    trk.reset("shot_002")
    for k in range(4, 7):
        trk.update([Detection(_box(100 + 100 * i), 0.9) for i in range(5)], k * 0.2, k)
    p = peak_visible(trk.all_tracks())
    assert p["value"] == 5 and p["shot_id"] == "shot_002" and p["at_seconds"] == 0.8
    assert p["by_shot"] == {"shot_001": 3, "shot_002": 5}
    assert peak_visible([])["value"] is None


# ---------------- team clustering ----------------
def _feats(centre, n_tracks, rng, noise=3.0):
    return {f"t{centre[0]}_{i}": [np.array(centre, np.float32) + rng.normal(0, noise, 3) for _ in range(4)] for i in range(n_tracks)}


def test_team_clustering_resolves_clear_kits():
    rng = np.random.default_rng(0)
    feats = {**_feats((60, 180, 160), 5, rng), **_feats((140, 120, 80), 5, rng)}
    r = cluster_teams(feats)
    assert r.status == "resolved"
    labels = {tid: lab for tid, (lab, _) in r.assignments.items()}
    a = {labels[t] for t in feats if t.startswith("t60")}
    b = {labels[t] for t in feats if t.startswith("t140")}
    assert len(a) == 1 and len(b) == 1 and a != b


def test_crowded_kit_group_needs_more_than_a_team_for_a_sustained_time():
    from app.pipeline.team_clustering import crowded_kit_groups
    times = [i / 5 for i in range(10)]
    assign = {f"c{i}": ("team_a", 0.9) for i in range(12)} | {f"p{i}": ("team_b", 0.9) for i in range(11)}
    assign |= {f"u{i}": ("unresolved", 0.0) for i in range(20)}
    appear = {f"c{i}": ("s1", times) for i in range(12)}                  # 12 at once for 2 s
    appear |= {f"p{i}": ("s1", times) for i in range(11)}                 # a full team: 11 is allowed
    appear |= {f"u{i}": ("s1", times) for i in range(20)}                 # unresolved tracks never count
    crowded = crowded_kit_groups(assign, appear, min_frames=5)
    assert crowded == {("s1", "team_a"): {"frames_over_limit": 10, "max_on_screen": 12}}
    # The same 12 people for only 4 sampled frames (a double box, a passing opponent) are not a crowd.
    short = {f"c{i}": ("s2", times[:4]) for i in range(12)}
    assert crowded_kit_groups(assign, short, min_frames=5) == {}


def test_crowded_shot_is_set_aside_and_the_kits_are_grouped_again():
    # A pre-match ceremony: 20 people in light grey jackets on screen at once, close in colour to the white
    # kit. Grouped with the match, they join the white group. Set aside, they stay unresolved and the two
    # kits are learnt from the match shot alone.
    from types import SimpleNamespace
    from app.pipeline.runner import _group_kits
    rng = np.random.default_rng(11)
    times = [i / 5 for i in range(10)]
    def track(tid, shot, centre):
        obs = [SimpleNamespace(timestamp_seconds=t) for t in times]
        return SimpleNamespace(track_id=tid, shot_id=shot, observations=obs), \
            [np.array(centre, np.float32) + rng.normal(0, 2.0, 3) for _ in range(4)]
    made = [track(f"w{i}", "play", (235, 128, 128)) for i in range(8)]
    made += [track(f"y{i}", "play", (220, 110, 200)) for i in range(8)]
    made += [track(f"g{i}", "ceremony", (200, 128, 126)) for i in range(20)]
    tracks = [t for t, _ in made]
    feats = {t.track_id: f for t, f in made}
    mixed = cluster_teams(feats)
    assert mixed.status == "resolved" and mixed.assignments["g0"][0] == mixed.assignments["w0"][0]
    team = _group_kits(tracks, feats, {"play": "good", "ceremony": "good"}, sample_fps=5.0)
    assert team.status == "resolved"
    groups = {tid: lab for tid, (lab, _) in team.assignments.items()}
    assert all(groups[f"g{i}"] == "unresolved" for i in range(20))
    assert len({groups[f"w{i}"] for i in range(8)}) == 1 and len({groups[f"y{i}"] for i in range(8)}) == 1
    assert groups["w0"] != groups["y0"] and "unresolved" not in (groups["w0"], groups["y0"])
    assert team.crowded_shots == {"ceremony": {"max_on_screen": 20, "frames_over_limit": 10, "tracks_set_aside": 20}}
    # Without a crowd nothing is set aside.
    plain = _group_kits(tracks[:16], feats, {"play": "good"}, sample_fps=5.0)
    assert plain.crowded_shots == {} and plain.status == "resolved"
    # When the crowded shot is all there is, the reason names the crowd and not the shirt colours.
    crowd = tracks[16:] + [SimpleNamespace(track_id=t.track_id, shot_id="ceremony", observations=t.observations) for t in tracks[8:16]]
    alone = _group_kits(crowd, feats, {"ceremony": "good"}, sample_fps=5.0)
    assert alone.crowded_shots and alone.status == "insufficient_data" and "more people on screen at once" in alone.reason


def test_team_with_a_goalkeeper_in_a_third_colour_is_not_a_crowd():
    # Match play: 11 maroon players, 11 yellow players and two keepers in light blue whose colour is nearer to
    # maroon. The maroon group reaches 13 on screen, but leaving out the third colour brings it back to a team.
    # Shirts vary from player to player, roughly as on the World Cup clip (light, stripes, skin).
    from types import SimpleNamespace
    from app.pipeline.runner import _group_kits
    rng = np.random.default_rng(3)
    times = [i / 5 for i in range(10)]
    def track(tid, centre, varies=(3, 1, 2)):
        obs = [SimpleNamespace(timestamp_seconds=t) for t in times]
        shirt = np.array(centre, np.float32) + rng.normal(0, 1, 3) * varies
        return SimpleNamespace(track_id=tid, shot_id="play", observations=obs), \
            [shirt + rng.normal(0, 2.0, 3) for _ in range(4)]
    made = [track(f"m{i}", (155, 121, 168), (7, 5, 4)) for i in range(11)] + [track(f"y{i}", (230, 101, 206)) for i in range(11)]
    made += [track(f"k{i}", (185, 102, 150)) for i in range(2)]
    tracks = [t for t, _ in made]
    feats = {t.track_id: f for t, f in made}
    two = cluster_teams(feats)
    assert two.status == "resolved" and two.assignments["k0"][0] == two.assignments["m0"][0]  # the false crowd
    team = _group_kits(tracks, feats, {"play": "good"}, sample_fps=5.0)
    groups = {tid: lab for tid, (lab, _) in team.assignments.items()}
    assert team.status == "resolved" and team.crowded_shots == {} and team.third_colour["segments"] == 2
    assert groups["k0"] == groups["k1"] == "unresolved"
    assert {groups[f"m{i}"] for i in range(11)} == {"team_a"} and {groups[f"y{i}"] for i in range(11)} == {"team_b"}
    # A crowd that really wears the kit's colour is still a crowd: the second look does not clear it.
    more = [track(f"x{i}", (155, 121, 168), (7, 5, 4)) for i in range(4)]
    crowd = _group_kits(tracks + [t for t, _ in more], feats | {t.track_id: f for t, f in more}, {"play": "good"}, 5.0)
    assert crowd.status != "resolved" and set(crowd.crowded_shots) == {"play"}
    # Without a crowd the second look never runs, even with a third colour there.
    calm = _group_kits([t for t in tracks if t.track_id not in ("m0", "m1")], feats, {"play": "good"}, sample_fps=5.0)
    assert calm.status == "resolved" and calm.third_colour == {}


def test_officials_counted_with_a_kit_are_not_a_crowd():
    # Amendment 28: ten maroon players, the referee and two assistants in black. Mixed with grass, black is nearest
    # to maroon, so that group reaches 13 on screen. Their own shirts (shirt_core) are clearly not maroon.
    from types import SimpleNamespace
    from app.pipeline.runner import _group_kits
    rng = np.random.default_rng(5)
    made = {}
    def add(tid, centre, shirt):
        obs = [SimpleNamespace(timestamp_seconds=i / 5) for i in range(10)]
        made[tid] = (SimpleNamespace(track_id=tid, shot_id="play", observations=obs),
                     [np.array(centre, np.float32) + rng.normal(0, 2, 3) for _ in range(4)],
                     [np.array(shirt, np.float32) + rng.normal(0, 2, 3) for _ in range(4)])
    for i in range(10):
        add(f"m{i}", (155, 121, 168), (120, 138, 164))
        add(f"y{i}", (230, 101, 206), (232, 104, 210))
    for i in range(3):
        add(f"ref{i}", (140, 115, 160), (66, 106, 157))
    tracks, feats, shirts = [m[0] for m in made.values()], {k: m[1] for k, m in made.items()}, {k: m[2] for k, m in made.items()}
    without = _group_kits(tracks, feats, {"play": "good"}, 5.0)
    assert without.status != "resolved" and set(without.crowded_shots) == {"play"}
    team = _group_kits(tracks, feats, {"play": "good"}, 5.0, None, shirts)
    groups = {tid: lab for tid, (lab, _) in team.assignments.items()}
    assert team.status == "resolved" and team.crowded_shots == {} and team.odd_shirts == {"team_a": 3}
    assert {groups[f"ref{i}"] for i in range(3)} == {"unresolved"}
    assert {groups[f"m{i}"] for i in range(10)} == {"team_a"} and {groups[f"y{i}"] for i in range(10)} == {"team_b"}
    # Fourteen people who all wear the kit are still a crowd.
    for i in range(4):
        add(f"x{i}", (155, 121, 168), (120, 138, 164))
    crowd = _group_kits([m[0] for m in made.values()], {k: m[1] for k, m in made.items()}, {"play": "good"}, 5.0, None,
                        {k: m[2] for k, m in made.items()})
    assert crowd.status != "resolved" and set(crowd.crowded_shots) == {"play"}


def test_a_ceremony_that_blurs_the_kits_is_set_aside():
    # Amendment 28: volunteers in grey and staff in dark suits keep the whole clip from
    # grouping. On its own their shot is a crowd, and without it the kits are clear.
    from types import SimpleNamespace
    from app.pipeline.runner import _cluster_kits, _group_kits
    rng = np.random.default_rng(11)
    def track(tid, shot, centre, spread=1.5, at=0.0):
        obs = [SimpleNamespace(timestamp_seconds=at + i / 5) for i in range(10)]
        base = np.array(centre, np.float32) + rng.normal(0, spread, 3)
        return SimpleNamespace(track_id=tid, shot_id=shot, observations=obs), [base + rng.normal(0, 1, 3) for _ in range(4)]
    play = [track(f"w{i}", "play", (205, 122, 140), at=20) for i in range(8)] + [track(f"o{i}", "play", (170, 135, 170), at=20) for i in range(8)]
    ceremony = [track(f"c{i}", "ceremony", (150, 128, 130) if i < 18 else (90, 128, 130)) for i in range(26)]
    tracks, feats = [t for t, _ in play + ceremony], {t.track_id: f for t, f in play + ceremony}
    quality = {"play": "good", "ceremony": "good"}
    assert _cluster_kits(tracks, feats).status == "unresolved"
    team = _group_kits(tracks, feats, quality, 5.0)
    groups = {tid: lab for tid, (lab, _) in team.assignments.items()}
    assert team.status == "resolved" and set(team.crowded_shots) == {"ceremony"}
    assert {groups[f"c{i}"] for i in range(26)} == {"unresolved"}
    assert len({groups[f"w{i}"] for i in range(8)}) == len({groups[f"o{i}"] for i in range(8)}) == 1
    assert groups["w0"] != groups["o0"] and "unresolved" not in {groups["w0"], groups["o0"]}
    # Both shots are crowds, so nothing is left to group: the first answer stands, with its own reason.
    more = [track(f"x{i}", "play", (205, 122, 140), at=20) for i in range(5)]
    tracks, feats = tracks + [t for t, _ in more], feats | {t.track_id: f for t, f in more}
    first, both = _cluster_kits(tracks, feats), _group_kits(tracks, feats, quality, 5.0)
    assert both.status == first.status == "unresolved" and both.reason == first.reason and both.crowded_shots == {}


def _grouped(kit, colours):
    """A resolved grouping that put every given shirt colour in ``kit``, with its shirts and time on screen."""
    from app.pipeline.team_clustering import TeamResult
    shirts = {tid: [np.array(lab, np.float32)] * 4 for tid, lab in colours.items()}
    return TeamResult("resolved", "", {tid: (kit, 0.8) for tid in colours}), shirts


def test_official_in_black_is_left_out_of_a_maroon_kit():
    # shirt_core colours as on the World Cup clip (8-bit Lab): maroon players and the referee in black.
    from app.pipeline.team_clustering import set_aside_odd_shirts
    players = {f"m{i}": (105 + 12 * (i % 5), 128 + 4 * (i % 5), 160 + 3 * (i % 4)) for i in range(11)}
    team, shirts = _grouped("team_a", players | {"ref": (66, 106, 157)})
    set_aside_odd_shirts(team, shirts, {t: 40.0 for t in shirts})
    assert team.assignments["ref"][0] == "unresolved" and team.odd_shirts == {"team_a": 1}
    assert all(team.assignments[t][0] == "team_a" for t in players)


def test_odd_shirts_leave_a_varied_kit_and_unresolved_groups_alone():
    from app.pipeline.team_clustering import set_aside_odd_shirts
    # Half the team in shade: too many to be officials, so nobody is taken out.
    sun_and_shade = {f"p{i}": (230, 128, 128) if i < 6 else (120, 128, 128) for i in range(11)}
    team, shirts = _grouped("team_b", sun_and_shade)
    set_aside_odd_shirts(team, shirts, {t: 40.0 for t in shirts})
    assert team.odd_shirts == {} and all(g == "team_b" for g, _ in team.assignments.values())
    # Too few segments to say what the kit looks like.
    team, shirts = _grouped("team_a", {"a": (200, 128, 128), "b": (200, 128, 128), "c": (60, 128, 128)})
    set_aside_odd_shirts(team, shirts, {})
    assert team.odd_shirts == {} and team.assignments["c"][0] == "team_a"
    team.status = "unresolved"
    set_aside_odd_shirts(team, shirts, {})
    assert team.odd_shirts == {}


def test_shirt_core_sees_through_grass_mixed_into_a_small_shirt():
    # A black and a maroon shirt, small and blurred into the grass: the torso median drifts to green, the core does not.
    from app.pipeline.team_clustering import LAB_WEIGHTS, shirt_core
    def seen(bgr):
        img = np.full((120, 120, 3), (40, 150, 60), np.uint8)
        cv2.rectangle(img, (54, 44), (64, 76), bgr, -1)
        return shirt_core(cv2.GaussianBlur(img, (9, 9), 0), (52, 40, 66, 80))
    black, maroon = seen((25, 25, 25)), seen((40, 30, 130))
    assert np.linalg.norm((black - maroon) * LAB_WEIGHTS) > 30
    assert shirt_core(np.full((60, 60, 3), 128, np.uint8), (20, 10, 34, 50)) is None  # no grass to compare with


def _kits_with_officials():
    # White and yellow kits (colours measured on the Real Madrid-Juventus clip) and a varied group of officials
    # and staff between them that blurs both kits: two groups are not clearly separable.
    rng = np.random.default_rng(0)
    def group(centre, n, prefix, noise):
        return {f"{prefix}{i}": [np.array(centre, np.float32) + rng.normal(0, noise, 3) for _ in range(4)] for i in range(n)}
    return {**group((204, 127, 132), 12, "w", 14), **group((191, 125, 185), 12, "y", 14), **group((104, 140, 148), 12, "o", 16)}


def test_third_shirt_colour_seen_less_is_set_aside():
    feats = _kits_with_officials()
    assert cluster_teams(feats, allow_third_colour=False).status == "unresolved"
    presence = {k: 40.0 if k[0] in "wy" else 18.0 for k in feats}   # officials on screen less than half as much
    r = cluster_teams(feats, presence=presence)
    assert r.status == "resolved" and r.third_colour["segments"] == 12 and r.third_colour["presence_vs_kits"] < 0.6
    groups = {tid: lab for tid, (lab, _) in r.assignments.items()}
    assert all(groups[f"o{i}"] == "unresolved" for i in range(12))
    assert len({groups[f"w{i}"] for i in range(12)}) == 1 and len({groups[f"y{i}"] for i in range(12)}) == 1
    assert groups["w0"] != groups["y0"]
    assert "third shirt colour" in r.reason


def test_third_shirt_colour_seen_as_often_as_a_kit_still_abstains():
    # If the third colour is on screen as much as a kit, there is no telling which group is not a team.
    feats = _kits_with_officials()
    r = cluster_teams(feats, presence={k: 40.0 for k in feats})
    assert r.status == "unresolved" and r.third_colour == {}
    # Per-shot grouping never sets a third colour aside.
    from app.pipeline.team_clustering import cluster_teams_by_shot
    assert cluster_teams_by_shot({"s1": feats}).status == "unresolved"


def test_team_clustering_abstains_when_kits_overlap():
    rng = np.random.default_rng(1)
    feats = {**_feats((100, 130, 130), 5, rng, 6), **_feats((104, 132, 128), 5, rng, 6)}
    r = cluster_teams(feats)
    assert r.status == "unresolved"
    assert all(lab == "unresolved" for lab, _ in r.assignments.values())


def test_team_clustering_insufficient_data_returns_unknown():
    rng = np.random.default_rng(2)
    r = cluster_teams(_feats((60, 180, 160), 2, rng))
    assert r.status == "insufficient_data"


def test_outlier_kit_is_left_unresolved():
    rng = np.random.default_rng(3)
    feats = {**_feats((60, 180, 160), 5, rng), **_feats((140, 120, 80), 5, rng), "referee": [np.array([250, 128, 250], np.float32)] * 4}
    r = cluster_teams(feats)
    assert r.status == "resolved"
    assert r.assignments["referee"][0] == "unresolved"


def test_track_that_swapped_to_a_referee_is_left_unresolved():
    # The tracker swapped from a player to the referee: the median colour still looks like the team, but
    # three of seven frames show a colour from neither kit. One odd frame alone does not unresolve a track.
    rng = np.random.default_rng(4)
    team, ref = np.array([60, 180, 160], np.float32), np.array([250, 108, 250], np.float32)
    feats = {**_feats((60, 180, 160), 5, rng), **_feats((140, 120, 80), 5, rng),
             "swapped": [team] * 4 + [ref] * 3, "one_odd_frame": [team] * 6 + [ref]}
    r = cluster_teams(feats)
    assert r.status == "resolved"
    assert r.assignments["swapped"][0] == "unresolved"
    assert r.assignments["one_odd_frame"][0] == r.assignments["t60_0"][0]



def test_shirt_colour_samples_cover_the_whole_track():
    # On the World Cup clip a track began in a box shared with an opposing player; sampling only its
    # first seconds gave it the wrong kit although it showed its own player alone for 13 more seconds.
    from app.pipeline.runner import MAX_COLOUR_SAMPLES, sample_colour_now
    samples, stride = [], 2
    for n in range(1, 101):
        due, stride = sample_colour_now(n, samples, stride)
        if due:
            samples.append(n)
    assert len(samples) <= MAX_COLOUR_SAMPLES
    assert min(samples) == 1 and max(samples) >= 85
    gaps = np.diff(samples)
    assert gaps.max() == gaps.min()  # evenly spaced



# ---------------- kit changes within a track ----------------
KIT_A, KIT_B = np.array([60, 180, 160], np.float32), np.array([140, 120, 80], np.float32)
KITS = np.stack([KIT_A, KIT_B])


def _shirts(*runs, seed=5):
    rng = np.random.default_rng(seed)
    return np.stack([kit + rng.normal(0, 3, 3) for kit, n in runs for _ in range(n)]).astype(np.float32)


def test_kit_change_is_found_where_the_track_swaps_players():
    from app.pipeline.kit_changes import find_kit_changes
    assert find_kit_changes(_shirts((KIT_A, 10), (KIT_B, 10)), KITS, 5) == [10]
    assert find_kit_changes(_shirts((KIT_A, 20)), KITS, 5) == []
    # Two swaps are both found.
    assert find_kit_changes(_shirts((KIT_A, 8), (KIT_B, 8), (KIT_A, 8)), KITS, 5) == [8, 16]


def test_brief_or_unclear_colour_changes_do_not_cut_a_track():
    from app.pipeline.kit_changes import find_kit_changes
    # Three frames of the other kit (an overlap while players cross) are shorter than a piece.
    assert find_kit_changes(_shirts((KIT_A, 10), (KIT_B, 3), (KIT_A, 10)), KITS, 5) == []
    # A second half that flickers between both kits (a box holding two players) is not a clear change.
    flicker = [(KIT_A, 10)] + [(KIT_B, 1), (KIT_A, 1)] * 5
    assert find_kit_changes(_shirts(*flicker), KITS, 5) == []


def test_split_track_keeps_the_id_for_the_first_piece_and_suffixes_the_rest():
    from app.pipeline.tracking import Observation, Track, split_track
    obs = [Observation(i * 0.2, (0, 0, 10, 30), 0.9, i) for i in range(12)]
    t = Track(4, "shot_002", None, observations=obs, rejoins=2, rejoined_at=[3, 9])
    a, b, c = split_track(t, [5, 8])
    assert [p.track_id for p in (a, b, c)] == ["shot_002_track_04", "shot_002_track_04b", "shot_002_track_04c"]
    assert [len(p.observations) for p in (a, b, c)] == [5, 3, 4]
    assert (a.split_from, b.split_from, c.split_from) == (None, "shot_002_track_04", "shot_002_track_04")
    assert [p.rejoins for p in (a, b, c)] == [1, 0, 1] and c.rejoined_at == [1]
    assert split_track(t, []) == [t]


def test_tracks_are_split_and_their_samples_follow_the_pieces():
    from app.pipeline.kit_changes import split_samples, split_tracks_at_kit_changes
    from app.pipeline.tracking import Observation, Track
    def track(local_id, n):
        return Track(local_id, "shot_001", None, observations=[Observation(i * 0.2, (0, 0, 10, 30), 0.9, i) for i in range(n)])
    swapped, steady, skipped = track(1, 20), track(2, 20), track(3, 20)
    shirts = _shirts((KIT_A, 10), (KIT_B, 10))
    colours = {t.track_id: [(i, c) for i, c in enumerate(shirts)] for t in (swapped, skipped)}
    colours[steady.track_id] = [(i, c) for i, c in enumerate(_shirts((KIT_A, 20)))]
    colours[swapped.track_id][2] = (2, None)  # frames without a usable torso colour are skipped
    out, splits = split_tracks_at_kit_changes([swapped, steady, skipped], colours, KITS, 5,
                                              eligible=lambda t: t is not skipped)
    assert [t.track_id for t in out] == ["shot_001_track_01", "shot_001_track_01b", "shot_001_track_02", "shot_001_track_03"]
    assert splits == {"shot_001_track_01": ([10], ["shot_001_track_01", "shot_001_track_01b"])}
    first, second = split_samples([(1, "r1"), (12, "r2"), (15, "r3")], [10])
    assert first == [(1, "r1")] and second == [(2, "r2"), (5, "r3")]


# ---------------- pitch calibration ----------------
PITCH = np.array([[0, 0], [105, 0], [105, 68], [0, 68], [52.5, 34]], float)


def _project(H, pts):
    p = np.c_[pts, np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:]


def test_homography_maps_points_within_tolerance():
    H_true = np.array([[8.0, 2.0, 100.0], [0.5, 6.0, 80.0], [0.0005, 0.002, 1.0]])
    img = _project(H_true, PITCH)
    c = calibrate(img[:4], PITCH[:4], holdout_image_points=img[4:], holdout_pitch_points=PITCH[4:])
    assert c.status == "calibrated"
    assert c.reprojection_error_m < 0.01 and c.holdout_error_m < 0.05
    assert np.allclose(image_to_pitch(c.homography, img), PITCH, atol=0.05)


def test_degenerate_points_rejected():
    with pytest.raises(CalibrationError):
        calibrate([[0, 0], [1, 1], [2, 2], [3, 3]], PITCH[:4])  # collinear
    with pytest.raises(CalibrationError):
        calibrate([[0, 0], [1, 0], [1, 1]], PITCH[:3])  # too few


def test_unstable_calibration_rejected_by_holdout_error():
    H_true = np.array([[8.0, 2.0, 100.0], [0.5, 6.0, 80.0], [0.0005, 0.002, 1.0]])
    img = _project(H_true, PITCH)
    bad_holdout = img[4:] + 60  # e.g. user mis-clicked the centre spot
    c = calibrate(img[:4], PITCH[:4], holdout_image_points=bad_holdout, holdout_pitch_points=PITCH[4:])
    assert c.status == "rejected"


# ---------------- per-shot team clustering (fallback) ----------------
WHITE_KIT, YELLOW_KIT = (235, 128, 128), (175, 140, 195)
GREY_BIB, BLACK_COAT = (150, 128, 128), (45, 128, 128)


def _shot_feats(prefix, centre, n, rng, noise=3.0):
    return {f"{prefix}_{i}": [np.array(centre, np.float32) + rng.normal(0, noise, 3) for _ in range(4)] for i in range(n)}


def test_per_shot_grouping_aligns_matching_shots_and_rejects_unrelated_kits():
    rng = np.random.default_rng(11)
    shots = {
        "shot_kickoff": {**_shot_feats("k_white", WHITE_KIT, 5, rng), **_shot_feats("k_yellow", YELLOW_KIT, 5, rng)},
        "shot_press": {**_shot_feats("p_white", WHITE_KIT, 4, rng), **_shot_feats("p_yellow", YELLOW_KIT, 4, rng)},
        "shot_ceremony": {**_shot_feats("c_grey", GREY_BIB, 6, rng), **_shot_feats("c_black", BLACK_COAT, 6, rng)},
    }
    r = cluster_teams_by_shot(shots)
    assert r.status == "resolved" and r.method == "per_shot"
    lab = {tid: a for tid, (a, _) in r.assignments.items()}
    whites = {lab[t] for t in lab if "white" in t}
    yellows = {lab[t] for t in lab if "yellow" in t}
    assert len(whites) == 1 and len(yellows) == 1 and whites != yellows and "unresolved" not in whites | yellows
    # Ceremony staff are cleanly two colours, but not the match kits: never a "team".
    assert all(lab[t] == "unresolved" for t in lab if t.startswith("c_"))
    assert r.shots["shot_ceremony"]["status"] == "not_aligned"
    assert {r.shots["shot_kickoff"]["status"], r.shots["shot_press"]["status"]} == {"reference", "aligned"}


def test_per_shot_grouping_abstains_when_two_shots_disagree_with_no_tiebreaker():
    # Real-footage case: one ceremony shot and one kick-off shot, nothing else. The ceremony pair is
    # more clearly separated, but nothing says which pair is the match kits, so neither is used.
    rng = np.random.default_rng(14)
    shots = {
        "shot_ceremony": {**_shot_feats("c_grey", GREY_BIB, 6, rng), **_shot_feats("c_black", BLACK_COAT, 6, rng)},
        "shot_kickoff": {**_shot_feats("k_white", WHITE_KIT, 5, rng), **_shot_feats("k_yellow", YELLOW_KIT, 5, rng)},
    }
    r = cluster_teams_by_shot(shots)
    assert r.status == "unresolved" and r.method == "per_shot"
    assert all(a == "unresolved" for a, _ in r.assignments.values())
    assert {v["status"] for v in r.shots.values()} == {"conflicting"}
    assert "different kit pairs" in r.reason


def test_per_shot_grouping_resolves_one_clear_shot_or_agreeing_shots():
    rng = np.random.default_rng(15)
    one = {"shot_kickoff": {**_shot_feats("k_white", WHITE_KIT, 5, rng), **_shot_feats("k_yellow", YELLOW_KIT, 5, rng)}}
    assert cluster_teams_by_shot(one).status == "resolved"
    two = {**one, "shot_press": {**_shot_feats("p_white", WHITE_KIT, 4, rng), **_shot_feats("p_yellow", YELLOW_KIT, 4, rng)}}
    r = cluster_teams_by_shot(two)
    assert r.status == "resolved" and {v["status"] for v in r.shots.values()} == {"reference", "aligned"}


def test_per_shot_grouping_abstains_when_no_shot_separates():
    rng = np.random.default_rng(12)
    shots = {"s1": {**_shot_feats("a", (100, 130, 130), 5, rng, 6), **_shot_feats("b", (104, 132, 128), 5, rng, 6)}}
    r = cluster_teams_by_shot(shots)
    assert r.status == "unresolved" and all(a == "unresolved" for a, _ in r.assignments.values())


def test_per_shot_pair_needs_most_of_the_footage_to_agree():
    # Real-footage case (Real Madrid-Juventus replays): a sideline shot of staff in white and a few dark coats
    # separates on its own, while the long match shot does not. Nothing else confirms that pair, so it never
    # becomes the teams' kits.
    rng = np.random.default_rng(16)
    bench = {**_shot_feats("b_white", WHITE_KIT, 7, rng), **_shot_feats("b_coat", BLACK_COAT, 3, rng)}
    play = {**_shot_feats("p_a", (100, 130, 130), 10, rng, 6), **_shot_feats("p_b", (104, 132, 128), 10, rng, 6)}
    r = cluster_teams_by_shot({"shot_bench": bench, "shot_play": play})
    assert r.status == "unresolved" and r.method == "per_shot"
    assert all(a == "unresolved" for a, _ in r.assignments.values())
    assert r.shots["shot_bench"]["status"] == "unconfirmed" and r.shots["shot_play"]["status"] == "unresolved"
    assert "hold only 33%" in r.reason
    # Time on screen counts, not segments: a match shot of fewer but longer segments still outweighs the bench.
    short_play = {k: v for k, v in play.items() if k.split("_")[-1] in {"0", "1", "2", "3"}}
    shots = {"shot_bench": bench, "shot_play": short_play}
    assert cluster_teams_by_shot(shots).status == "resolved"  # 10 of 18 segments
    presence = {**{t: 1.0 for t in bench}, **{t: 5.0 for t in short_play}}
    r = cluster_teams_by_shot(shots, presence=presence)
    assert r.status == "unresolved" and "hold only 20%" in r.reason


def test_picked_kits_keep_the_users_labels_and_leave_officials_unresolved():
    from app.pipeline.team_clustering import assign_to_kits
    rng = np.random.default_rng(21)
    feats = {**_shot_feats("white", WHITE_KIT, 6, rng), **_shot_feats("yellow", YELLOW_KIT, 6, rng),
             **_shot_feats("ref", BLACK_COAT, 2, rng)}
    picks = {"team_a": [np.array(WHITE_KIT, np.float32) + 2], "team_b": [np.array(YELLOW_KIT, np.float32) - 2]}
    r = assign_to_kits(feats, picks)
    assert r.status == "resolved" and r.method == "user_kits"
    lab = {tid: a for tid, (a, _) in r.assignments.items()}
    # White was picked as kit A, although automatic grouping names the darker kit A.
    assert {lab[t] for t in lab if t.startswith("white")} == {"team_a"}
    assert {lab[t] for t in lab if t.startswith("yellow")} == {"team_b"}
    assert {lab[t] for t in lab if t.startswith("ref")} == {"unresolved"}  # far from both picked kits
    assert "1 for kit A, 1 for kit B" in r.reason
    assert cluster_teams(feats).assignments["white_0"][0] == "team_b"


def test_a_pick_is_measured_over_its_segment_not_one_bad_frame():
    from types import SimpleNamespace
    from app.pipeline.team_clustering import picked_kit_samples
    def track(tid, x, times):
        return SimpleNamespace(track_id=tid, observations=[
            SimpleNamespace(timestamp_seconds=t, bbox_xyxy=(x, 10, x + 20, 60)) for t in times])
    white, yellow, dark = (np.array(c, np.float32) for c in (WHITE_KIT, YELLOW_KIT, BLACK_COAT))
    times = [0.0, 0.2, 0.4, 0.6, 0.8]
    tracks = [track("w", 100, times), track("y", 200, times), track("short", 300, times[:2])]
    # Someone in dark clothes crosses in front of the white player on the picked frame (t = 0.4).
    colours = {"w": [(i, dark if i == 2 else white) for i in range(5)], "y": [(i, yellow) for i in range(5)],
               "short": [(0, yellow), (1, None)]}
    def pick(kit, t, x, colour):
        return {"kit": kit, "t": t, "bbox": [x + 1, 11, x + 21, 61], "colour": colour}
    out = picked_kit_samples([pick("team_a", 0.4, 100, dark), pick("team_b", 0.4, 200, yellow)], tracks, colours)
    assert np.allclose(out["team_a"], [white]) and np.allclose(out["team_b"], [yellow])
    # No segment under the box, or too few clear crops in it: the picked frame's own colour, if there is one.
    out = picked_kit_samples([pick("team_a", 0.4, 500, white), pick("team_b", 0.2, 300, yellow),
                              pick("team_b", 0.4, 500, None)], tracks, colours)
    assert np.allclose(out["team_a"], [white]) and np.allclose(out["team_b"], [yellow])


def test_picked_kits_abstain_when_unmeasured_or_too_alike():
    from app.pipeline.team_clustering import assign_to_kits
    rng = np.random.default_rng(22)
    feats = {**_shot_feats("white", WHITE_KIT, 6, rng), **_shot_feats("yellow", YELLOW_KIT, 6, rng)}
    r = assign_to_kits(feats, {"team_a": [np.array(WHITE_KIT, np.float32)], "team_b": []})
    assert r.status == "unresolved" and "kit B could not be measured" in r.reason
    assert all(a == "unresolved" for a, _ in r.assignments.values())
    near_white = np.array(WHITE_KIT, np.float32) - np.array([10, 2, 2], np.float32)
    r = assign_to_kits(feats, {"team_a": [np.array(WHITE_KIT, np.float32)], "team_b": [near_white]})
    assert r.status == "unresolved" and "too close in colour" in r.reason


def test_crowded_shot_is_set_aside_with_picked_kits_too():
    from types import SimpleNamespace
    from app.pipeline.runner import _group_kits
    rng = np.random.default_rng(23)
    times = [i / 5 for i in range(10)]
    def track(tid, shot, centre):
        obs = [SimpleNamespace(timestamp_seconds=t) for t in times]
        return SimpleNamespace(track_id=tid, shot_id=shot, observations=obs), \
            [np.array(centre, np.float32) + rng.normal(0, 2.0, 3) for _ in range(4)]
    made = [track(f"w{i}", "play", (235, 128, 128)) for i in range(8)]
    made += [track(f"y{i}", "play", (220, 110, 200)) for i in range(8)]
    made += [track(f"g{i}", "ceremony", (230, 128, 127)) for i in range(20)]  # jackets close to the white kit
    tracks, feats = [t for t, _ in made], {t.track_id: f for t, f in made}
    picks = {"team_a": [np.array((235, 128, 128), np.float32)], "team_b": [np.array((220, 110, 200), np.float32)]}
    team = _group_kits(tracks, feats, {"play": "good", "ceremony": "good"}, 5.0, kit_samples=picks)
    groups = {tid: lab for tid, (lab, _) in team.assignments.items()}
    assert team.status == "resolved" and team.method == "user_kits"
    assert set(team.crowded_shots) == {"ceremony"} and all(groups[f"g{i}"] == "unresolved" for i in range(20))
    assert {groups[f"w{i}"] for i in range(8)} == {"team_a"} and {groups[f"y{i}"] for i in range(8)} == {"team_b"}


def test_runner_weighs_per_shot_footage_by_time_on_screen(monkeypatch):
    from types import SimpleNamespace
    import app.pipeline.runner as R
    from app.pipeline.team_clustering import TeamResult
    seen = {}
    monkeypatch.setattr(R, "cluster_teams", lambda feats, **kw: TeamResult("unresolved", "", {}))
    def by_shot(features_by_shot, **kw):
        seen.update(kw)
        return TeamResult("unresolved", "", {}, method="per_shot")
    monkeypatch.setattr(R, "cluster_teams_by_shot", by_shot)
    R._cluster_kits([SimpleNamespace(track_id="t1", shot_id="s1", observations=[0, 1, 2])], {"t1": []})
    assert seen["presence"] == {"t1": 3.0}


def test_global_grouping_still_used_when_it_resolves():
    rng = np.random.default_rng(13)
    r = cluster_teams({**_shot_feats("w", WHITE_KIT, 5, rng), **_shot_feats("y", YELLOW_KIT, 5, rng)})
    assert r.status == "resolved" and r.method == "global"


def test_broadcast_kit_legend_only_when_kits_resolved():
    from app.pipeline.broadcast import BroadcastRenderer, team_palette

    def renderer(status):
        results = {"tracks": [], "shots": [], "metrics": {"team_activity": {"status": status}}}
        return BroadcastRenderer(results, team_palette(None), (640, 360), (1280, 720), {})

    assert renderer("resolved").kits_resolved
    assert not renderer("unresolved").kits_resolved and not renderer("disabled").kits_resolved
