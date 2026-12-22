# Evaluation

## Status

| Evaluation set | Status |
|---|---|
| Synthetic clip (OpenCV-rendered, with ground truth) | ✅ Automated: `scripts/evaluate_synthetic.py` → `docs/evaluation_synthetic.json` |
| Held-out **real** broadcast footage: detection | ❌ Not yet: needs licensed, labelled footage (see DATA_SOURCES.md) |
| Held-out real footage: tracking (HOTA/IDF1/MOTA) | ❌ Not yet: needs tracking ground truth (e.g. SoccerNet-Tracking, subject to its terms) |
| Real footage: shot boundaries, team colour, calibration | ❌ Not yet |
| Real footage: shirt numbers | ❌ Not yet: needs footage with per-track shirt-number labels |

**The MVP release gate "detector and tracker evaluation on held-out footage" is NOT met yet.** The synthetic numbers below only check that the pipeline is wired correctly and guard against regressions. They do **not** show how SportIQ performs on real broadcast footage, where lighting, motion blur, crowding, camera zoom and graphics make detection much harder.

## Synthetic clip results (pipeline 0.1.0, 22 Dec 2026)

Clip (generator v2.0): 40 s, 1280×720, 25 fps, 7 shots. A regulation pitch is rendered top-down and warped through a known camera homography, so pans and zooms are geometrically consistent and every player has a true pitch position. Two wide shots show two 11-player teams plus a referee while the camera pans (one shot with team A building an attack, one with team B pressing). Two closer shots show 8 numbered players each, with several numbers in both, and there are three "replay" cutaways. Analysed at 5 fps with the default `opencv-pitch-blob` detector, confidence 0.35. The run uses the generator's landmarks as pitch calibration, exactly as the demo button does. The closer shots are mostly grass, so the shot classifier labels them "wide".

| Area | Metric | Value |
|---|---|---|
| Detection (IoU ≥ 0.5) | Precision / Recall / F1 | 0.986 / 0.977 / 0.982 |
| Tracking | MOTA / IDF1 | 0.955 / 0.938 |
| | ID switches · predicted tracks for 60 GT identities | 22 · 94 |
| | Mostly tracked / mostly lost | 58 / 0 |
| Shot boundaries (±0.5 s) | Precision / Recall / F1 (6 cuts) | 1.0 / 1.0 / 1.0 |
| Team colour | Accuracy on assigned tracks · abstention rate | 1.0 · 14.3% |
| Shirt numbers | Precision of reported numbers · recall on readable players | 1.0 (14/14) · 0.875 (14/16) |
| | False reads on players too small to read · correct cross-shot links | 0 · 4 of 4 |
| Pitch projection | Median / 90th percentile / max error of projected footpoints | 0.68 m / 1.59 m / 2.53 m (2,603 observations, 4 calibrated shots, 0 lost camera frames) |
| Coverage | Usable footage | 82.5% (cutaways excluded) |
| Runtime | Wall time · per source minute | 45.6 s · 68 s/min, **including the broadcast-view render** (VP8 encoding is most of it). CPU reported as "Intel64 Family 6 Model 197", Windows 11, Python 3.12, single process. |

What the numbers mean:
- Tracks **fragment** when players cross: roughly two predicted tracks per ground-truth identity (IDF1 0.74). This is why the UI says "tracked appearances" rather than "players".
- The classical detector merges players who overlap, which accounts for most of the missed detections.
- **Shirt numbers flatter the reader.** The demo draws digits in an OpenCV Hershey font, the same font family the classifier is trained on, on plain shirts with no folds, blur or outlines. Real numbers vary in font, outline, sponsor placement and viewing angle, and are often turned away from the camera. Expect far lower recall on real highlights. The useful result here is that it abstained on every player too small to read and never linked two different players.
- **Shirt-number recall fell from 1.0 to 0.875** with this clip. The two missed players wear #11 in the closer shot, where the second "1" reaches the edge of the torso crop. The reader now treats a lone off-centre digit as unreadable rather than reporting "1". Abstaining here is the intended behaviour.
- **Pitch projection** is calibrated on one frame per shot and carried through the camera pan by optical flow. The generator supplies the landmarks, so this measures camera tracking plus footpoint error (box bottom centre against true foot position), not how accurately a person clicks. On real footage, expect larger errors from clicking, lens distortion, players' feet hidden by others, and camera shake.
- The wide shots here are easier than the previous clip (v1.1) for detection and tracking, because players are spread across a whole pitch and overlap less. Do not read the higher MOTA/IDF1 as an improvement in the tracker.
- All metrics are computed by the script from saved pipeline output. None are hand-entered.

## Methodology

- **Split by source.** Never split random frames of one clip between tuning and test; near-duplicate frames leak.
- **Detection:** per sampled frame, Hungarian matching of predicted and ground-truth boxes at IoU ≥ 0.5, then precision, recall and F1 at a declared confidence threshold. mAP is not reported because the default detector's scores are geometric heuristics, not calibrated probabilities.
- **Tracking:** CLEAR-MOT MOTA with ID switches, and IDF1 via a global one-to-one assignment of ground-truth identities to predicted tracks. These are only computed where tracking ground truth exists (here, synthetic). Mostly-tracked is ≥ 80% of frames matched; mostly-lost is < 20%.
- **Shot boundaries:** a predicted cut counts as a true positive if it falls within ±0.5 s of an unmatched true cut.
- **Team colour:** each track's true kit is the majority label of the ground-truth boxes matched to it. Accuracy counts only tracks assigned to a group; abstentions ("unresolved") are reported separately and never counted as predictions.
- **Shirt numbers:** each stable track is matched to the ground-truth identity it overlaps in most frames. Precision counts reported numbers that equal that identity's shirt. Recall counts tracks whose identity is at least 80 px tall (digits ≥ ~10 px). Cross-shot links are correct when every track in a group matches one real shirt of one team.
- **Calibration and camera motion:** unit tests check homography reprojection, hold-out error rejection, degenerate inputs, recovery of a known pan, "lost" detection on non-pitch frames, and that frames beyond a lost step are not projected. The synthetic report matches each predicted observation to the ground-truth box with the highest IoU (≥ 0.5) and measures the distance between its projected footpoint and the true pitch position. No real-footage calibration study has been done yet.

## Next steps toward the release gate

1. Obtain licensed footage with labels (see DATA_SOURCES.md), split by match.
2. Add a SoccerNet-style loader to the evaluation script, and report detection by shot type and visibility condition.
3. Evaluate a licence-reviewed learned detector through `OnnxDetector` against the classical baseline.
4. Report HOTA with TrackEval (MIT) once tracking ground truth is available.
