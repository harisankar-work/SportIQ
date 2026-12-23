"""Integration tests: upload -> job -> worker -> results, plus cancel/delete/retry."""

import urllib.request
from dataclasses import replace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.worker import process_one


@pytest.fixture
def client(tmp_path):
    settings = replace(load_settings(), data_dir=tmp_path, embedded_worker=False)
    app = create_app(settings)
    with TestClient(app) as c:
        c.repo = app.state.repo
        c.settings = settings
        yield c


def upload(client, path, confirm=True):
    with open(path, "rb") as fh:
        return client.post(
            "/api/v1/videos",
            files={"file": ("match clip.webm", fh, "video/webm")},
            data={"confirm_rights": "true" if confirm else "false"},
        )


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["opencv_version"]


def test_youtube_resolve_never_downloads(client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("YouTube resolve attempted a network fetch")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    r = client.post("/api/v1/youtube/resolve", json={"url": "https://youtu.be/dQw4w9WgXcQ?t=30"}).json()
    assert r["valid"] and r["analysis_mode"] == "preview_only"
    assert r["embed_url"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=30"
    assert "authorised" in r["message"]
    bad = client.post("/api/v1/youtube/resolve", json={"url": "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ"}).json()
    assert bad["valid"] is False
    # Nothing was written to disk for the YouTube link.
    assert not any(client.repo.videos_dir.iterdir())


def test_upload_requires_rights_confirmation(client, short_clip):
    assert upload(client, short_clip, confirm=False).status_code == 400


def test_upload_rejects_non_video(client, tmp_path):
    p = tmp_path / "evil.mp4"
    p.write_bytes(b"#!/bin/sh\nrm -rf /\n" * 20)
    r = upload(client, p)
    assert r.status_code == 415
    assert not any(client.repo.videos_dir.iterdir())


def test_upload_enforces_size_limit(client, short_clip):
    client.app.state.settings = replace(client.settings, max_upload_mb=1)
    assert upload(client, short_clip).status_code == 413
    assert not any(client.repo.videos_dir.iterdir())


def test_full_analysis_flow_and_delete(client, short_clip):
    r = upload(client, short_clip)
    assert r.status_code == 201, r.text
    v = r.json()
    assert "/" not in v["video_id"] and "\\" not in v["video_id"]
    assert v["metadata"]["width"] == 1280

    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"], "config": {"sample_fps": 5}}).json()
    assert a["status"] == "queued"
    st = client.get(f"/api/v1/analyses/{a['analysis_id']}").json()
    assert st["status"] == "queued" and st["progress_percent"] is None
    assert client.get(f"/api/v1/analyses/{a['analysis_id']}/results").status_code == 409

    assert process_one(client.repo, client.app.state.settings)  # the worker, run synchronously
    st = client.get(f"/api/v1/analyses/{a['analysis_id']}").json()
    assert st["status"] in {"completed", "completed_with_limitations"}, st

    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    assert res["schema_version"] == "1.0"
    assert len(res["shots"]) == 1 and res["shots"][0]["shot_type"] == "wide"
    assert res["metrics"]["tracked_appearances"]["value"] > 0
    assert res["metrics"]["possession_percentage"]["value"] is None
    assert res["metrics"]["top_speed_kmh"]["value"] is None
    assert any("shot-local" in lim or "local to camera shots" in lim for lim in res["limitations"])
    small = min(res["source"]["width"], res["source"]["height"]) < 720
    assert any("too small to find" in lim for lim in res["limitations"]) == small
    # Wide shot only: players are far too small for shirt numbers, so nothing may be guessed.
    jn = res["metrics"]["jersey_numbers"]
    assert jn["value"] is None and jn["status"] == "too_small"
    for t in res["tracks"]:
        assert t["jersey_number"]["value"] is None
        assert t["track_id"].startswith(t["shot_id"] + "_track_")
        for o in t["observations"]:
            x1, y1, x2, y2 = o["bbox_xyxy"]
            assert o["footpoint_image_xy"] == [pytest.approx((x1 + x2) / 2, abs=0.2), pytest.approx(y2, abs=0.2)]
            assert o["pitch_xy_m"] is None  # no calibration supplied

    for url in [res["artifacts"]["annotated_preview_url"], res["artifacts"]["observations_csv_url"],
                res["artifacts"]["heatmap_urls"][0]["url"], res["shots"][0]["thumbnail"]]:
        assert client.get(url).status_code == 200, url

    # Path traversal through the artifact endpoint is refused.
    assert client.get(f"/api/v1/artifacts/{a['analysis_id']}/..%2F..%2Fsportiq.db").status_code == 404

    # Delete removes original, derived files and results.
    assert client.delete(f"/api/v1/videos/{v['video_id']}").status_code == 200
    assert not (client.repo.videos_dir / v["video_id"]).exists()
    assert not (client.repo.analyses_dir / a["analysis_id"]).exists()
    assert client.get(f"/api/v1/analyses/{a['analysis_id']}").status_code == 404


def test_picked_kits_set_the_kit_groups(client, short_clip):
    """Amendment 14: players picked on analysed frames set the two kits; the server measures their colour."""
    vid = upload(client, short_clip).json()["video_id"]
    base = {"sample_fps": 5, "enable_broadcast_render": False, "enable_jersey_numbers": False}
    first = client.post("/api/v1/analyses", json={"video_id": vid, "config": base}).json()["analysis_id"]
    process_one(client.repo, client.app.state.settings)
    auto = client.get(f"/api/v1/analyses/{first}/results").json()
    assert auto["metrics"]["team_activity"]["status"] == "resolved"
    assert auto["metrics"]["team_activity"]["user_kits"] is None
    by_kit = {}
    for t in auto["tracks"]:
        if t["stable"] and t["team_cluster"] in ("team_a", "team_b"):
            by_kit.setdefault(t["team_cluster"], t)
    # Pick a player of each kit, with the labels swapped: kit A is the kit automatic grouping called B.
    picks = [{"t": by_kit[auto_kit]["observations"][2]["timestamp_seconds"],
              "bbox_xyxy": by_kit[auto_kit]["observations"][2]["bbox_xyxy"], "kit": picked}
             for auto_kit, picked in (("team_b", "team_a"), ("team_a", "team_b"))]
    second = client.post("/api/v1/analyses", json={"video_id": vid, "config": {**base, "kit_picks": picks}}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{second['analysis_id']}/results").json()
    team = res["metrics"]["team_activity"]
    assert team["status"] == "resolved" and team["method"] == "user_kits"
    assert team["user_kits"] == {"team_a": {"picked": 1, "measured": 1}, "team_b": {"picked": 1, "measured": 1}}
    assert any("picked by the user" in lim for lim in res["limitations"])
    before = {t["track_id"]: t["team_cluster"] for t in auto["tracks"] if t["stable"]}
    after = {t["track_id"]: t["team_cluster"] for t in res["tracks"] if t["stable"]}
    swap = {"team_a": "team_b", "team_b": "team_a"}
    both = [tid for tid in before if tid in after and before[tid] in swap and after[tid] in swap]
    assert len(both) >= 6 and all(after[tid] == swap[before[tid]] for tid in both)


def test_kit_picks_are_validated(client, short_clip):
    vid = upload(client, short_clip).json()["video_id"]
    pick = {"t": 1.0, "bbox_xyxy": [10, 10, 40, 90], "kit": "team_a"}
    for bad in ({**pick, "bbox_xyxy": [40, 10, 10, 90]}, {**pick, "bbox_xyxy": [-5, 10, 40, 90]},
                {**pick, "kit": "referee"}, {**pick, "bbox_xyxy": [10, 10, 40]}):
        r = client.post("/api/v1/analyses", json={"video_id": vid, "config": {"kit_picks": [bad]}})
        assert r.status_code == 422, bad
    too_many = client.post("/api/v1/analyses", json={"video_id": vid, "config": {"kit_picks": [pick] * 21}})
    assert too_many.status_code == 422
    assert client.post("/api/v1/analyses", json={"video_id": vid, "config": {"kit_picks": [pick]}}).status_code == 201


def test_delete_one_analysis_keeps_the_video(client, short_clip):
    v = upload(client, short_clip).json()
    first = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()["analysis_id"]
    # Still queued: refused, so a running job never loses its folder.
    assert client.delete(f"/api/v1/analyses/{first}").status_code == 409
    assert process_one(client.repo, client.app.state.settings)
    second = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()["analysis_id"]
    assert process_one(client.repo, client.app.state.settings)

    r = client.delete(f"/api/v1/analyses/{first}")
    assert r.status_code == 200 and r.json()["deleted"] is True
    assert client.get(f"/api/v1/analyses/{first}").status_code == 404
    assert not (client.repo.analyses_dir / first).exists()
    # The video and the other analysis are untouched.
    assert client.get(f"/api/v1/videos/{v['video_id']}").json()["original_available"] is True
    assert client.get(f"/api/v1/analyses/{second}/results").status_code == 200
    assert [a["analysis_id"] for a in client.get("/api/v1/analyses").json()["analyses"]] == [second]
    assert client.delete(f"/api/v1/analyses/{first}").status_code == 404
    assert client.delete("/api/v1/analyses/..%2Fsportiq").status_code == 404


def test_cancel_queued_and_retry(client, short_clip):
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()
    st = client.post(f"/api/v1/analyses/{a['analysis_id']}/cancel").json()
    assert st["status"] == "cancelled"
    assert process_one(client.repo, client.app.state.settings) is False  # nothing to run
    retry = client.post(f"/api/v1/analyses/{a['analysis_id']}/retry")
    assert retry.status_code == 201
    assert client.get(f"/api/v1/analyses/{retry.json()['analysis_id']}").json()["status"] == "queued"


def test_progress_moves_forward_through_rendering(client, short_clip, monkeypatch):
    v = upload(client, short_clip).json()
    client.post("/api/v1/analyses", json={"video_id": v["video_id"]})
    seen = []
    real = client.repo.update_progress
    monkeypatch.setattr(client.repo, "update_progress", lambda aid, stage, msg, pct=None: (seen.append((stage, pct)), real(aid, stage, msg, pct)))
    process_one(client.repo, client.app.state.settings)
    pcts = [p for _, p in seen]
    assert pcts == sorted(pcts) and pcts[-1] < 100
    rendering = [p for stage, p in seen if stage == "rendering"]
    assert len(rendering) >= 4 and rendering[-1] > 80


def test_cancel_during_processing_stops_safely(client, short_clip, monkeypatch):
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()
    import app.pipeline.runner as runner

    real = runner.sample_frames

    def cancelling(*args, **kw):
        for i, f in enumerate(real(*args, **kw)):
            if i == 3:
                client.post(f"/api/v1/analyses/{a['analysis_id']}/cancel")
            yield f

    monkeypatch.setattr(runner, "sample_frames", cancelling)
    process_one(client.repo, client.app.state.settings)
    assert client.get(f"/api/v1/analyses/{a['analysis_id']}").json()["status"] == "cancelled"


def test_worker_failure_is_visible(client, short_clip, monkeypatch):
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()
    import app.pipeline.runner as runner

    def broken(*a, **k):
        raise RuntimeError("detector crashed")

    monkeypatch.setattr(runner, "build_detector", broken)
    process_one(client.repo, client.app.state.settings)
    st = client.get(f"/api/v1/analyses/{a['analysis_id']}").json()
    assert st["status"] == "failed" and st["error"] == "RuntimeError" and "retry" in st["message"]


def test_rerun_gives_identical_metrics(client, short_clip):
    v = upload(client, short_clip).json()
    ids = [client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()["analysis_id"] for _ in range(2)]
    process_one(client.repo, client.app.state.settings)
    process_one(client.repo, client.app.state.settings)
    r1, r2 = (client.get(f"/api/v1/analyses/{i}/results").json() for i in ids)
    assert r1["metrics"]["tracked_appearances"] == r2["metrics"]["tracked_appearances"]
    assert r1["coverage"] == r2["coverage"]
    assert len(r1["tracks"]) == len(r2["tracks"])
    assert r1["metrics"]["jersey_numbers"] == r2["metrics"]["jersey_numbers"]


def test_jersey_numbers_can_be_switched_off(client, short_clip):
    v = upload(client, short_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"], "config": {"enable_jersey_numbers": False}}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    assert res["metrics"]["jersey_numbers"]["status"] == "disabled"
    assert res["analysis"]["jersey_number_reader"] is None
    assert all(t["jersey_number"]["status"] == "disabled" for t in res["tracks"])


def test_demo_clip_numbers_match_ground_truth(client, demo_clip):
    """Integration: every number the pipeline reports on the demo is a real shirt in that shot."""
    import json
    truth = json.loads(demo_clip.with_name(demo_clip.name.replace(".webm", ".groundtruth.json")).read_text())
    shirts = {(round(s["start"]), b["team"], b["number"]) for f in truth["frames"] for b in f["boxes"]
              for s in [truth["shots"][f["shot"] - 1]] if b["number"] is not None}
    v = upload(client, demo_clip).json()
    a = client.post("/api/v1/analyses", json={"video_id": v["video_id"]}).json()
    process_one(client.repo, client.app.state.settings)
    res = client.get(f"/api/v1/analyses/{a['analysis_id']}/results").json()
    shot_start = {s["shot_id"]: round(s["start_seconds"]) for s in res["shots"]}
    groups = res["metrics"]["jersey_numbers"]["value"]["groups"]
    assert len(groups) >= 8 and any(len(g["shot_ids"]) > 1 for g in groups)
    kit = {}
    for g in groups:
        for tid in g["track_ids"]:
            shot = tid.rsplit("_track_", 1)[0]
            matches = {team for (start, team, n) in shirts if start == shot_start[shot] and n == g["number"]}
            assert matches, f"#{g['number']} in {shot} is not a shirt in that shot"
            kit.setdefault(g["kit_group"], set()).update(matches)
    assert all(len(v) == 1 for v in kit.values())  # each kit group maps to one real team


def test_list_analyses_newest_first_with_paging(client, short_clip):
    vid = upload(client, short_clip).json()["video_id"]
    ids = [client.post("/api/v1/analyses", json={"video_id": vid, "config": {}}).json()["analysis_id"] for _ in range(3)]
    r = client.get("/api/v1/analyses").json()
    assert r["total"] == 3 and [a["analysis_id"] for a in r["analyses"]] == ids[::-1]
    first = r["analyses"][0]
    assert first["filename"] == "match clip.webm" and first["status"] == "queued"
    assert first["duration_seconds"] and first["duration_seconds"] > 0 and first["completed_at"] is None
    page = client.get("/api/v1/analyses?limit=2&offset=2").json()
    assert [a["analysis_id"] for a in page["analyses"]] == [ids[0]] and page["total"] == 3
    for bad in ("limit=0", "limit=101", "offset=-1"):
        assert client.get(f"/api/v1/analyses?{bad}").status_code == 400
    client.delete(f"/api/v1/videos/{vid}")
    assert client.get("/api/v1/analyses").json() == {"analyses": [], "total": 0, "limit": 20, "offset": 0}


@pytest.fixture
def three_shot_clip(short_clip, tmp_path):
    """Two stretches of the synthetic wide shot with a grey, non-pitch shot between them."""
    frames = []
    cap = cv2.VideoCapture(str(short_clip))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    grey = np.full_like(frames[0], 120)
    path = tmp_path / "three_shots.webm"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), 25, (1280, 720))
    for frame in [*frames[:60], *[grey] * 50, *frames[75:135]]:
        out.write(frame)
    out.release()
    return path


def test_shot_corrections_change_what_is_analysed(client, three_shot_clip):
    """Amendment 15: a shot the user leaves out contributes nothing, and their decisions are marked as theirs."""
    vid = upload(client, three_shot_clip).json()["video_id"]
    base = {"sample_fps": 5, "enable_broadcast_render": False, "enable_jersey_numbers": False}

    def run(config):
        a = client.post("/api/v1/analyses", json={"video_id": vid, "config": config}).json()["analysis_id"]
        assert process_one(client.repo, client.app.state.settings)
        return client.get(f"/api/v1/analyses/{a}/results").json()

    auto = run(base)
    first, grey, last = auto["shots"]
    assert [s["shot_type"] for s in auto["shots"]] == ["wide", "close_up_or_non_pitch", "wide"]
    assert all(s["user_correction"] is None for s in auto["shots"])
    assert first["stable_tracks"] > 0 and last["stable_tracks"] > 0
    assert not any("user corrected" in lim for lim in auto["limitations"])

    def span(s):
        return {"start_seconds": s["start_seconds"], "end_seconds": s["end_seconds"]}

    res = run({**base, "shot_corrections": [
        {**span(first), "use": False},
        {**span(grey), "shot_type": "medium_or_unknown"},
        {**span(last), "shot_type": "wide"},  # what SportIQ decided anyway: not a correction
        {"start_seconds": 900, "end_seconds": 910, "use": False},  # no such shot
    ]})
    a, b, c = res["shots"]
    assert a["quality"] == "unusable" and a["user_correction"] == {"shot_type": None, "use": False}
    assert a["automatic"] == {"shot_type": "wide", "quality": "good"}
    assert b["quality"] == "limited" and b["user_correction"] == {"shot_type": "medium_or_unknown", "use": None}
    assert b["automatic"] == {"shot_type": "close_up_or_non_pitch", "quality": "unusable"}
    assert c["quality"] == "good" and c["user_correction"] is None
    # Nothing of the left-out shot remains; the other wide shot is analysed exactly as before.
    assert a["stable_tracks"] == 0 and not any(t["shot_id"] == a["shot_id"] for t in res["tracks"])
    kept = [t["track_id"] for t in auto["tracks"] if t["shot_id"] == last["shot_id"]]
    assert [t["track_id"] for t in res["tracks"] if t["shot_id"] == c["shot_id"]] == kept
    assert res["metrics"]["peak_visible_tracks"]["shot_id"] == c["shot_id"]
    assert res["coverage"]["wide_shot_seconds"] == pytest.approx(c["duration_seconds"], abs=0.02)
    given = res["analysis"]["shot_corrections"]
    assert given["given"] == 4 and given["corrected_shots"] == [a["shot_id"], b["shot_id"]]
    assert [u["start_seconds"] for u in given["not_matched"]] == [900]
    assert any("user corrected 2 shot(s)" in lim and "left out" in lim for lim in res["limitations"])
    assert any("matched no shot" in lim for lim in res["limitations"])


def test_shot_corrections_are_validated(client, short_clip):
    vid = upload(client, short_clip).json()["video_id"]
    good = {"start_seconds": 0, "end_seconds": 6, "use": False}
    for bad in ({**good, "end_seconds": 0}, {**good, "start_seconds": 7}, {**good, "shot_type": "aerial"},
                {"start_seconds": 0, "end_seconds": 6}, {**good, "start_seconds": -1}):
        r = client.post("/api/v1/analyses", json={"video_id": vid, "config": {"shot_corrections": [bad]}})
        assert r.status_code == 422, bad
    too_many = client.post("/api/v1/analyses", json={"video_id": vid, "config": {"shot_corrections": [good] * 501}})
    assert too_many.status_code == 422
    assert client.post("/api/v1/analyses", json={"video_id": vid, "config": {"shot_corrections": [good]}}).status_code == 201
