"""Runtime configuration, read from environment variables and validated at startup."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PIPELINE_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"

_SERVICE_ROOT = Path(__file__).resolve().parent.parent
# Fetched by scripts/fetch_models.py (git-ignored); see docs/MODEL_CARD.md.
DEFAULT_YOLOX_MODEL = _SERVICE_ROOT.parent.parent / "data" / "models" / "object_detection_yolox_2022nov.onnx"
DETECTORS = {"auto", "yolox", "pitch_blob", "hog", "onnx"}


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:  # pragma: no cover - defensive
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if not lo <= value <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}, got {value}")
    return value


def _env_float(name: str, default: float, lo: float, hi: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:  # pragma: no cover - defensive
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if not lo <= value <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}, got {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_upload_mb: int = 500
    max_duration_seconds: int = 1200
    sample_fps: float = 5.0
    detector_confidence: float = 0.35
    detector: str = "pitch_blob"
    onnx_model_path: str | None = None
    yolox_model_path: str | None = None
    yolox_scale: float = 0.75
    # Why "auto" chose the classical detector (no YOLOX weights installed); None when it did not.
    detector_fallback: str | None = None
    analysis_width: int = 1280
    keep_original_hours: int = 24
    keep_results_days: int = 7
    purge_interval_minutes: int = 10
    embedded_worker: bool = True
    youtube_api_key: str | None = field(default=None, repr=False)
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sportiq.db"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("SPORTIQ_DATA_DIR", str(_SERVICE_ROOT / "var"))).resolve()
    detector = os.environ.get("SPORTIQ_DETECTOR", "auto").strip()
    if detector not in DETECTORS:
        raise ValueError(f"SPORTIQ_DETECTOR must be one of {', '.join(sorted(DETECTORS))}")
    onnx_path = os.environ.get("SPORTIQ_ONNX_MODEL_PATH") or None
    if detector == "onnx" and not onnx_path:
        raise ValueError("SPORTIQ_DETECTOR=onnx requires SPORTIQ_ONNX_MODEL_PATH")
    yolox_file = Path(os.environ.get("SPORTIQ_YOLOX_MODEL_PATH") or DEFAULT_YOLOX_MODEL)
    yolox_path = str(yolox_file) if yolox_file.is_file() else None
    fallback = None
    if detector == "yolox" and yolox_path is None:
        raise ValueError(f"SPORTIQ_DETECTOR=yolox but no weights at {yolox_file}; run scripts/fetch_models.py")
    if detector == "auto":
        detector = "yolox" if yolox_path else "pitch_blob"
        if yolox_path is None:
            fallback = "The learned detector's weights are not installed on this server, so the classical detector was used."
    origins = tuple(
        o.strip()
        for o in os.environ.get(
            "SPORTIQ_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if o.strip()
    )
    settings = Settings(
        data_dir=data_dir,
        max_upload_mb=_env_int("SPORTIQ_MAX_UPLOAD_MB", 500, 1, 10_000),
        max_duration_seconds=_env_int("SPORTIQ_MAX_DURATION_SECONDS", 1200, 1, 4 * 3600),
        sample_fps=_env_float("SPORTIQ_SAMPLE_FPS", 5.0, 0.5, 30.0),
        detector_confidence=_env_float("SPORTIQ_DETECTOR_CONFIDENCE", 0.35, 0.0, 1.0),
        detector=detector,
        onnx_model_path=onnx_path,
        yolox_model_path=yolox_path,
        yolox_scale=_env_float("SPORTIQ_YOLOX_SCALE", 0.75, 0.25, 2.0),
        detector_fallback=fallback,
        analysis_width=_env_int("SPORTIQ_ANALYSIS_WIDTH", 1280, 160, 3840),
        keep_original_hours=_env_int("SPORTIQ_KEEP_ORIGINAL_HOURS", 24, 0, 24 * 365),
        keep_results_days=_env_int("SPORTIQ_KEEP_RESULTS_DAYS", 7, 0, 365),
        purge_interval_minutes=_env_int("SPORTIQ_PURGE_INTERVAL_MINUTES", 10, 1, 24 * 60),
        embedded_worker=_env_bool("SPORTIQ_EMBEDDED_WORKER", True),
        youtube_api_key=os.environ.get("YOUTUBE_DATA_API_KEY") or None,
        cors_origins=origins,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
