# Model card: SportIQ CV pipeline 0.1.0

## Components and licences

| Component | What | Licence |
|---|---|---|
| `opencv-pitch-blob` (default detector) | Classical detector written for SportIQ: HSV grass segmentation → pitch hull → non-grass connected components filtered by size, aspect and fill. The confidence is a geometric heuristic score, not a probability. | Project code. Uses OpenCV (Apache-2.0). No weights. |
| `opencv-hog-people` | OpenCV's built-in HOG + linear SVM pedestrian detector (Dalal & Triggs). Works better on large, upright people. | Weights ship inside OpenCV (Apache-2.0). Requires OpenCV 4.x; removed from the main OpenCV 5 wheel. |
| `opencv-dnn-onnx` (optional) | Any YOLO-format ONNX model loaded with `cv2.dnn`. **No weights are bundled.** | Depends on the model you supply. Check code, weights *and* training-data terms separately. Ultralytics YOLO weights are AGPL-3.0. |
| Tracker | ByteTrack-style two-stage association written from the paper (Zhang et al., ECCV 2022). The reference implementation is MIT; no code was copied. Uses `cv2.KalmanFilter` and SciPy `linear_sum_assignment`. | Project code; SciPy BSD-3. |
| Team grouping | Median torso Lab colour per track → `cv2.kmeans` (k=2) with a separation threshold, outlier rejection and abstention. | Project code. |

## Intended use
Visual, coverage-aware exploration of football clips that the user has the right to process: where visible players were active on screen, how much of a clip is usable, and how shots are structured.

## Out of scope
Player identification, face recognition, scouting or employment decisions, betting, real-world speed or distance, possession and passes, and any full-match statistic from highlights.

## Known limitations
- The default detector depends on visible grass. It returns nothing on close-ups, crowd shots, snow or unusual pitch colours, and those shots are excluded from spatial metrics. It merges players who overlap and can fire on advertising boards that sit inside the pitch hull.
- At 5 fps, tracks fragment when players cross or the camera moves quickly. IDs reset at every cut by design.
- Kit grouping abstains when the two kits have similar colours or players are small. Goalkeepers and referees are usually "unresolved".
- Replays, slow motion and graphics are only flagged heuristically (short shots after a cut).
- Pitch calibration exists as a backend feature flag with per-shot manual points. There is no calibration UI yet, and a single homography is invalid once the camera pans or zooms.
- Evaluated only on synthetic footage so far. See EVALUATION.md.

## Reproducibility
`cv2.setRNGSeed(7)` is fixed for k-means, and detection and tracking are deterministic. Re-running the same clip with the same configuration yields identical metrics (covered by `test_rerun_gives_identical_metrics`). Every result carries `pipeline_version`, `schema_version`, model name and version, and all thresholds.
