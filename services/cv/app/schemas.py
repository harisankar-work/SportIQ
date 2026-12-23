"""Pydantic request/response schemas for the versioned API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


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


class KitPick(BaseModel):
    """A player the user clicked as wearing one of the two kits (Amendment 14): the box shown on the
    analysed frame at time ``t``, in source pixels. The server measures the shirt colour itself."""

    t: float = Field(ge=0.0, le=24 * 3600)
    bbox_xyxy: list[float] = Field(min_length=4, max_length=4)
    kit: Literal["team_a", "team_b"]

    @model_validator(mode="after")
    def _box(self) -> "KitPick":
        x1, y1, x2, y2 = self.bbox_xyxy
        if min(self.bbox_xyxy) < 0 or max(self.bbox_xyxy) > 20000 or x2 <= x1 or y2 <= y1:
            raise ValueError("bbox_xyxy must be x1 < x2 and y1 < y2, in pixels")
        return self


class ShotCorrection(BaseModel):
    """What the user changed about one shot (Amendment 15): its type, whether it is used, or both. The shot is
    found by its time span, because shot IDs are only numbered within a run."""

    start_seconds: float = Field(ge=0.0, le=24 * 3600)
    end_seconds: float = Field(gt=0.0, le=24 * 3600)
    shot_type: Literal["wide", "medium_or_unknown", "close_up_or_non_pitch"] | None = None
    use: bool | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "ShotCorrection":
        if self.end_seconds <= self.start_seconds:
            raise ValueError("end_seconds must be after start_seconds")
        if self.shot_type is None and self.use is None:
            raise ValueError("a shot correction needs shot_type, use, or both")
        return self


MAX_KIT_PICKS = 20
MAX_SHOT_CORRECTIONS = 500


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
    # Players the user picked as each kit; kit grouping then uses their colours instead of finding two groups.
    kit_picks: list[KitPick] | None = Field(None, max_length=MAX_KIT_PICKS)
    # Shots the user left out, brought back or retyped; every other shot is decided automatically.
    shot_corrections: list[ShotCorrection] | None = Field(None, max_length=MAX_SHOT_CORRECTIONS)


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
