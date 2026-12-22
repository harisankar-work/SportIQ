# Model card: SportIQ CV pipeline 0.1.0

## Components and licences

| Component | What | Licence |
|---|---|---|
| `opencv-pitch-blob` (default detector) | Classical detector written for SportIQ: HSV grass segmentation → pitch hull → non-grass connected components filtered by size, aspect and fill. The confidence is a geometric heuristic score, not a probability. | Project code. Uses OpenCV (Apache-2.0). No weights. |
| `opencv-hog-people` | OpenCV's built-in HOG + linear SVM pedestrian detector (Dalal & Triggs). Works better on large, upright people. | Weights ship inside OpenCV (Apache-2.0). Requires OpenCV 4.x; removed from the main OpenCV 5 wheel. |
| `opencv-dnn-onnx` (optional) | Any YOLO-format ONNX model loaded with `cv2.dnn`. **No weights are bundled.** | Depends on the model you supply. Check code, weights *and* training-data terms separately. Ultralytics YOLO weights are AGPL-3.0. |
| Tracker | ByteTrack-style two-stage association written from the paper (Zhang et al., ECCV 2022). The reference implementation is MIT; no code was copied. Uses `cv2.KalmanFilter` and SciPy `linear_sum_assignment`. | Project code; SciPy BSD-3. |
| Team grouping | Median torso Lab colour per track → `cv2.kmeans` (k=2) with a separation threshold, outlier rejection and abstention. | Project code. |
| Camera-motion compensation | Per sampled frame: Shi-Tomasi corners on the pitch (players masked out) → pyramidal Lucas-Kanade flow with a forward-backward check → `cv2.estimateAffinePartial2D` (RANSAC similarity: pan, zoom, roll). Chained within a shot; a step with < 12 inliers or an implausible zoom is marked *lost* and projections beyond it are dropped. | Project code; OpenCV (Apache-2.0). |
| Pitch calibration | Landmark clicks (≥ 4, UI) → `cv2.findHomography`, rejected above 1.5 m mean error. Wide shots only. Exactly four points always fit, so such calibrations are flagged `unverified_minimum_points`. The homography of the calibrated frame is carried to every frame of the shot through the camera-motion chain. | Project code; OpenCV (Apache-2.0). |
| Broadcast renderer (`sportiq-broadcast` 1.0.0) | Second pass over the upload at ≤ 12.5 fps: perspective-correct 1 m rings at each footpoint (ellipses when uncalibrated), agreed shirt numbers, 2 s trails reprojected through the camera chain, team convex hulls, a mini-map with camera field of view and nearest-visible-player zones (clipped to the field of view), title card, shot lower-thirds, and a tactical-snapshot PNG. Overlays are linearly interpolated between sampled frames; nothing is drawn that is not in the results. VP8 WebM. | Project code; OpenCV (Apache-2.0). Hershey fonts. |
| Shirt-number reader (`sportiq-opencv-digit-knn` 0.1.0, experimental) | Torso crop → Lab distance from the kit colour → Otsu mask → at most two side-by-side digit components → HOG features → `cv2.ml.KNearest` (k=9) with an 11th "not a digit" class. Trained at start-up (~1 s, fixed seed) on ~5,300 glyphs rendered with OpenCV's Hershey fonts plus rotation, shear, blur and threshold augmentation, and clutter (letters, blobs, strokes, half digits). A track gets a number only when ≥ 3 frames agree with ≥ 60% of the confidence-weighted vote. | Project code; OpenCV (Apache-2.0). No external weights or datasets. |

## Intended use
Visual, coverage-aware exploration of football clips that the user has the right to process: where visible players were active on screen, how much of a clip is usable, and how shots are structured.

## Out of scope
Mapping shirt numbers to names, face recognition, scouting or employment decisions, betting, real-world speed or distance, possession and passes, and any full-match statistic from highlights.

## Known limitations
- The default detector depends on visible grass. It returns nothing on close-ups, crowd shots, snow or unusual pitch colours, and those shots are excluded from spatial metrics. It merges players who overlap and can fire on advertising boards that sit inside the pitch hull.
- At 5 fps, tracks fragment when players cross or the camera moves quickly. IDs reset at every cut by design.
- Kit grouping abstains when the two kits have similar colours or players are small. Goalkeepers and referees are usually "unresolved".
- Replays, slow motion and graphics are only flagged heuristically (short shots after a cut).
- Pitch calibration is manual (four or more landmarks on one frame of a wide shot). Camera-motion tracking assumes the pitch is a plane seen by a rotating/zooming camera and that most tracked corners are on the pitch; crowds, big graphics or very fast whip pans can break it (frames are then marked lost and not projected). Close cameras that see few line markings drift more. Pitch positions use the bounding-box bottom centre, so a player's projected position is off by roughly their foot spread and any box error.
- The broadcast view's nearest-player zones and team-shape spans use only players currently in shot. They are not pitch control, and players off camera are unknown.
- Shirt numbers need digits roughly 10 px tall or more, so wide broadcast shots almost always return "too small". The reader has only seen Hershey-font digits; real kit fonts, outlined numbers, folds, motion blur and players facing the camera will lower recall, and two-digit numbers can lose a digit (a "1" next to another digit); a lone digit far off-centre in the torso crop is treated as unreadable for that reason. Boxes with an aspect ratio suggesting merged players are skipped. Numbers are linked across shots only within a resolved kit group; two tracks with the same number overlapping in one shot are flagged as a conflict.
- Evaluated only on synthetic footage so far. See EVALUATION.md.

## Reproducibility
`cv2.setRNGSeed(7)` is fixed for k-means, and detection and tracking are deterministic. Re-running the same clip with the same configuration yields identical metrics (covered by `test_rerun_gives_identical_metrics`). Every result carries `pipeline_version`, `schema_version`, model name and version, and all thresholds.
