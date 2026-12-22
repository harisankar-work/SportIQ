"""Retention clean-up: originals after N hours, finished results after N days."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.config import load_settings
from app.storage.repository import Repository, new_id
from app.worker import WorkerThread

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path)


def add_video(repo, created: datetime) -> str:
    vid = new_id("vid")
    repo.video_path(vid, "mp4").write_bytes(b"\x00\x00\x00\x18ftypisom")
    repo.create_video(vid, "clip.mp4", "mp4", {})
    with repo._conn() as c:
        c.execute("UPDATE videos SET created_at=? WHERE id=?", (iso(created), vid))
    return vid


def add_analysis(repo, vid: str, status: str, completed: datetime | None = None) -> str:
    aid = repo.create_analysis(vid, {})["id"]
    (repo.analysis_dir(aid) / "results.json").write_text("{}")
    with repo._conn() as c:
        c.execute("UPDATE analyses SET status=?, completed_at=? WHERE id=?", (status, iso(completed) if completed else None, aid))
    return aid


def test_old_original_deleted_recent_kept_record_and_results_survive(repo):
    old = add_video(repo, NOW - timedelta(hours=25))
    new = add_video(repo, NOW - timedelta(hours=2))
    aid = add_analysis(repo, old, "completed", NOW - timedelta(hours=20))
    counts = repo.purge_expired(24, 7, now=NOW)
    assert counts == {"originals_deleted": 1, "analyses_deleted": 0, "videos_deleted": 0}
    assert repo.stored_video_file(old) is None
    assert repo.get_video(old) is not None  # record kept: results still reference it
    assert repo.load_results(aid) == {}
    assert repo.stored_video_file(new) is not None


def test_original_kept_while_an_analysis_is_queued_or_running(repo):
    for status in ("queued", "processing"):
        vid = add_video(repo, NOW - timedelta(days=3))
        add_analysis(repo, vid, status)
        repo.purge_expired(24, 7, now=NOW)
        assert repo.stored_video_file(vid) is not None, status


def test_old_finished_analyses_deleted_with_artefacts(repo):
    vid = add_video(repo, NOW - timedelta(hours=1))
    old = {s: add_analysis(repo, vid, s, NOW - timedelta(days=8)) for s in ("completed", "completed_with_limitations", "failed", "cancelled")}
    recent = add_analysis(repo, vid, "completed", NOW - timedelta(days=6))
    counts = repo.purge_expired(24, 7, now=NOW)
    assert counts["analyses_deleted"] == 4
    for aid in old.values():
        assert repo.get_analysis(aid) is None
        assert not (repo.analyses_dir / aid).exists()
    assert repo.load_results(recent) == {}


def test_video_record_removed_once_nothing_references_it(repo):
    vid = add_video(repo, NOW - timedelta(days=10))
    add_analysis(repo, vid, "completed", NOW - timedelta(days=9))
    counts = repo.purge_expired(24, 7, now=NOW)
    assert counts == {"originals_deleted": 1, "analyses_deleted": 1, "videos_deleted": 1}
    assert repo.get_video(vid) is None
    assert not (repo.videos_dir / vid).exists()


def test_zero_disables_each_rule(repo):
    vid = add_video(repo, NOW - timedelta(days=30))
    aid = add_analysis(repo, vid, "completed", NOW - timedelta(days=30))
    assert repo.purge_expired(0, 0, now=NOW) == {"originals_deleted": 0, "analyses_deleted": 0, "videos_deleted": 0}
    assert repo.stored_video_file(vid) is not None and repo.get_analysis(aid) is not None


def test_nothing_expired_is_a_no_op(repo):
    vid = add_video(repo, NOW - timedelta(minutes=5))
    add_analysis(repo, vid, "completed", NOW - timedelta(minutes=1))
    assert repo.purge_expired(24, 7, now=NOW) == {"originals_deleted": 0, "analyses_deleted": 0, "videos_deleted": 0}


def test_worker_purges_at_start_then_on_interval(tmp_path, monkeypatch):
    settings = replace(load_settings(), data_dir=tmp_path, purge_interval_minutes=10)
    repo = Repository(tmp_path)
    calls = []
    monkeypatch.setattr(repo, "purge_expired", lambda h, d: calls.append((h, d)) or {})
    w = WorkerThread(repo, settings)
    assert w.maybe_purge(now=1000.0) is True  # first loop iteration
    assert w.maybe_purge(now=1000.0 + 599) is False
    assert w.maybe_purge(now=1000.0 + 601) is True
    assert calls == [(settings.keep_original_hours, settings.keep_results_days)] * 2


def test_purge_failure_does_not_stop_worker(tmp_path, monkeypatch):
    settings = replace(load_settings(), data_dir=tmp_path)
    repo = Repository(tmp_path)

    def boom(*a):
        raise OSError("disk busy")

    monkeypatch.setattr(repo, "purge_expired", boom)
    assert WorkerThread(repo, settings).maybe_purge(now=0.0) is True  # logged, not raised
