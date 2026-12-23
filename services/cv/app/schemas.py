"""Pydantic request/response schemas for the versioned API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class YouTubeResolveRequest(BaseModel):
    url: str = Field(max_length=2048)


class YouTubeMetadataOut(BaseModel):
    title: str | None = None
    channel_title: str | None = None
    duration_seconds: int | None = None
    thumbnail_url: str | None = None


class YouTubeResolveResponse(BaseModel):
    valid: bool
    video_id: str | None = None
    embed_url: str | None = None
    watch_url: str | None = None
    start_seconds: int | None = None
    metadata: YouTubeMetadataOut = YouTubeMetadataOut()
    analysis_mode: Literal["preview_only"] = "preview_only"
    message: str


class PitchPoints(BaseModel):
    image_points: list[list[float]] = Field(min_length=4, max_length=20)
    pitch_points: list[list[float]] = Field(min_length=4, max_length=20)
    holdout_image_points: list[list[float]] | None = None
    holdout_pitch_points: list[list[float]] | None = None


class TimedPitchPoints(PitchPoints):
    """Calibration points marked on the frame shown at time ``t`` (seconds)."""

    t: float = Field(ge=0.0, le=24 * 3600)


class AnalysisConfig(BaseModel):
    sample_fps: float = Field(5.0, ge=0.5, le=15.0)
    detector_confidence: float = Field(0.35, ge=0.05, le=0.95)
    detector: Literal["yolox", "pitch_blob", "hog", "onnx"] | None = None
    enable_team_clustering: bool = True
    enable_jersey_numbers: bool = True
    enable_track_rejoin: bool = True  # rejoin lost tracks within a shot (Amendment 8); off only for comparisons
    enable_pitch_calibration: bool = False
    pitch_calibrations: dict[str, PitchPoints] | None = None
    pitch_calibrations_by_time: list[TimedPitchPoints] | None = Field(None, max_length=50)
    calibration_source: Literal["user", "demo_generator"] = "user"
    enable_broadcast_render: bool = True


class AnalysisCreate(BaseModel):
    video_id: str = Field(max_length=64)
    config: AnalysisConfig = AnalysisConfig()


class AnalysisStatus(BaseModel):
    analysis_id: str
    video_id: str
    status: str
    stage: str | None
    progress_percent: float | None
    message: str | None
    error: str | None = None
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    config: dict
