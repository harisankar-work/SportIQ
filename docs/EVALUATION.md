# Evaluation

## Status

| Evaluation set | Status |
|---|---|
| Synthetic clip (OpenCV-rendered, with ground truth) | ✅ Automated: `scripts/evaluate_synthetic.py` → `docs/evaluation_synthetic.json` |
| Held-out **real** broadcast footage: detection | ❌ Not yet: needs licensed, labelled footage (see DATA_SOURCES.md) |
| Held-out real footage: tracking (HOTA/IDF1/MOTA) | ❌ Not yet: needs tracking ground truth (e.g. SoccerNet-Tracking, subject to its terms) |
| Real footage: shot boundaries, team colour, calibration | ❌ Not yet |

**The MVP release gate "detector and tracker evaluation on held-out footage" is NOT met yet.** The synthetic numbers below only check that the pipeline is wired correctly and guard against regressions. They do **not** show how SportIQ performs on real broadcast footage, where lighting, motion blur, crowding, camera zoom and graphics make detection much harder.

## Synthetic clip results (pipeline 0.1.0, 22 Dec 2026)

Clip: 24 s, 1280×720, 25 fps. Two wide shots with 19 people each (two kits plus a referee) and a 3 s close-up "replay" cutaway between them. Analysed at 5 fps with the default `opencv-pitch-blob` detector, confidence 0.35.

| Area | Metric | Value |
|---|---|---|
| Detection (IoU ≥ 0.5) | Precision / Recall / F1 | 0.976 / 0.932 / 0.954 |
| Tracking | MOTA / IDF1 | 0.871 / 0.735 |
| | ID switches · predicted tracks for 38 GT identities | 78 · 78 |
| | Mostly tracked / mostly lost | 35 / 0 |
| Shot boundaries (±0.5 s) | Precision / Recall / F1 | 1.0 / 1.0 / 1.0 |
| Team colour | Accuracy on assigned tracks · abstention rate | 0.986 · 2.8% |
| Coverage | Usable footage | 87.5% (close-up excluded) |
| Runtime | Wall time · per source minute | 10.4 s · 26 s/min (CPU reported as "Intel64 Family 6 Model 197", Windows 11, Python 3.12, single process) |

What the numbers mean:
- Tracks **fragment** when players cross: roughly two predicted tracks per ground-truth identity (IDF1 0.74). This is why the UI says "tracked appearances" rather than "players".
- The classical detector merges players who overlap, which accounts for most of the missed detections.
- All metrics are computed by the script from saved pipeline output. None are hand-entered.

## Methodology

- **Split by source.** Never split random frames of one clip between tuning and test; near-duplicate frames leak.
- **Detection:** per sampled frame, Hungarian matching of predicted and ground-truth boxes at IoU ≥ 0.5, then precision, recall and F1 at a declared confidence threshold. mAP is not reported because the default detector's scores are geometric heuristics, not calibrated probabilities.
- **Tracking:** CLEAR-MOT MOTA with ID switches, and IDF1 via a global one-to-one assignment of ground-truth identities to predicted tracks. These are only computed where tracking ground truth exists (here, synthetic). Mostly-tracked is ≥ 80% of frames matched; mostly-lost is < 20%.
- **Shot boundaries:** a predicted cut counts as a true positive if it falls within ±0.5 s of an unmatched true cut.
- **Team colour:** each track's true kit is the majority label of the ground-truth boxes matched to it. Accuracy counts only tracks assigned to a group; abstentions ("unresolved") are reported separately and never counted as predictions.
- **Calibration:** unit tests check homography reprojection, hold-out error rejection and degenerate inputs. No real-footage calibration study has been done yet.

## Next steps toward the release gate

1. Obtain licensed footage with labels (see DATA_SOURCES.md), split by match.
2. Add a SoccerNet-style loader to the evaluation script, and report detection by shot type and visibility condition.
3. Evaluate a licence-reviewed learned detector through `OnnxDetector` against the classical baseline.
4. Report HOTA with TrackEval (MIT) once tracking ground truth is available.
