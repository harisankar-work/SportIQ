"""Manual pitch calibration with an OpenCV homography (feature-flagged).

The user marks >= 4 image points with known pitch coordinates (metres on a
105 x 68 m pitch by default). We fit a homography, reject degenerate or
unstable fits by reprojection error, and map player footpoints onto the
pitch plane. A homography only holds while the camera does not pan or zoom,
so calibrations are per shot.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

PITCH_LENGTH_M = 105.0
PITCH_WIDTH_M = 68.0
DEFAULT_MAX_REPROJECTION_ERROR_M = 1.5


class CalibrationError(ValueError):
    pass


@dataclass
class Calibration:
    homography: np.ndarray  # image -> pitch
    reprojection_error_m: float
    holdout_error_m: float | None
    status: str  # "calibrated" | "rejected"


def _check_points(image_pts: np.ndarray, pitch_pts: np.ndarray) -> None:
    if image_pts.shape != pitch_pts.shape or image_pts.ndim != 2 or image_pts.shape[1] != 2:
        raise CalibrationError("Image and pitch points must be matching N x 2 arrays.")
    if len(image_pts) < 4:
        raise CalibrationError("At least four point pairs are required.")
    for pts, label in ((image_pts, "image"), (pitch_pts, "pitch")):
        if not np.all(np.isfinite(pts)):
            raise CalibrationError(f"Non-finite {label} coordinates.")
        hull = cv2.convexHull(pts.astype(np.float32))
        if cv2.contourArea(hull) < 1e-3 * max(1.0, float(np.ptp(pts[:, 0]) * np.ptp(pts[:, 1]) or 1.0)):
            raise CalibrationError(f"The {label} points are collinear or degenerate.")
        if len(np.unique(np.round(pts, 3), axis=0)) < len(pts):
            raise CalibrationError(f"Duplicate {label} points.")


def reprojection_error(H: np.ndarray, image_pts: np.ndarray, pitch_pts: np.ndarray) -> float:
    mapped = cv2.perspectiveTransform(image_pts.reshape(-1, 1, 2).astype(np.float64), H).reshape(-1, 2)
    return float(np.mean(np.linalg.norm(mapped - pitch_pts, axis=1)))


def calibrate(
    image_points,
    pitch_points,
    holdout_image_points=None,
    holdout_pitch_points=None,
    max_error_m: float = DEFAULT_MAX_REPROJECTION_ERROR_M,
) -> Calibration:
    img = np.asarray(image_points, dtype=np.float64)
    pit = np.asarray(pitch_points, dtype=np.float64)
    _check_points(img, pit)
    H, _ = cv2.findHomography(img, pit, method=0)
    if H is None or not np.all(np.isfinite(H)) or abs(np.linalg.det(H)) < 1e-12:
        raise CalibrationError("Could not compute a stable homography from these points.")
    err = reprojection_error(H, img, pit)
    hold = None
    if holdout_image_points is not None and holdout_pitch_points is not None:
        hold = reprojection_error(H, np.asarray(holdout_image_points, float), np.asarray(holdout_pitch_points, float))
    worst = max(err, hold or 0.0)
    status = "calibrated" if worst <= max_error_m else "rejected"
    return Calibration(H, round(err, 4), None if hold is None else round(hold, 4), status)


def image_to_pitch(H: np.ndarray, points_xy) -> np.ndarray:
    pts = np.asarray(points_xy, dtype=np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, H).reshape(-1, 2)


def on_pitch(xy: np.ndarray, margin_m: float = 3.0) -> np.ndarray:
    return (
        (xy[:, 0] >= -margin_m) & (xy[:, 0] <= PITCH_LENGTH_M + margin_m)
        & (xy[:, 1] >= -margin_m) & (xy[:, 1] <= PITCH_WIDTH_M + margin_m)
    )
