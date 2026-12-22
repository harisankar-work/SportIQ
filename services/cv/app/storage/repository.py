"""SQLite job/video repository and filesystem artefact store.

Interfaces are deliberately small so PostgreSQL / object storage can replace
them later. Filesystem paths never leave this module: the API only sees
opaque IDs.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

TERMINAL_STATUSES = {"completed", "completed_with_limitations", "failed", "cancelled"}
ARTIFACT_NAME_RE = re.compile(r"^[a-z0-9_]{1,64}\.(png|jpg|mp4|webm|json|csv)$")
ID_RE = re.compile(r"^[a-z]{1,4}_[A-Za-z0-9_-]{16,32}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    original_filename TEXT NOT NULL,
    stored_ext TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    stage TEXT,
    message TEXT,
    progress_percent REAL,
    config_json TEXT NOT NULL,
    error TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_analyses_status ON analyses(status, created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(12).replace('-', 'x').replace('_', 'y')}"


def valid_id(value: str) -> bool:
    return bool(ID_RE.fullmatch(value or ""))


class Repository:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "sportiq.db"
        self.videos_dir = self.data_dir / "videos"
        self.analyses_dir = self.data_dir / "analyses"
        self.videos_dir.mkdir(parents=True, exist_ok=True)
        self.analyses_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    # ---------- videos ----------
    def video_path(self, video_id: str, ext: str) -> Path:
        if not valid_id(video_id) or ext not in {"mp4", "mov", "webm"}:
            raise ValueError("invalid video reference")
        d = self.videos_dir / video_id
        d.mkdir(parents=True, exist_ok=True)
        return d / f"original.{ext}"

    def create_video(self, video_id: str, original_filename: str, ext: str, metadata: dict) -> dict:
        safe_name = re.sub(r"[^\w.\- ]", "_", original_filename)[:120] or "upload"
        with self._conn() as c:
            c.execute(
                "INSERT INTO videos (id, original_filename, stored_ext, metadata_json, created_at) VALUES (?,?,?,?,?)",
                (video_id, safe_name, ext, json.dumps(metadata), now_iso()),
            )
        return self.get_video(video_id)

    def get_video(self, video_id: str) -> dict | None:
        if not valid_id(video_id):
            return None
        with self._conn() as c:
            row = c.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["metadata"] = json.loads(d.pop("metadata_json"))
        return d

    def stored_video_file(self, video_id: str) -> Path | None:
        v = self.get_video(video_id)
        if not v:
            return None
        p = self.videos_dir / video_id / f"original.{v['stored_ext']}"
        return p if p.exists() else None

    def delete_video(self, video_id: str) -> bool:
        v = self.get_video(video_id)
        if not v:
            return False
        with self._conn() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM analyses WHERE video_id = ?", (video_id,))]
            c.execute("UPDATE analyses SET cancel_requested = 1 WHERE video_id = ?", (video_id,))
            c.execute("DELETE FROM analyses WHERE video_id = ?", (video_id,))
            c.execute("DELETE FROM videos WHERE id = ?", (video_id,))
        shutil.rmtree(self.videos_dir / video_id, ignore_errors=True)
        for aid in ids:
            shutil.rmtree(self.analyses_dir / aid, ignore_errors=True)
        return True

    # ---------- analyses ----------
    def delete_analysis(self, analysis_id: str) -> str:
        """Delete one finished analysis and its files; the video and its other analyses stay.

        Returns "deleted", "not_found", or "running" (queued or processing: cancel it first).
        """
        a = self.get_analysis(analysis_id)
        if not a:
            return "not_found"
        if a["status"] not in TERMINAL_STATUSES:
            return "running"
        with self._conn() as c:
            c.execute("DELETE FROM analyses WHERE id = ? AND status IN (%s)" % ",".join("?" * len(TERMINAL_STATUSES)),
                      (analysis_id, *sorted(TERMINAL_STATUSES)))
        shutil.rmtree(self.analyses_dir / analysis_id, ignore_errors=True)
        return "deleted"

    def create_analysis(self, video_id: str, config: dict) -> dict:
        aid = new_id("an")
        with self._conn() as c:
            c.execute(
                "INSERT INTO analyses (id, video_id, status, stage, message, config_json, created_at) VALUES (?,?,?,?,?,?,?)",
                (aid, video_id, "queued", "queued", "Waiting for the analysis worker.", json.dumps(config), now_iso()),
            )
        (self.analyses_dir / aid).mkdir(parents=True, exist_ok=True)
        return self.get_analysis(aid)

    def get_analysis(self, analysis_id: str) -> dict | None:
        if not valid_id(analysis_id):
            return None
        with self._conn() as c:
            row = c.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["config"] = json.loads(d.pop("config_json"))
        d["cancel_requested"] = bool(d["cancel_requested"])
        return d

    def list_analyses(self, limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
        """Newest first, with the source file's name and duration, for a "recent analyses" list."""
        with self._conn() as c:
            total = c.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
            rows = c.execute(
                "SELECT a.id, a.video_id, a.status, a.created_at, a.completed_at, "
                "v.original_filename, v.metadata_json FROM analyses a JOIN videos v ON v.id = a.video_id "
                "ORDER BY a.created_at DESC, a.rowid DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        out = []
        for r in rows:
            meta = json.loads(r["metadata_json"] or "{}")
            out.append({
                "analysis_id": r["id"], "video_id": r["video_id"], "filename": r["original_filename"],
                "duration_seconds": meta.get("duration_seconds"), "status": r["status"],
                "created_at": r["created_at"], "completed_at": r["completed_at"],
            })
        return out, total

    def claim_next(self) -> dict | None:
        with self._lock, self._conn() as c:
            row = c.execute(
                "UPDATE analyses SET status='processing', stage='inspecting', message='Inspecting video.', "
                "started_at=?, attempts=attempts+1 WHERE id = (SELECT id FROM analyses WHERE status='queued' "
                "AND cancel_requested=0 ORDER BY created_at LIMIT 1) RETURNING id",
                (now_iso(),),
            ).fetchone()
        return self.get_analysis(row["id"]) if row else None

    def update_progress(self, analysis_id: str, stage: str, message: str, progress: float | None = None) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE analyses SET stage=?, message=?, progress_percent=? WHERE id=? AND status='processing'",
                (stage, message, None if progress is None else round(progress, 1), analysis_id),
            )

    def finish(self, analysis_id: str, status: str, message: str, error: str | None = None) -> None:
        assert status in TERMINAL_STATUSES
        with self._conn() as c:
            c.execute(
                "UPDATE analyses SET status=?, stage=?, message=?, error=?, completed_at=?, "
                "progress_percent=CASE WHEN ? IN ('completed','completed_with_limitations') THEN 100 ELSE progress_percent END "
                "WHERE id=?",
                (status, status, message, error, now_iso(), status, analysis_id),
            )

    def request_cancel(self, analysis_id: str) -> dict | None:
        a = self.get_analysis(analysis_id)
        if not a:
            return None
        with self._conn() as c:
            if a["status"] == "queued":
                c.execute(
                    "UPDATE analyses SET status='cancelled', stage='cancelled', message='Cancelled before processing started.', "
                    "cancel_requested=1, completed_at=? WHERE id=?",
                    (now_iso(), analysis_id),
                )
            elif a["status"] == "processing":
                c.execute("UPDATE analyses SET cancel_requested=1, message='Cancelling...' WHERE id=?", (analysis_id,))
        return self.get_analysis(analysis_id)

    def is_cancel_requested(self, analysis_id: str) -> bool:
        with self._conn() as c:
            row = c.execute("SELECT cancel_requested FROM analyses WHERE id=?", (analysis_id,)).fetchone()
        return row is None or bool(row["cancel_requested"])  # deleted counts as cancelled

    def recover_interrupted(self) -> int:
        """Jobs left 'processing' by a crashed worker are re-queued once, then failed."""
        with self._conn() as c:
            c.execute(
                "UPDATE analyses SET status='failed', stage='failed', message='The worker stopped unexpectedly.', "
                "error='worker_interrupted', completed_at=? WHERE status='processing' AND attempts >= 2",
                (now_iso(),),
            )
            cur = c.execute(
                "UPDATE analyses SET status='queued', stage='queued', message='Re-queued after a worker restart.' "
                "WHERE status='processing'"
            )
            return cur.rowcount

    # ---------- retention ----------
    def purge_expired(self, keep_original_hours: int, keep_results_days: int, now: datetime | None = None) -> dict:
        """Enforce the retention policy. A limit of 0 disables that rule.

        * Original uploads older than ``keep_original_hours`` are deleted, unless
          an analysis of that video is queued or running. The video record stays
          so finished results can still say which file they came from.
        * Finished analyses (completed, failed or cancelled) whose completion is
          older than ``keep_results_days`` are deleted with all their artefacts.
        * A video record with no stored original and no remaining analyses is
          removed.
        """
        now = now or datetime.now(timezone.utc)
        counts = {"originals_deleted": 0, "analyses_deleted": 0, "videos_deleted": 0}

        def older_than(iso: str | None, seconds: float) -> bool:
            if not iso:
                return False
            try:
                ts = datetime.fromisoformat(iso)
            except ValueError:
                return False
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return (now - ts).total_seconds() > seconds

        with self._conn() as c:
            videos = [dict(r) for r in c.execute("SELECT id, created_at FROM videos")]
            active = {r["video_id"] for r in c.execute(
                "SELECT DISTINCT video_id FROM analyses WHERE status IN ('queued', 'processing')")}
            finished = [dict(r) for r in c.execute(
                "SELECT id, completed_at FROM analyses WHERE status IN ('completed','completed_with_limitations','failed','cancelled')")]

        if keep_results_days > 0:
            limit = keep_results_days * 86400
            for a in finished:
                if older_than(a["completed_at"], limit):
                    with self._conn() as c:
                        c.execute("DELETE FROM analyses WHERE id = ?", (a["id"],))
                    shutil.rmtree(self.analyses_dir / a["id"], ignore_errors=True)
                    counts["analyses_deleted"] += 1

        if keep_original_hours > 0:
            limit = keep_original_hours * 3600
            for v in videos:
                folder = self.videos_dir / v["id"]
                if v["id"] in active or not folder.exists():
                    continue
                if older_than(v["created_at"], limit):
                    shutil.rmtree(folder, ignore_errors=True)
                    counts["originals_deleted"] += 1

        with self._conn() as c:
            remaining = {r["video_id"] for r in c.execute("SELECT DISTINCT video_id FROM analyses")}
            for v in videos:
                if v["id"] not in remaining and not (self.videos_dir / v["id"]).exists():
                    c.execute("DELETE FROM videos WHERE id = ?", (v["id"],))
                    counts["videos_deleted"] += 1
        return counts

    # ---------- artefacts ----------
    def analysis_dir(self, analysis_id: str) -> Path:
        if not valid_id(analysis_id):
            raise ValueError("invalid analysis id")
        d = self.analyses_dir / analysis_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def artifact_path(self, analysis_id: str, name: str) -> Path | None:
        if not valid_id(analysis_id) or not ARTIFACT_NAME_RE.fullmatch(name or ""):
            return None
        p = (self.analyses_dir / analysis_id / name).resolve()
        if self.analyses_dir.resolve() not in p.parents:
            return None
        return p if p.exists() else None

    def save_results(self, analysis_id: str, results: dict) -> None:
        tmp = self.analysis_dir(analysis_id) / "results.json.tmp"
        tmp.write_text(json.dumps(results), encoding="utf-8")
        tmp.replace(self.analysis_dir(analysis_id) / "results.json")

    def load_results(self, analysis_id: str) -> dict | None:
        p = self.artifact_path(analysis_id, "results.json")
        return json.loads(p.read_text(encoding="utf-8")) if p else None
