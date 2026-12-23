"""Versioned HTTP API (/api/v1)."""

from __future__ import annotations

import shutil
import time
from collections import defaultdict, deque

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from ..pipeline.media import MediaValidationError, inspect_media, sniff_container, validate_media
from ..schemas import (
    AnalysisCreate,
    AnalysisStatus,
    YouTubeMetadataOut,
    YouTubeResolveRequest,
    YouTubeResolveResponse,
)
from ..storage.repository import TERMINAL_STATUSES, new_id
from ..youtube import PREVIEW_MESSAGE, YouTubeUrlError, fetch_official_metadata, parse_youtube_url

router = APIRouter(prefix="/api/v1")

CHUNK = 1024 * 1024
_MEDIA_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "mp4": "video/mp4", "webm": "video/webm",
    "json": "application/json", "csv": "text/csv", "mov": "video/quicktime",
}


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: float):
        self.max, self.window = max_events, window_seconds
        self.events: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> bool:
        now = time.monotonic()
        q = self.events[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max:
            return False
        q.append(now)
        return True


upload_limiter = RateLimiter(30, 600)


def _ctx(request: Request):
    return request.app.state.repo, request.app.state.settings


def _status_out(a: dict) -> AnalysisStatus:
    return AnalysisStatus(
        analysis_id=a["id"], video_id=a["video_id"], status=a["status"], stage=a["stage"],
        progress_percent=a["progress_percent"], message=a["message"], error=a["error"],
        created_at=a["created_at"], started_at=a["started_at"], completed_at=a["completed_at"], config=a["config"],
    )


# ---------------- YouTube (preview only) ----------------
@router.post("/youtube/resolve", response_model=YouTubeResolveResponse)
def resolve_youtube(body: YouTubeResolveRequest, request: Request):
    _, settings = _ctx(request)
    try:
        parsed = parse_youtube_url(body.url)
    except YouTubeUrlError as exc:
        return YouTubeResolveResponse(valid=False, message=str(exc))
    meta = fetch_official_metadata(parsed.video_id, settings.youtube_api_key)
    if meta.live_broadcast_content in {"live", "upcoming"}:
        return YouTubeResolveResponse(valid=False, video_id=parsed.video_id, message="Live streams are not supported in this version.")
    return YouTubeResolveResponse(
        valid=True,
        video_id=parsed.video_id,
        embed_url=parsed.embed_url,
        watch_url=parsed.watch_url,
        start_seconds=parsed.start_seconds,
        metadata=YouTubeMetadataOut(
            title=meta.title, channel_title=meta.channel_title,
            duration_seconds=meta.duration_seconds, thumbnail_url=meta.thumbnail_url,
        ),
        message=PREVIEW_MESSAGE,
    )


# ---------------- Videos ----------------
def _video_out(v: dict) -> dict:
    return {
        "video_id": v["id"],
        "filename": v["original_filename"],
        "metadata": v["metadata"],
        "created_at": v["created_at"],
        "stream_url": f"/api/v1/videos/{v['id']}/stream",
        "validation": "valid",
    }


@router.post("/videos", status_code=201)
async def upload_video(
    request: Request,
    file: UploadFile = File(...),
    confirm_rights: bool = Form(False),
):
    repo, settings = _ctx(request)
    if not confirm_rights:
        raise HTTPException(400, "Please confirm you have permission to process this video.")
    client = request.client.host if request.client else "unknown"
    if not upload_limiter.check(client):
        raise HTTPException(429, "Too many uploads. Please wait a few minutes.")

    video_id = new_id("vid")
    head = await file.read(64)
    container = sniff_container(head)
    if container is None:
        raise HTTPException(415, "Unsupported file type. Upload an MP4, MOV or WebM video.")
    dest = repo.video_path(video_id, container)
    size = len(head)
    try:
        with dest.open("wb") as out:
            out.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(413, f"File is larger than the {settings.max_upload_mb} MB limit.")
                out.write(chunk)
        info = inspect_media(dest)
        validate_media(info, settings.max_upload_bytes, settings.max_duration_seconds)
    except HTTPException:
        shutil.rmtree(dest.parent, ignore_errors=True)
        raise
    except MediaValidationError as exc:
        shutil.rmtree(dest.parent, ignore_errors=True)
        raise HTTPException(422, str(exc)) from exc
    v = repo.create_video(video_id, file.filename or "upload", container, info.to_dict())
    return _video_out(v)


@router.get("/videos/{video_id}")
def get_video(video_id: str, request: Request):
    repo, _ = _ctx(request)
    v = repo.get_video(video_id)
    if not v:
        raise HTTPException(404, "Video not found.")
    out = _video_out(v)
    out["original_available"] = repo.stored_video_file(video_id) is not None
    return out


@router.get("/videos/{video_id}/stream")
def stream_video(video_id: str, request: Request):
    repo, _ = _ctx(request)
    p = repo.stored_video_file(video_id)
    if p is None:
        raise HTTPException(404, "The original video is no longer stored (retention policy or deleted).")
    return FileResponse(p, media_type=_MEDIA_TYPES.get(p.suffix.lstrip("."), "application/octet-stream"))


@router.delete("/videos/{video_id}")
def delete_video(video_id: str, request: Request):
    repo, _ = _ctx(request)
    if not repo.delete_video(video_id):
        raise HTTPException(404, "Video not found.")
    return {"deleted": True, "video_id": video_id}


@router.post("/demo", status_code=201)
def create_demo_video(request: Request):
    """Register the synthetic, rights-cleared demo clip as an uploaded video."""
    from ..demo.synthetic import demo_analysis_config, ensure_demo_clip

    repo, settings = _ctx(request)
    clip = ensure_demo_clip(settings.data_dir / "demo")
    video_id = new_id("vid")
    dest = repo.video_path(video_id, "webm")
    shutil.copyfile(clip, dest)
    info = inspect_media(dest)
    v = repo.create_video(video_id, "sportiq_synthetic_demo.webm", "webm", info.to_dict())
    out = _video_out(v)
    # The generator knows the demo's exact pitch geometry, so the demo can show the
    # calibrated mini-map without anyone clicking landmarks. Uploads never get this.
    out["suggested_config"] = demo_analysis_config()
    return out


# ---------------- Analyses ----------------
@router.post("/analyses", status_code=201)
def create_analysis(body: AnalysisCreate, request: Request):
    repo, settings = _ctx(request)
    if repo.stored_video_file(body.video_id) is None:
        raise HTTPException(404, "Video not found or no longer stored.")
    cfg = body.config.model_dump(exclude_none=True)
    if cfg.get("detector") == "onnx" and not settings.onnx_model_path:
        raise HTTPException(400, "The ONNX detector is not configured on this server.")
    if cfg.get("detector") == "yolox" and not settings.yolox_model_path:
        raise HTTPException(400, "The YOLOX detector's weights are not installed on this server.")
    a = repo.create_analysis(body.video_id, cfg)
    return {"analysis_id": a["id"], "status": a["status"]}


@router.get("/analyses")
def list_analyses(request: Request, limit: int = 20, offset: int = 0):
    """Recent analyses, newest first. Single-user local service: there are no accounts, so this lists every
    stored analysis; a multi-user deployment would need per-user scoping before exposing it."""
    if not (1 <= limit <= 100) or offset < 0:
        raise HTTPException(400, "limit must be 1-100 and offset 0 or more.")
    repo, _ = _ctx(request)
    items, total = repo.list_analyses(limit, offset)
    return {"analyses": items, "total": total, "limit": limit, "offset": offset}


@router.get("/analyses/{analysis_id}", response_model=AnalysisStatus)
def get_analysis(analysis_id: str, request: Request):
    repo, _ = _ctx(request)
    a = repo.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "Analysis not found.")
    return _status_out(a)


@router.get("/analyses/{analysis_id}/results")
def get_results(analysis_id: str, request: Request):
    repo, _ = _ctx(request)
    a = repo.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "Analysis not found.")
    if a["status"] not in {"completed", "completed_with_limitations"}:
        raise HTTPException(409, f"Results are not ready (status: {a['status']}).")
    r = repo.load_results(analysis_id)
    if r is None:
        raise HTTPException(404, "Results were deleted under the retention policy.")
    return r


@router.delete("/analyses/{analysis_id}")
def delete_analysis(analysis_id: str, request: Request):
    """Delete one analysis and its generated files. The uploaded video and its other analyses stay."""
    repo, _ = _ctx(request)
    outcome = repo.delete_analysis(analysis_id)
    if outcome == "not_found":
        raise HTTPException(404, "Analysis not found.")
    if outcome == "running":
        raise HTTPException(409, "The analysis is still queued or running. Cancel it first.")
    return {"deleted": True, "analysis_id": analysis_id}


@router.post("/analyses/{analysis_id}/cancel", response_model=AnalysisStatus)
def cancel_analysis(analysis_id: str, request: Request):
    repo, _ = _ctx(request)
    a = repo.request_cancel(analysis_id)
    if not a:
        raise HTTPException(404, "Analysis not found.")
    return _status_out(a)


@router.post("/analyses/{analysis_id}/retry", status_code=201)
def retry_analysis(analysis_id: str, request: Request):
    repo, _ = _ctx(request)
    a = repo.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "Analysis not found.")
    if a["status"] not in TERMINAL_STATUSES:
        raise HTTPException(409, "This analysis is still running.")
    if repo.stored_video_file(a["video_id"]) is None:
        raise HTTPException(410, "The original video is no longer stored; upload it again.")
    new = repo.create_analysis(a["video_id"], a["config"])
    return {"analysis_id": new["id"], "status": new["status"]}


@router.get("/artifacts/{analysis_id}/{name}")
def get_artifact(analysis_id: str, name: str, request: Request):
    repo, _ = _ctx(request)
    p = repo.artifact_path(analysis_id, name)
    if p is None:
        raise HTTPException(404, "Artifact not found.")
    headers = {"Content-Disposition": f'attachment; filename="sportiq_{analysis_id}_{name}"'} if p.suffix in {".csv", ".json"} else None
    return FileResponse(p, media_type=_MEDIA_TYPES.get(p.suffix.lstrip("."), "application/octet-stream"), headers=headers)
