# SportIQ — Claude Code Build Handoff
**Version:** 1.0  
**Prepared:** 22 December 2026  
**Status:** Product/technical specification for implementation  
**Working name:** SportIQ (rename only if a better brand is selected)

---

## 0. Executive brief

Build **SportIQ**, a web application that turns football match footage and highlights into an understandable visual analytics report.

The core user journey is:

1. Paste a YouTube URL or upload a local video.
2. SportIQ validates the input and shows the video preview.
3. The user starts an analysis.
4. The system detects and tracks visible players, segments camera shots, identifies usable wide-pitch views, and calculates only metrics supported by the footage.
5. The user receives an interactive report with annotated video, player movement trails, team activity maps, event markers, and a clear quality/coverage report.

**Important product truth:** a YouTube URL can be accepted, validated, previewed through the official YouTube embed, and used to retrieve permitted metadata. It must NOT be downloaded, scraped, extracted with `yt-dlp`, reverse-engineered, or converted into frames through unofficial endpoints. YouTube's developer policies prohibit downloading/importing/caching audiovisual content without prior written approval. The YouTube IFrame Player API is for embedding/controlling playback, not providing a downloadable video file. See the policy and player documentation in §17.

Therefore, implement two separate input paths:

- **YouTube link mode:** paste URL → validate video ID → optional official metadata lookup → embed video → explain that automated CV analysis requires a video file/source the user is authorised to process.
- **Video analysis mode:** upload a local MP4/MOV file (or later, provide an authorised direct media source) → run the CV pipeline.

Do not market the MVP as “paste any YouTube link and automatically analyse it.” That is not a compliant or technically supported assumption.

### Product positioning

“Understand the game behind the highlights.”

The product should feel fun and accessible to a football fan, while showing enough analytical depth to be credible to a product, business analytics, or computer vision reviewer.

### Portfolio value

SportIQ should demonstrate:
- OpenCV and practical computer vision.
- Object detection and multi-object tracking.
- Video preprocessing and camera-shot segmentation.
- Spatial mapping and data visualisation.
- Analytical metric design and uncertainty communication.
- A polished product experience, not merely a model demo.

It should complement (not duplicate) existing portfolio work in feedback intelligence, optimisation, image effects, and consumer research.

---

## 1. Product principles and non-goals

### Principles

1. **Evidence before impressive numbers.** Never invent player statistics or display estimates as ground truth.
2. **Graceful degradation.** If a clip has no usable wide shot, show what can be measured and explain what cannot.
3. **Shot-aware tracking.** Track IDs are local to a continuous camera shot. Do not imply that track 7 in one shot is the same real player as track 7 after a cut.
4. **Human-readable outputs.** A football fan should understand the dashboard without knowing computer vision.
5. **Reproducible analysis.** Same input + same pipeline version/configuration should produce reproducible results within expected model/runtime variation.
6. **Privacy by default.** No face recognition, biometric identification, or persistent identification of people.
7. **Rights-aware input.** Only analyse files/sources the user has rights or permission to process.
8. **Honest scope.** Highlights are incomplete samples of a match. Do not claim full-match statistics from highlights.

### MVP non-goals

Do NOT attempt in the first release:
- Exact player identity recognition or shirt-number OCR.
- Reliable possession percentage across arbitrary broadcast footage.
- Reliable ball tracking for every frame.
- Full tactical formation reconstruction from every camera angle.
- Player speed in km/h without a calibrated field plane and frame-rate/geometry validation.
- Injury prediction, player fitness, scouting grades, or performance rankings.
- Face recognition or biometric matching.
- Downloading/extracting YouTube video streams.
- Live match analysis or real-time streaming.
- Betting, gambling, or predictive match outcomes.

---

## 2. Scope and release plan

### MVP — must ship

- Responsive landing page and analysis workspace.
- YouTube URL parser, validation, and official embed preview.
- Local video upload with file validation and progress.
- Analysis job creation, progress state, retry/error handling.
- Video decoding and metadata extraction with FFmpeg/OpenCV.
- Shot-boundary detection.
- Person/player detection on sampled frames.
- Multi-object tracking within each shot.
- Track confidence and quality flags.
- Team-colour grouping as an optional, reviewable estimate.
- Image-space player activity maps.
- Pitch-space heatmaps only for shots with successful pitch calibration.
- Annotated video export or annotated preview clips.
- Analytics dashboard with coverage and limitations.
- Demo mode with a rights-cleared sample video.
- Tests, documentation, and a repeatable evaluation report.

### Release 1.1 — after MVP is stable

- User-assisted team-colour selection (done: Amendment 14, picking the kits by hand).
- Manual pitch-corner calibration for selected wide shots.
- Shot-by-shot review and correction (done: Amendment 15; moving, splitting or joining cuts is not included).
- Timeline event markers (shot, goal, corner, free kick) only where a validated detector exists; otherwise user-labelled/manual markers (done as manual markers: Amendment 16).
- CSV export of per-track observations and aggregate metrics.
- PDF report export.
- Compare two uploaded clips (done: Amendment 17).

### Later / research features

- Ball detection and tracking.
- Shot/goal event classification.
- Pass and possession estimation.
- Player role/formation estimates.
- Jersey-number recognition.
- Cross-camera player re-identification.
- More advanced camera-motion compensation.
- Official data-provider integrations, subject to licensing and terms.

---

## 3. User stories

### Primary user: football fan

- As a user, I can paste a YouTube link and see a valid preview so I know the app recognises the match.
- As a user, I can upload a video I am authorised to analyse.
- As a user, I can see analysis progress without the page freezing.
- As a user, I can view player detections overlaid on the footage.
- As a user, I can understand where players were most visible/active in the analysed footage.
- As a user, I can see which parts of the clip were excluded and why.
- As a user, I can download a report of supported metrics.

### Secondary user: analyst/recruiter/reviewer

- As a reviewer, I can inspect the pipeline version, model, thresholds, and evaluation methodology.
- As a reviewer, I can distinguish measured values, estimates, and unavailable metrics.
- As a reviewer, I can see evaluation results on held-out labelled footage.
- As a reviewer, I can reproduce a demo analysis.

---

## 4. Input handling and YouTube behaviour

### Supported input types

**A. YouTube URL**
- Accept `youtube.com/watch?v=...`, `youtu.be/...`, `youtube.com/shorts/...`, and supported embed URLs.
- Parse only the video ID; reject malformed or non-YouTube domains.
- Use the official IFrame Player embed for playback.
- Optionally use YouTube Data API v3 for permitted public metadata (title, channel, duration, thumbnail) when a configured API key exists.
- Do not scrape HTML or call undocumented endpoints.
- Do not use `yt-dlp`, `youtube-dl`, `pytube`, browser cookies, signature deciphering, proxy extraction, or hidden media URLs.
- Do not capture frames from the embedded player or use browser screen capture as a workaround.
- Display a clear notice: “YouTube preview is available. To run computer-vision analysis, upload a copy you are authorised to process or provide an authorised direct video source.”
- Keep the official YouTube player visible when displaying YouTube content. Follow current branding, playback, and API requirements.

**B. Local file upload**
- MVP supports MP4 and MOV; optionally WebM if FFmpeg build supports it.
- Validate actual file signature/container, not only extension.
- Suggested limits: 500 MB and 20 minutes for local development/demo; make configurable.
- Reject corrupted files, unsupported codecs, zero-duration files, and files with no video stream.
- Show duration, dimensions, frame rate, and file size before analysis.
- Ask user to confirm they have permission to process the video.
- Do not persist original video longer than necessary. Provide delete controls and a documented retention policy.

**C. Authorised direct video source (future)**
- Only implement if the source owner/provider explicitly permits download or frame processing.
- Use a provider-specific adapter with explicit permission/configuration.
- Never treat a YouTube watch URL as a direct video source.

### URL parsing acceptance criteria

- Accept standard watch, short, shorts, and embed URL forms.
- Reject lookalike domains such as `youtube.com.evil.example`.
- Reject unsupported live streams and playlists in MVP with a clear message.
- Preserve timestamp query parameters only for preview start time; they do not grant access to video frames.
- Sanitize URL and never execute user-supplied HTML.
- Do not store API keys in client-side code.

---

## 5. Technical architecture

### Recommended stack

**Frontend**
- Next.js (App Router) + TypeScript.
- React.
- Tailwind CSS.
- shadcn/ui or an equivalent accessible component system.
- Recharts for simple analytics charts.
- Canvas/SVG overlay for bounding boxes and trails.
- Official YouTube IFrame Player API for YouTube preview only.

**Backend**
- Python 3.11+.
- FastAPI.
- Pydantic schemas.
- OpenCV (`opencv-python-headless`) for decoding, image processing, geometry, and visual overlays.
- FFmpeg/ffprobe for media inspection and transcoding.
- PyTorch for inference.
- Detector abstraction so models can be swapped.
- ByteTrack or another clearly licensed multi-object tracker.
- NumPy, pandas, SciPy, scikit-learn.
- Celery/RQ or a simple process worker for background jobs. For the first local MVP, a persistent worker process is acceptable; do not run long video inference inside a short-lived web request.

**Storage**
- Local filesystem for MVP video and generated artefacts.
- SQLite for local development job metadata.
- Design repository interfaces so PostgreSQL and object storage can be added later.
- Do not add paid cloud services as a requirement.

**Deployment**
- Frontend may be deployed to Vercel.
- CV processing should run in a Python worker/container, not in a Vercel Edge Function.
- Keep the processing service deployable separately (Docker).
- Provide local one-command development using Docker Compose or documented terminal commands.
- Do not promise free production-scale GPU inference. CPU mode must work for the demo, with documented runtime trade-offs.

### Architecture diagram

```text
Browser
  |
  |-- YouTube URL -----------------> URL parser + official metadata/embed
  |                                  (preview only; no video extraction)
  |
  |-- Local authorised video -----> Upload API
                                     |
                                     v
                               Media validation
                                     |
                                     v
                               Analysis job queue
                                     |
                                     v
                         Python CV processing worker
                         - ffprobe / FFmpeg
                         - shot segmentation
                         - frame sampling
                         - player detector
                         - multi-object tracker
                         - team-colour grouping
                         - pitch calibration (optional)
                         - metric aggregation
                         - annotated video generation
                                     |
                                     v
                             Results + artefacts
                                     |
                                     v
                           Analytics dashboard
```

### Suggested repository structure

```text
sportiq/
├── apps/
│   └── web/
│       ├── app/
│       │   ├── page.tsx
│       │   ├── analyse/page.tsx
│       │   ├── analysis/[analysisId]/page.tsx
│       │   └── api/                 # thin proxy routes only if needed
│       ├── components/
│       │   ├── upload/
│       │   ├── youtube/
│       │   ├── analysis/
│       │   ├── charts/
│       │   └── video/
│       ├── lib/
│       └── tests/
├── services/
│   └── cv/
│       ├── app/
│       │   ├── main.py
│       │   ├── api/
│       │   ├── schemas/
│       │   ├── jobs/
│       │   ├── pipeline/
│       │   │   ├── media.py
│       │   │   ├── sampling.py
│       │   │   ├── shot_detection.py
│       │   │   ├── detection.py
│       │   │   ├── tracking.py
│       │   │   ├── team_clustering.py
│       │   │   ├── pitch_calibration.py
│       │   │   ├── metrics.py
│       │   │   └── annotation.py
│       │   ├── models/
│       │   ├── storage/
│       │   └── config.py
│       ├── tests/
│       ├── Dockerfile
│       └── requirements.txt
├── data/
│   ├── samples/                     # only redistributable/authorised samples
│   ├── annotations/
│   └── README.md
├── docs/
│   ├── PRODUCT_SPEC.md
│   ├── MODEL_CARD.md
│   ├── EVALUATION.md
│   ├── DATA_SOURCES.md
│   └── PRIVACY_AND_RIGHTS.md
├── scripts/
│   ├── evaluate_detector.py
│   ├── evaluate_tracking.py
│   ├── run_demo.py
│   └── generate_sample_report.py
├── docker-compose.yml
├── .env.example
├── README.md
└── CLAUDE.md
```

Claude Code may adapt the exact tree if it documents the reason. Keep frontend and Python CV service clearly separated.

---

## 6. Computer vision pipeline

### Pipeline overview

1. **Media inspection**
   - Use ffprobe to inspect duration, frame rate, width, height, codecs, and stream count.
   - Decode with OpenCV/FFmpeg.
   - Handle variable frame rate explicitly.
   - Normalise timestamps to seconds using source presentation timestamps where possible.
   - Create a low-resolution analysis proxy if needed; retain original only according to retention settings.

2. **Frame sampling**
   - Start at 5 FPS for player detection; make configurable.
   - Tracking can interpolate between sampled frames only when justified; do not claim per-frame precision if detections are sparse.
   - Preserve original timestamps.
   - Add a higher-frequency mode for short event clips if performance permits.

3. **Shot-boundary detection**
   - Use frame-to-frame colour histogram distance and/or perceptual difference.
   - Detect hard cuts first.
   - Add a debounce/minimum-shot-duration rule to prevent noisy micro-shots.
   - Mark possible replay/slow-motion sections as uncertain; do not assume every cut means a new phase of play.
   - Reset tracking at a confirmed camera cut.
   - Record shot start/end timestamps and quality flags.

4. **Player/person detection**
   - Start with a pretrained person detector.
   - Filter detections by class and confidence.
   - Apply non-maximum suppression as appropriate.
   - Ignore tiny detections below a configurable pixel-area threshold.
   - Keep raw detections for debugging.
   - Model must be replaceable through an interface (`Detector.predict(frame)`).
   - Review model code and weight licences before distribution. Do not assume model code, weights, and training data share the same licence.

5. **Multi-object tracking**
   - Use ByteTrack or another tracker with documented licence.
   - Run per shot, not across camera cuts.
   - Store track ID, frame timestamp, bounding box, detection confidence, and tracker confidence where available.
   - Do not call track IDs player identities.
   - Flag fragmented tracks, short tracks, and occlusion-heavy tracks.

6. **Team-colour grouping**
   - Crop upper-body/torso region from each person box, avoiding pitch/background.
   - Convert crop to HSV or Lab.
   - Mask low-saturation/very dark pixels if appropriate.
   - Build robust colour features over several frames per track.
   - Cluster into two dominant outfield colour groups only when separation is clear.
   - Allow manual correction/selection in a later release.
   - If kits overlap in colour or image quality is poor, label teams “unresolved”; never force a confident assignment.
   - Referees/goalkeepers may be separate or unknown; do not assume only two clothing clusters.

7. **Pitch mapping (optional in MVP, high-value in R1.1)**
   - Only run on wide shots where enough pitch markings/corners are visible.
   - Provide manual calibration: user marks four or more known pitch points; map them to a standard 105m × 68m pitch coordinate system (configurable).
   - Compute a homography using OpenCV.
   - Validate reprojection error and reject unstable calibration.
   - Transform player footpoint (bottom-centre of bounding box) to pitch coordinates.
   - Do not infer pitch-space positions from arbitrary close-ups.
   - If calibration fails, use image-space zones and label the result accordingly.
   - A single homography may not remain valid through camera movement/zoom; recalibrate per shot or use a robust camera-motion method later.

8. **Metric aggregation**
   - Aggregate only within valid shots and only over observed frames.
   - Separate `observed_duration_seconds` from full clip duration.
   - Use track confidence and coverage thresholds.
   - Do not convert bounding-box movement into real-world speed unless calibration and camera-motion compensation are validated.
   - Do not calculate match possession from highlight clips.

9. **Annotation**
   - Draw bounding boxes, shot-local track IDs, optional team colours, and timestamp.
   - Use clear legends and confidence/quality indicators.
   - Never label an unknown track as a named player.
   - Export a short annotated preview and optionally a full annotated clip if runtime allows.

### OpenCV components that must be genuinely used

OpenCV must be central, not just imported:
- Video decoding and frame processing.
- Histogram-based shot-boundary signals.
- HSV/Lab colour feature extraction.
- Homography and perspective transforms.
- Bounding-box drawing and overlays.
- Heatmap accumulation and Gaussian blur.
- Image resizing, cropping, and frame sampling.
- Optional optical flow for camera-motion diagnostics.

---

## 7. Analytics definitions

### MVP metrics

**Clip coverage**
- `analysed_seconds`: duration represented by processed frames.
- `usable_shot_seconds`: duration in shots where detections pass quality criteria.
- `coverage_ratio = usable_shot_seconds / clip_duration`.
- Display as “usable footage coverage”, not match coverage.

**Player appearances**
- Count of distinct shot-local tracks.
- Label as “tracked appearances”, not “players in the match”.
- Show track duration and number of observed frames.

**Player activity map**
- Accumulate footpoint positions for each track or team.
- For image-space maps, normalise positions to the shot frame and clearly label as “screen-space activity”.
- For pitch-space maps, only show if homography passes quality checks.
- Normalise heatmap by observation time to avoid over-representing long shots.
- Do not interpret as complete player positioning across the match.

**Movement trail**
- Connect consecutive valid track positions within a shot.
- Break trail at cuts, long gaps, or low-confidence detections.
- Label as observed movement path, not exact physical path.

**Team activity comparison**
- Compare detected appearances/activity only for confidently assigned team-colour clusters.
- Include unresolved observations in a separate category.
- Do not infer team names from kit colours.

**Shot timeline**
- Show shot boundaries and usable/unusable sections.
- Optional manually confirmed event labels.
- Automated event classification is not an MVP promise.

### Metrics explicitly excluded from MVP

- Possession percentage.
- Accurate pass count.
- Player distance in metres.
- Top speed.
- Player ratings.
- Expected goals (xG).
- Tactical formation.
- Accurate shot count across arbitrary highlights.

These can be explored later only with a suitable dataset, validated model, and explicit confidence/limitations.

---

## 8. User interface and experience

### Visual direction

- Modern sports broadcast feel; dark navy/charcoal background with restrained lime or pitch-green accent.
- High contrast and legible typography.
- Avoid cluttered “AI dashboard” styling.
- Use football pitch visuals only when spatial calibration supports them.
- Responsive for mobile and desktop.
- Keep accessibility: keyboard navigation, visible focus, reduced motion, labels, colour contrast.

### Page 1 — Landing

Headline: **“See the game behind the highlights.”**

Subheading: “Turn football footage into player movement maps, visual breakdowns and match insights.”

Primary input:
- YouTube URL field.
- “Preview video” action.
- Secondary “Upload a video” action.
- Small rights/analysis note near the input.

Show a demo analysis with a rights-cleared sample clip.

### Page 2 — Video preview / setup

For YouTube:
- Embedded official player.
- Video title/channel/duration if official metadata is available.
- Clear “Preview only” status.
- CTA: “Upload an authorised video file to analyse.”

For local upload:
- Drag-and-drop zone.
- File type/size validation.
- Video preview.
- Metadata summary.
- Permission confirmation checkbox.
- “Start analysis” button.

### Page 3 — Processing state

Show stages:
1. Inspecting video.
2. Detecting camera cuts.
3. Detecting players.
4. Tracking movement.
5. Building visual report.

Show progress from actual worker events; do not fake percentage progress. If exact percentage is unavailable, use stage-based progress.

Allow cancel/retry. Handle refresh/reconnect.

### Page 4 — Results dashboard

Top summary cards:
- Clip duration.
- Usable footage coverage.
- Tracked appearances.
- Usable wide-shot duration.

Main sections:
- Annotated video player.
- Shot timeline with usable/limited segments.
- Team activity map (only if assignment is reliable).
- Player appearance cards (shot-local tracks).
- Movement trails.
- Quality and limitations panel.
- Export options.

Every metric needs:
- A short plain-language definition.
- A tooltip describing its calculation.
- A quality/coverage indicator.
- “Not available” state rather than fabricated zero.

### Quality labels

Use plain labels:
- **Good coverage:** enough clear observations for the displayed metric.
- **Limited coverage:** partial or noisy observations; interpret cautiously.
- **Unavailable:** required visual evidence is missing.

Avoid claiming “95% accurate” unless a formal evaluation supports the claim.

---

## 9. API contract

Use versioned endpoints.

### YouTube preview

`POST /api/v1/youtube/resolve`

Request:
```json
{ "url": "https://www.youtube.com/watch?v=VIDEO_ID" }
```

Response:
```json
{
  "valid": true,
  "video_id": "VIDEO_ID",
  "embed_url": "https://www.youtube.com/embed/VIDEO_ID",
  "metadata": {
    "title": null,
    "channel_title": null,
    "duration_seconds": null,
    "thumbnail_url": null
  },
  "analysis_mode": "preview_only",
  "message": "Upload an authorised video file to run computer-vision analysis."
}
```

Metadata fields may be null if no official API configuration is available. Never scrape the page for metadata.

### Upload

`POST /api/v1/videos`

- Multipart file upload.
- Return `video_id`, metadata, and validation status.
- Enforce size and duration limits server-side.
- Use generated opaque IDs; do not expose filesystem paths.

### Start analysis

`POST /api/v1/analyses`

Request:
```json
{
  "video_id": "opaque-video-id",
  "config": {
    "sample_fps": 5,
    "detector_confidence": 0.35,
    "enable_team_clustering": true,
    "enable_pitch_calibration": false
  }
}
```

Response:
```json
{
  "analysis_id": "opaque-analysis-id",
  "status": "queued"
}
```

### Job status

`GET /api/v1/analyses/{analysis_id}`

Response:
```json
{
  "analysis_id": "opaque-analysis-id",
  "status": "processing",
  "stage": "tracking",
  "progress_percent": null,
  "message": "Tracking detected people within each camera shot."
}
```

Only return `progress_percent` if the worker can calculate it honestly.

### Results

`GET /api/v1/analyses/{analysis_id}/results`

Return a versioned JSON result conforming to the schema in §10.

### Cancel

`POST /api/v1/analyses/{analysis_id}/cancel`

### Delete

`DELETE /api/v1/videos/{video_id}`

Delete original file, derived files, and dependent results unless retention settings explicitly say otherwise.

`DELETE /api/v1/analyses/{analysis_id}` (Amendment 8)

Delete one finished analysis and its derived files; the video and its other analyses stay, so old runs can be removed after a re-run. Refused (409) while the analysis is queued or running.

---

## 10. Result data model

Keep raw observations and aggregated metrics separate.

Example:

```json
{
  "schema_version": "1.0",
  "pipeline_version": "0.1.0",
  "source": {
    "type": "uploaded_file",
    "filename": "demo_match.mp4",
    "duration_seconds": 180.2,
    "width": 1920,
    "height": 1080,
    "fps": 25.0
  },
  "analysis": {
    "status": "completed_with_limitations",
    "sample_fps": 5,
    "model_name": "configured-detector",
    "model_version": "configured-version",
    "started_at": "ISO-8601",
    "completed_at": "ISO-8601"
  },
  "coverage": {
    "analysed_seconds": 170.0,
    "usable_shot_seconds": 92.0,
    "coverage_ratio": 0.51
  },
  "shots": [
    {
      "shot_id": "shot_001",
      "start_seconds": 0.0,
      "end_seconds": 12.4,
      "shot_type": "wide_or_unknown",
      "tracking_reset": true,
      "quality": "good",
      "pitch_calibration": {
        "status": "not_attempted",
        "reprojection_error": null
      }
    }
  ],
  "tracks": [
    {
      "track_id": "shot_001_track_03",
      "shot_id": "shot_001",
      "team_cluster": "team_a",
      "team_confidence": 0.72,
      "observed_duration_seconds": 4.8,
      "observed_frames": 24,
      "mean_detection_confidence": 0.81,
      "observations": [
        {
          "timestamp_seconds": 1.2,
          "bbox_xyxy": [100, 120, 160, 330],
          "footpoint_image_xy": [130, 330],
          "pitch_xy_m": null,
          "confidence": 0.84
        }
      ]
    }
  ],
  "metrics": {
    "tracked_appearances": 18,
    "team_activity": null,
    "possession_percentage": {
      "value": null,
      "status": "not_supported_by_highlights"
    }
  },
  "limitations": [
    "Track IDs are local to camera shots and do not identify real players.",
    "Only 51% of the clip duration met the usable-footage criteria."
  ],
  "artifacts": {
    "annotated_preview_url": "/api/v1/artifacts/opaque-id",
    "heatmap_urls": []
  }
}
```

This is a schema illustration, not sample performance data. Never use these numbers as a benchmark or default result.

---

## 11. Data sources and evaluation

### Candidate datasets

Use datasets only after checking their current access terms, licence, permitted use, and redistribution rules.

- **SoccerNet:** https://www.soccer-net.org/ — football video understanding benchmarks and annotations. Check the terms for each task/dataset before downloading or publishing samples.
- **Metrica Sports sample data:** https://github.com/metrica-sports/sample-data — useful sample tracking data for understanding pitch coordinates and validating spatial visualisation; verify what video and tracking files are included.
- **Roboflow Universe:** https://universe.roboflow.com/ — search for football player/ball detection datasets. Check each dataset's licence and annotation quality independently.
- **StatsBomb Open Data:** https://github.com/statsbomb/open-data — event data, not a substitute for video frame annotations. Useful later for event-data visualisation only when the match/video correspondence and terms permit.

Do not assume all datasets are fully open or redistributable. Keep a `DATA_SOURCES.md` with source URL, retrieval date, licence/terms, permitted use, fields, and known limitations.

### Evaluation design

Create separate held-out evaluation sets for:
- Player detection.
- Tracking.
- Shot-boundary detection.
- Team-colour assignment.
- Pitch calibration.

Avoid random frame splits from the same clip across train/test because near-duplicate frames cause leakage. Split by match/video source.

### Detection metrics

Report:
- Precision.
- Recall.
- F1 at a declared confidence threshold.
- mAP@0.5 and/or mAP@0.5:0.95 if the annotation format and evaluator support it.
- Per-class results where relevant.
- Results by shot type/visibility conditions.

### Tracking metrics

Use a recognised tracking evaluator where annotations support it:
- HOTA.
- IDF1.
- MOTA.
- ID switches.
- Mostly tracked / mostly lost tracks.

Do not calculate tracking metrics from detection-only labels.

### Shot detection metrics

- Precision/recall/F1 for cut detection within a declared temporal tolerance.
- False cuts per minute.
- Missed cuts.
- Include examples of hard cuts, replays, fades, and camera movement.

### Team-colour evaluation

- Label a sample of visible player crops.
- Report accuracy/F1 only on labelled crops with a clear team label.
- Report abstention/unresolved rate separately.
- Do not count unknown/ambiguous as a forced prediction.

### Calibration evaluation

- Report reprojection error in image pixels or mapped pitch units.
- Validate on known pitch points not used to fit the homography.
- Reject calibration if error exceeds a documented threshold.
- Evaluate across several camera views, not just one static example.

### Product-level quality

Report:
- Percentage of clip duration usable.
- Percentage of detections that produce stable tracks.
- Median processing time per minute of source video on stated hardware.
- Failure categories and representative examples.
- Runtime and memory consumption.

All reported performance figures must come from scripts and saved evaluation artefacts. No invented accuracy claims.

---

## 12. Test plan and acceptance criteria

### Unit tests

- YouTube URL parser accepts supported URL forms and rejects malicious/lookalike domains.
- Media validator checks actual file/container and size/duration.
- Timestamp conversion is correct for constant and variable frame rate files.
- Shot segmentation respects minimum shot duration and debounce.
- Tracker resets at shot boundaries.
- Bounding-box/footpoint coordinate calculations are correct.
- Team clustering can return “unknown”.
- Homography maps calibration points within tolerance and rejects degenerate input.
- Heatmap normalisation is stable.
- Metrics return null/unavailable when coverage is insufficient.
- Delete endpoint removes all associated artefacts.

### Integration tests

- Upload → job creation → processing → result retrieval.
- Worker failure → job marked failed with useful message.
- Cancel job → processing stops safely.
- Refresh browser during processing → status reconnects.
- Re-run same clip/config → stable result schema and comparable metrics.
- YouTube URL → embed preview works; no video extraction is attempted.
- Unsupported video → useful error message.

### Browser tests

- Landing page responsive.
- YouTube URL form and embed.
- Upload drag/drop and file picker.
- Processing status and error state.
- Results dashboard with good/limited/unavailable states.
- Keyboard and screen-reader labels.
- Mobile layout at 320px and 390px widths.
- No broken charts when metrics are null.

### MVP release gates

Do not call MVP complete until:
- All core paths pass automated tests.
- At least one redistributable/authorised demo video is included or clearly documented.
- Detector and tracker evaluation reports are generated on held-out footage.
- A YouTube URL never triggers media download or extraction.
- Every displayed metric has a documented definition.
- Results clearly disclose clip coverage and limitations.
- No secrets/API keys are committed.
- README setup works on a clean machine.

---

## 13. Performance and hardware

Target a developer-friendly CPU-first MVP. Do not require a GPU.

- Use FFmpeg to create analysis proxies when source resolution is unnecessarily large.
- Sample frames rather than infer on every source frame.
- Batch detector inference where memory allows.
- Use configurable frame sampling and image size.
- Cache derived frames/observations per analysis job, not across users without a clear retention/rights policy.
- Stream job progress from worker state (polling is acceptable initially).
- Add cancellation and cleanup.
- Document runtime on a known CPU machine.
- Avoid making latency promises until measured.

Potential config:
```env
SPORTIQ_MAX_UPLOAD_MB=500
SPORTIQ_MAX_DURATION_SECONDS=1200
SPORTIQ_SAMPLE_FPS=5
SPORTIQ_DETECTOR_CONFIDENCE=0.35
SPORTIQ_ANALYSIS_WIDTH=1280
SPORTIQ_KEEP_ORIGINAL_HOURS=24
SPORTIQ_KEEP_RESULTS_DAYS=7
YOUTUBE_DATA_API_KEY=
DATABASE_URL=sqlite:///./sportiq.db
```

Use environment-specific config and validate it at startup. Do not put secrets in `NEXT_PUBLIC_*` variables.

---

## 14. Security, privacy, and content rights

- Treat all uploaded media as untrusted input.
- Validate file type, size, duration, codecs, and decoded frame dimensions.
- Run FFmpeg in a constrained worker/container; do not interpolate user strings into shell commands.
- Generate opaque filenames; never use the original filename as a filesystem path.
- Prevent path traversal and arbitrary URL fetching (SSRF).
- Restrict remote URL fetching to a future allow-listed provider adapter; do not build a generic URL downloader.
- Do not execute embedded subtitles, scripts, or metadata.
- Set upload quotas and rate limits.
- Keep API keys server-side.
- Delete original files and derivatives according to retention settings.
- Provide user delete controls.
- Avoid facial recognition, identity inference, and persistent re-identification.
- Do not score workers/players as people; this is a clip-analysis tool, not a surveillance or employment decision system.
- For YouTube API usage, link YouTube Terms and Google Privacy Policy and maintain a privacy policy describing API data usage as required by current policies.
- Use only footage the user has rights or permission to process. A public YouTube video is not automatically permission to download or transform it.

---

## 15. Environment setup and developer commands

The exact package manager can be chosen by Claude Code, but pin dependencies and provide lockfiles.

Expected local workflow:

```bash
# 1. Install dependencies
# frontend
cd apps/web
npm install

# Python CV service
cd ../../services/cv
python -m venv .venv
# activate the virtual environment for your OS
pip install -r requirements.txt

# 2. Start local services (or use Docker Compose)
# terminal 1
uvicorn app.main:app --reload --port 8000

# terminal 2
cd apps/web
npm run dev
```

Provide:
- `.env.example`
- `README.md` with Windows PowerShell and macOS/Linux instructions.
- `docker-compose.yml` if it makes local setup more reliable.
- Health endpoints for frontend/backend/worker.
- A script that runs a complete demo analysis.

---

## 16. Claude Code implementation instructions

### Working rules

Claude Code must:
- Inspect the repository before changing anything.
- If the repository already contains code, understand its stack and preserve working conventions.
- Create a short implementation plan before coding.
- Implement in small vertical slices.
- Run tests after each slice.
- Avoid adding unnecessary dependencies.
- Check licences before adding models, weights, datasets, or copied code.
- Never add YouTube downloading/extraction tools.
- Never invent analytics when model output is absent.
- Never claim tests passed unless actually run.
- Keep docs updated.
- Ask before destructive changes or paid service integrations.
- Do not commit secrets, datasets with unclear licences, or large model weights.

### Phase 0 — repository discovery

1. Inspect all files, package manifests, README, git status, and existing tests.
2. Summarise existing architecture and any reusable components.
3. Propose the smallest safe implementation plan.
4. Create/update `CLAUDE.md` with project rules.
5. Do not overwrite existing files blindly.

### Phase 1 — app shell and compliant input flow

Build:
- Landing page.
- YouTube URL parser and validation.
- Official embed preview.
- Upload flow and permission confirmation.
- Backend health endpoint.
- Upload validation and metadata extraction.
- Clear distinction between preview-only YouTube links and analysable uploaded files.

Acceptance:
- YouTube links preview correctly but never trigger a download.
- Local video uploads validate and show metadata.
- Invalid input produces useful errors.

### Phase 2 — asynchronous analysis skeleton

Build:
- Analysis job model and lifecycle.
- Background worker.
- Status endpoint.
- Cancellation and retry.
- Local artefact storage.
- Frontend processing state.

Acceptance:
- Job survives page refresh.
- Worker failure is visible.
- No long-running CV process blocks the API request.

### Phase 3 — CV baseline

Build:
- Video frame sampling.
- Shot segmentation.
- Person detection.
- Shot-local tracking.
- Annotated preview.
- Raw observations saved in result schema.

Acceptance:
- Test on a short, rights-cleared football clip.
- Tracking resets on cuts.
- IDs are explicitly shot-local.
- Detector/tracker metrics are reported on held-out labelled data.

### Phase 4 — analytics

Build:
- Coverage calculation.
- Tracked appearances.
- Screen-space activity maps.
- Team-colour clustering with unknown/abstain option.
- Optional pitch calibration behind a feature flag.
- Quality/limitations panel.

Acceptance:
- Dashboard displays unavailable states correctly.
- No unsupported possession, speed, pass, or player-rating metrics.

### Phase 5 — product polish

Build:
- Annotated video viewer.
- Shot timeline.
- Heatmaps.
- Export.
- Responsive design.
- Accessibility.
- Demo mode.
- README, model card, evaluation, and privacy docs.

Acceptance:
- End-to-end browser tests pass.
- Demo can be reproduced from a clean setup.
- All product claims match measured capabilities.

### Phase 6 — independent QA and release

Run:
- Unit/integration/browser test suites.
- Security checks for uploads and remote URL handling.
- Responsive sweep.
- Performance benchmark.
- Dataset/licence audit.
- Manual review of a variety of clips: wide shot, close-up, replay, crowd, low resolution, heavy occlusion, camera pan, and fast cut.

Publish a release report with:
- What works.
- What does not work.
- Evaluation results and test set.
- Known limitations.
- Runtime/hardware.
- Exact model and dependency versions.

---

## 17. Official references

### YouTube

- YouTube API Services Developer Policies: https://developers.google.com/youtube/terms/developer-policies
  - Policy section on audiovisual content says API clients must not download, import, back up, cache, or store copies of YouTube audiovisual content without prior written approval.
- YouTube IFrame Player API / embed parameters: https://developers.google.com/youtube/player_parameters
  - Supports embedding and controlling playback; it is not a media-file download API.
- YouTube Data API `videos.list`: https://developers.google.com/youtube/v3/docs/videos/list
  - Use for permitted metadata retrieval, not video-frame extraction.
- YouTube Terms of Service: https://www.youtube.com/t/terms

### Computer vision / data

- SoccerNet: https://www.soccer-net.org/
- Metrica Sports sample data: https://github.com/metrica-sports/sample-data
- Roboflow Universe: https://universe.roboflow.com/
- StatsBomb Open Data: https://github.com/statsbomb/open-data

Before using a model/dataset, check the exact current licence and attribution requirements. A dataset appearing on a public website does not automatically mean it is safe to redistribute or use commercially.

---

## 18. Definition of done

SportIQ MVP is done when a user can:

1. Open the website and understand what it does.
2. Paste a YouTube URL and preview the video through the official player.
3. Understand why the YouTube link alone cannot be processed into frames by this app.
4. Upload a video they are authorised to analyse.
5. Run an asynchronous analysis.
6. See detections and shot-local tracks overlaid on the video.
7. View activity maps and metrics that are supported by the footage.
8. See coverage, confidence/quality, and limitations.
9. Export a report.
10. Reproduce the demo and inspect the evaluation methodology.

**The goal is not to show the largest number of metrics. The goal is to make a small set of trustworthy visual insights feel clear, useful, and impressive.**

---

## 19. First Claude Code prompt

Copy the following prompt into Claude Code after opening the target repository:

> You are the lead engineer for SportIQ. Read `docs/PRODUCT_SPEC.md` completely before implementation. First inspect the existing repository, git status, current stack, package manifests, tests, and deployment setup. Do not overwrite existing work.
>
> SportIQ is a football highlights analytics web app. It supports YouTube URL preview through the official YouTube embed and local upload of video the user is authorised to process. **Do not download or extract YouTube audiovisual content. Do not use yt-dlp, youtube-dl, pytube, hidden endpoints, browser cookies, signature deciphering, or screen capture.** A YouTube link is preview-only; CV analysis requires a local upload or an explicitly authorised direct media source.
>
> Build in phases, starting with Phase 0 and Phase 1 in the product spec. Before coding, return:
> 1. A concise repository assessment.
> 2. A proposed architecture that fits the current repo.
> 3. A phased task list.
> 4. Risks, dependency/licence checks, and any assumptions.
>
> Then implement only the first vertical slice. Add tests, run them, report exact commands and outcomes, and update documentation. Do not claim a feature works unless it has been tested. Do not fabricate CV metrics. Keep the code modular so the detector, tracker, storage, and worker can be replaced independently.
>
> Follow the product spec's privacy, rights, evaluation, and accuracy rules. Prefer a reliable, well-tested MVP over a broad but unreliable feature set.

---

## 20. Decision log and open questions

### Decisions made for this handoff

- Product is a football highlights analytics platform.
- Working name: SportIQ.
- YouTube URL is a first-class input for preview and metadata.
- YouTube URL alone is not treated as permission or a supported source for extracting video frames.
- Local authorised video upload is the reliable MVP path for computer vision.
- OpenCV is a core part of the pipeline.
- MVP prioritises player detection, shot-local tracking, activity maps, coverage, and annotated video.
- Possession, ball tracking, player identity, and advanced event analytics are deferred.
- Accuracy and honest limitations take priority over feature count.

### Open questions to resolve during implementation

- Final product name and visual identity.
- Exact detector and tracker after licence/performance review.
- Whether to use SQLite or PostgreSQL beyond local development.
- Whether the first public deployment will use a local demo worker or a separately hosted processing service.
- Which redistributable/authorised sample footage will be included.
- Whether pitch calibration belongs in MVP or the first follow-up release.

Do not block the first vertical slice on these questions. Choose reversible defaults, document them, and revisit with evidence.


---

## Amendment 1 (22 Dec 2026): experimental shirt-number reading

Decided by the project owner. Supersedes the "shirt-number OCR" exclusion in the non-goals above; identity recognition stays out of scope.

- SportIQ may read shirt numbers on tracked players with an OpenCV-only digit reader (`services/cv/app/pipeline/jersey_numbers.py`).
- A track gets a number only when several frames agree; otherwise `value` is `null` with a status (`too_small`, `unreadable`, `ambiguous`).
- Tracks with the same resolved kit group and number may be linked across camera cuts. Track IDs themselves stay shot-local.
- Numbers are never mapped to names, and no face or biometric features are used. Mapping numbers to a user-supplied team sheet would need a further amendment.
- The feature is labelled experimental in the UI and results until it has been evaluated on licensed, labelled real footage (docs/EVALUATION.md).

## Amendment 2 (22 Dec 2026): YouTube links become a manual tagging tool

Decided by the project owner. YouTube links previously only opened a preview, which offered little value.

- A YouTube link now opens `/tag/<videoId>`: the official embedded player plus keyboard shortcuts that record the user's own observations (event type, side, optional shirt number, note) at the current playback time.
- The page shows a timeline, a running score from tagged goals, per-side counts, and CSV/JSON export and import. Counts are labelled as the user's tags, not measured statistics.
- Tags are stored only in the user's browser. There is no server storage or account in this version.
- The original constraints stand: no download, capture or automatic analysis of YouTube content. Automatic analysis still requires an uploaded file the user is authorised to process.

---

## Amendment 3 (22 Dec 2026): broadcast view, camera tracking and calibration UI

**Why.** The dashboard showed numbers; users asked for a visual, broadcast-style read of their own footage.

**Change.**
- New artefacts per analysis: `broadcast.webm` (OpenCV-rendered overlay video with title card, shot lower-thirds, kit-colour rings, agreed shirt numbers, trails, team-shape hulls and a mini-map) and `tactical_snapshot.png`. Config flag `enable_broadcast_render` (default true). Rendering failures never fail the analysis (`broadcast.status = "failed"`).
- Camera-motion compensation within a shot (KLT + RANSAC similarity). A calibration on one frame (`pitch_calibrations_by_time: [{t, image_points, pitch_points}]`) is carried to every frame of its shot; frames beyond a lost motion step are not projected (`pitch_xy_m = null`).
- Calibration UI on the analysis page: click four or more landmarks on a wide shot; the calibration starts a new analysis. Wide shots only (`rejected_not_wide` otherwise). Four-point calibrations are flagged `fit_check: "unverified_minimum_points"`.
- The synthetic demo passes the generator's exact landmarks (`calibration_source: "demo_generator"`) and the UI says so. Uploads never receive generated calibrations.

**Still excluded.** Distance, speed (except short runs, Amendment 23), possession, passes and pitch control remain out of scope. Mini-map zones are "nearest visible player", clipped to the camera's field of view, and team width/depth are reported only for visible players with that caveat.


## Amendment 4 (22 Dec 2026): real match analysis from StatsBomb open data

Decided by the project owner, after manual pitch tagging was rejected as too much clicking.

- New `/matches` area: pick a match from StatsBomb's free event data and get, automatically, the score and key moments, team stats, a shot map sized by StatsBomb xG, per-shot freeze frames, an xG race, passing networks (completed passes until each team's first substitution or red card) and defensive-action heatmaps with the median action distance from goal.
- Metrics here (xG, passes, pressures) are StatsBomb's professionally collected data and are labelled as such. The ban on possession, passes, xG and ratings still applies to anything SportIQ derives from video.
- Licensing: the StatsBomb Public Data User Agreement allows analysis and research but forbids redistributing the data or using it commercially, and asks for the StatsBomb logo on published analysis. So the data is fetched by the user's browser from StatsBomb's GitHub on each visit and never committed, stored server-side or proxied; the page credits StatsBomb, and a public deployment would need the logo added and the terms reviewed again.
- YouTube stays watch-only: users may paste a highlights link, which plays in YouTube's embedded player next to the charts.
- The manual pitch-diagram tagger built earlier the same day was parked (git stash), not shipped.

## Amendment 5 (22 Dec 2026): tuning from a real-footage spot check

Decided by the project owner after the first runs on real, freely licensed footage (docs/EVALUATION.md, "Real footage spot check").

- **Shirt numbers need 4 agreeing frames, not 3** (`MIN_AGREEING_READS` in `jersey_numbers.py`). In the spot check, every wrong read had exactly 3 agreeing frames. Fewer numbers are reported; more of those reported are right.
- **Kit grouping falls back to per-shot grouping.** Whole-clip grouping runs first and is kept when it resolves. When it abstains, each camera shot is grouped on its own, and shots are aligned to a reference shot: the one whose two kits the most other shots match, then the most clearly separated. Shots whose kits do not match the reference keep every track `unresolved`, so non-player groups (ceremony staff, ball boys) never become a "team". Results record `team_activity.method` (`global` | `per_shot`) and each shot's outcome (`reference`, `aligned`, `not_aligned`, `unresolved`, `insufficient_data`; `conflicting` from Amendment 6; `unconfirmed` from Amendment 13), and add a limitation when the fallback was used.
- Kit groups stay colour clusters, not named teams. Referees whose kit is close to one team's colour can still be grouped with that team.

## Amendment 6 (22 Dec 2026): per-shot kit grouping abstains when shots disagree

Decided by the project owner after a demo re-run picked a pre-match ceremony shot's colours as the team kits (docs/EVALUATION.md, "Re-encoding changes results").

- In per-shot grouping, the reference kit pair must be the one most shots agree on. If the best-supported pairs disagree (for example one ceremony shot and one kick-off shot, neither confirmed by a third), the result is `unresolved`, every resolved shot is marked `conflicting`, and the reason says shots showed different kit pairs. Separation only breaks ties between shots that show the same pair.
- One clearly separated shot on its own still resolves, as before (since Amendment 13, only when the shots that agree hold most of the footage).
- When per-shot grouping abstains, its reason and per-shot statuses are kept in the results instead of the whole-clip reason.
- The broadcast video shows the KIT A / KIT B legend only when kits are resolved; otherwise it shows "KITS UNRESOLVED", so the default colours never look like two teams.

## Amendment 7 (22 Dec 2026): user-supplied squad lists

Decided by the project owner, who asked for team names, player names and numbers. This replaces Amendment 5's rule that shirt numbers are never mapped to names, within these limits:

- **Names come only from the user.** For each analysis the user may name the two kit groups and give each a squad list (shirt number to name), typed or pasted, or filled from a StatsBomb open-data match's lineups that the user picks. SportIQ never guesses, searches for or infers names.
- **A name is shown only when** the kit groups were resolved, a shirt number was read for a track in that kit group (the existing multi-frame rule), and the user's list for that kit has that number. Unresolved kits show a warning and no names; numbers not in the list say so. Every name is labelled as coming from the user's squad list.
- **No recognition of people.** Face recognition and biometric identification stay out of scope; tracks without a readable number stay unnamed.
- **Storage:** squad lists are kept only in the user's browser (localStorage, per analysis), like YouTube tags. They are not sent to the API, written into results, exports or the rendered video, or committed. StatsBomb lineups used this way are fetched by the browser and kept only there, never stored server-side.
- A squad list describes one match. The UI says that compilations mix matches, so names there can be wrong.
- Coverage is honest: in the spot check only a few players per clip had readable numbers (7 of 398 track segments in the Ronaldo clip), so most players stay unnamed.

## Amendment 8 (22 Dec 2026): rejoining tracks within a shot, segments vs players, single-match demo clips

Decided by the project owner after asking why a clip showed 398 tracks when a match has at most 22 players.

- **Rejoining within a shot.** Before starting a new track, the tracker may hand an unmatched detection back to a track of the same camera shot that lost its player in the last 1.6 seconds, when the detection is where that player should be (last position plus recent motion, within 0.6-1.5 box heights depending on the gap), about the same size (heights within a factor of 1.4), and, when kit colours are available, within a set Lab distance of that track's torso colour. This is motion and kit colour only: no appearance embedding, face or body recognition. Tracks still never cross a camera cut, and track IDs stay shot-local. On the synthetic clip it cut ID switches from 22 to 10 (docs/EVALUATION.md); it has not been measured on real footage.
- **Detector 0.2.0.** The default detector finds the pitch from the colour of the playing surface (median grass colour at the bottom of the frame) instead of every green pixel, so trees and grass banks behind the pitch no longer produce false players. Found on the NK Nafta clip, where trees made up most of the 35 boxes in one frame and kit grouping split trees from players.
- **Detector 0.3.0.** Blobs with under 8% of pixels clearly unlike the grass around them are dropped: narrowing "pitch" to the playing-surface colour (0.2.0) let lighter mowing stripes through, and on the NK Nafta clip about a third of the stable tracks were plain grass.
- **Kit colour from the shirt, not from "not green".** The torso colour now leaves out only pixels close to the grass around each player, and kit groups are compared with lightness in CIE proportions. Treating every green pixel as grass erased green kits, and the green and blue teams of the Nafta clip mixed. Synthetic evaluation unchanged.
- **Shirt-number reader 0.2.0.** Trained on bold, condensed glyphs like real shirt numbers; a digit's holes must fit its class; a candidate below a number clipped by the crop is not read. On the three demo clips this removed both remaining wrong numbers (a 33 read as 13, a blurred 39 as 8) and the new reader read 7, 9 and 18, all correct in a hand check.
- **Deleting one analysis.** `DELETE /api/v1/analyses/{id}` and the dashboard's "Delete analysis" remove one finished analysis and keep the upload, so superseded runs can be cleared; "Delete video" still removes everything.
- **A lone "1" is never reported** as a shirt number: on real footage it was read from arms, goalposts and front views (5 of 7 wrong reads in a hand check). Goalkeepers wearing 1 stay unnumbered.
- **Segments, not players.** The UI calls stable tracks "track segments" and explains that the same player starts a new segment after every camera cut and after a long occlusion. It shows separately the most segments seen in one analysed frame ("most on screen at once", `metrics.peak_visible_tracks`, also per shot), which counts players, referees and false detections and is usually below 22 because cameras rarely show the whole pitch. Neither number is presented as a count of players.
- **Demo clips are single matches of at most 2 minutes.** Compilations and tributes are excluded from `scripts/fetch_demo_clips.py`: they mix matches, kits and players, which makes kit groups, shirt numbers and squad lists misleading. The Ronaldo tribute was removed and replaced by NK Nafta 1903's own highlights of one match (3-2 against Kaposvári Rákóczi, CC BY, licence reviewed on Commons), cut to its 1:45 of play; the Real Madrid-Juventus fan clips are cut to the 2 minutes that hold both wide shots of play. Real Madrid's "Ajax v Real Madrid 2019" clip was considered and rejected: it is behind-the-scenes footage with almost no play. Its earlier spot-check results stay in docs/EVALUATION.md as history.

## Amendment 9 (23 Dec 2026): far-side players, yellow shirts, oversized boxes, kit colour over the whole track

Follow-up to the limitations Amendment 8 left open: many small, distant players missed, and referees or goalkeepers sometimes put in a kit group.

- **Players joined by a strip are split back out (detector 0.4.0).** Players running along the far touchline stand in the worn run-off behind it, which joined them into one blob wider than a person; the whole blob was rejected. Blobs too wide or too big for one person are now split with a vertical opening, and a piece is kept only if it is upright, passes the usual player tests and differs from both the grass and the material it was joined to. Blobs rejected for being sparse (goal nets) are not split.
- **Fluorescent yellow shirts are not grass.** Their hue is inside the grass range, so referees, keepers and yellow kits were cut down to shorts and legs, and a referee's "shirt colour" came from black shorts. Pixels much brighter and yellower than the pitch's own grass are no longer grass; sunlit grass is brighter but not yellower, so half-shadowed pitches are unaffected.
- **Boxes far taller than the rest of the frame are dropped**: more than 4.5 times the median box height when there are at least six boxes. Advertising boards with photographers inside the pitch outline had become a stable track in a kit group.
- **Shirt colour is sampled over the whole track.** The runner kept the first 12 samples, about the first 5 seconds of a track. A World Cup track that began in a box shared with an opposing player took that player's kit, although it showed its own player alone for 13 more seconds. Samples are now thinned as the track grows, so they always span it from start to end.
- **Tracks that often show a third colour stay unresolved.** When a third or more of a track's frames match neither kit, it is not given a group; this catches a track that swapped from a player to a referee.
- Kit grouping still assigns a track that mixes two players (a box with one player from each team, or an identity swap) to whichever player it shows most. That is a tracking limitation and is documented, not hidden.

## Amendment 10 (23 Dec 2026): splitting tracks at a kit-colour change

Most wrong kit groups on real footage came from tracks that follow two players: the tracker swaps players when they cross, or a box drifts from one player onto another. Such a track took the group of whichever player it showed most.

- **What is split.** After tracking, the kit grouping runs once to learn the two kit colours. The shirt colour of every frame of a stable track (in a usable shot) is then compared with the two kits. Where the track switches from one kit to the other, it is cut, and the grouping runs again with the pieces. Each piece must last at least 1 second, its median colour must be clearly nearer its own kit (the same confidence threshold as a track's group, 0.35) and at least 70% of its frames must lean the same way. A track can be cut more than once.
- **What is not split.** Changes shorter than 1 second (players crossing), boxes that flicker between both kits (a box holding two players), and swaps between two players of the same team, which colour cannot see. No split is attempted when the whole-clip kit grouping abstains, including clips where only per-shot grouping resolves.
- **IDs.** The first piece keeps the track's ID; later pieces get a letter suffix (`shot_003_track_46b`) and record `split_from`, so they still match the number drawn in the live preview video, which is rendered before splitting. Pieces are track segments like any other: nothing says two pieces, or a piece and another track, are the same player. Splitting happens only within a track, so it never crosses a camera cut.
- **Results.** `analysis.kit_change_splits` lists every split (track, pieces, times), each later piece's track row has `split_from`, and the tracker version is 0.3.0. Shirt-number reads and rejoin counts follow the frames they came from.

## Amendment 11 (23 Dec 2026): a learned person detector (YOLOX-S)

The classical blob detector was the main limit on real footage: it merged players who stood close together, missed many small and distant players, and boxed patches of grass, goal frames and thin slivers. The project owner chose a learned detector as the next step, free and open source only.

- **Which model.** YOLOX-S (Megvii, 2021) from OpenCV's model zoo, Apache-2.0, run with OpenCV's DNN module (`cv2.dnn`), so no new runtime dependency. Ultralytics YOLO models stay excluded (AGPL-3.0), as do YOLOv6/v7/v9 (GPL-3.0) and YOLO-NAS (non-commercial weights). Only the "person" class is used. The weights are trained on COCO, whose annotations are CC BY 4.0 and whose images stay under their owners' Flickr terms; SportIQ uses nothing from COCO directly.
- **Weights are fetched, never committed.** `scripts/fetch_models.py` downloads only its listed files, each checked against a pinned SHA-256, into git-ignored `data/models/`. The float32 model is used; the int8 copy was about 20% faster on the demo clips but missed players the float model found.
- **How it runs.** The pitch outline comes from the same grass segmentation as before. The model sees the band of the frame from a little above the pitch to the bottom, at 0.75 of the 1280-px analysis width (configurable), because the frame squeezed into the usual 640 × 640 input missed most players in wide shots. Boxes whose bottom centre is off the pitch (crowd, benches, staff behind the boards) are dropped. With no pitch in view there are no boxes, as before.
- **Default and fallback.** `SPORTIQ_DETECTOR=auto` (new default) uses YOLOX when its weights are installed and the blob detector otherwise; a result made by the fallback says so in its limitations, `/health` reports the active detector, and every result records the detector, its version and the weights file (`analysis.model_weights`).
- **Evaluation.** The synthetic clip's players are drawn shapes that a detector trained on photographs does not see (it found none in the medium shots), so the synthetic reference numbers stay on the blob detector; `evaluate_synthetic.py --detector yolox` is a wiring check only. On real footage the comparison is a hand check of the three demo clips against crops (docs/EVALUATION.md), not an accuracy claim; held-out labelled real footage is still needed.
- **Known side effect.** YOLOX boxes every person on the grass, not only players: officials, stewards, bench staff, ceremony volunteers. Kit grouping looks at the shirt only, so people dressed close to a kit colour join that group (Real Madrid–Juventus pre-match ceremony, officials in black on the World Cup clip; docs/EVALUATION.md). This is documented as a limitation; Amendment 12 handles crowds of them, such as the ceremony.
- **Unchanged.** People are still only boxes: no face recognition, identity or ball detection is added.

## Amendment 12 (23 Dec 2026): crowds in one kit, and a third shirt colour

With YOLOX every person on the grass is boxed, and kit grouping looks only at the shirt. On the Real Madrid–Juventus demo clip the pre-match ceremony volunteers, in light grey jackets, joined Real Madrid's white group: 58 of its 131 grouped segments (Amendment 11, docs/EVALUATION.md). They also pulled the white kit's colour towards grey.

- **The rule.** A football team has at most 11 players on the pitch. After grouping, the track segments of each kit group in each usable shot are counted in every sampled frame. If a group has more than 11 on screen at once in at least 1 second's worth of sampled frames, that shot is not match play (a ceremony, a bench, or two kits too alike to tell apart). Every segment in the shot is left `unresolved`, and the grouping runs again without them, so they do not shape the kit colours. The whole shot is set aside, not only the crowded group, because the rest of such a shot is mostly the same kind of people: on Real Madrid–Juventus, keeping it made the next step fail. This repeats at most three times. Both grouping passes use it: the one that learns the kits before splitting tracks at kit changes (Amendment 10), and the final one.
- **Why these numbers.** 11 is the rule of the sport, not a tuned value. The 1-second minimum ignores a frame or two with a double box or a passing opponent. On the earlier YOLOX runs of the three demo clips, no kit group ever had more than 11 people on screen during play (the most was 11, on the NK Nafta and World Cup clips), while the ceremony shot had 12 to 27 in every sampled frame.
- **A third shirt colour.** Without the ceremony, Real Madrid–Juventus no longer passed the separation test (2.1 against the required 2.5): the referees in orange, assistant referees, suited bench staff and stewards sit between the two kits and blur both. Referees wear a colour chosen to differ from both teams. So when two groups are not clearly separable, whole-clip grouping tries three colour groups. The one on screen least (counted in observed frames) is set aside, and its segments stay `unresolved`, but only if it is on screen at most 0.6 times as much as the less-seen kit (a team fields 11, the officials 3 or 4), its colour is at least as far from both kits as the kits must be from each other, and the two kits pass the usual separation test on their own members. Otherwise grouping abstains as before. It is a fallback only: a clip whose two kits already separate is grouped exactly as before, and per-shot grouping (Amendments 5 and 6) never uses it.
- **What it does not do.** The crowd rule cannot tell which people in a crowded shot are players, so it abstains for the whole shot, players included. Neither rule catches a few officials dressed close to a kit when the two kits still separate (the referees in black on the World Cup clip join the maroon group): colour cannot separate them, and no rule was fitted to those few segments.
- **Results.** `team_activity.crowded_shots` maps each shot that was set aside to the most people of one group on screen, how many sampled frames were over the limit, and how many segments it set aside; a limitation names those shots. It is `{}` when nothing was set aside and `null` when kit grouping is off. `team_activity.third_colour` gives the set-aside colour, its number of segments and how often it was on screen against the less-seen kit, or `null` when no third colour was set aside; the grouping reason and a limitation say so too.

## Amendment 13 (23 Dec 2026): a per-shot kit pair needs most of the footage

Replaying kit grouping on Real Madrid–Juventus with a random 10% to 30% of segments left out showed one more way a wrong pair became the "teams" (docs/EVALUATION.md). When the sideline shot falls under the 11-on-screen limit once some of its segments are missing, it stays in. Whole-clip grouping then abstains, and per-shot grouping runs (the ceremony shot is set aside by the crowd rule, or does not separate). The long match shot does not separate on its own (its kits separate only after the officials' colour is set aside, which per-shot grouping does not do), but the short sideline shot of staff in white and a few people in dark coats does. With nothing else resolved, that shot set the pair: 44 of 301 replays ended with dark clothing against white, or grey against white, as the two kits.

- **The rule.** The shots that agree with the reference pair (the reference shot and the shots aligned to it) must hold at least half of the track segments' time on screen. Time on screen is counted in observed frames, over every segment with enough shirt crops in the shots being grouped. Otherwise per-shot grouping returns `unresolved`, those shots are marked `unconfirmed`, and the reason gives their share. A kit pair is the teams' kits only if most of the footage shows it.
- **Why half.** With per-shot grouping forced on every demo clip and both detectors, the right pair was found with agreeing shots holding 81% to 100% of the time on screen. The wrong pairs in the replays held at most 35%, and 14% on the full clip. Half is a plain majority and sits between the two.
- **What changes.** Only per-shot results. One shot on its own still resolves when it holds most of the footage, for example in a single-shot clip. Whole-clip grouping, the crowd rule and the third colour are unchanged. On the three demo clips whole-clip grouping resolves, so their results are unchanged.
- **Results.** `team_activity.per_shot` statuses can be `unconfirmed`. The resolved per-shot reason also gives the agreeing shots' share of the time on screen.

## Amendment 14 (23 Dec 2026): picking the kits by hand

Automatic kit grouping abstains on clips where the kits are hard to separate, and sometimes groups the wrong people (Amendments 6, 12 and 13). Release 1.1 lists user-assisted team-colour selection. This is it.

- **The flow.** On an analysis page, "Pick the kits yourself" opens the original upload paused on an analysed frame, starting at the frame with the most track segments, with those segments' boxes drawn on top. The user steps through the analysed frames of any usable shot, chooses kit A or kit B, and clicks players wearing that kit. At least one pick per kit is needed, and at most 20 in all. "Re-run analysis with these kits" starts a new analysis of the same upload with the previous settings (pitch calibrations included) and the picks. An analysis that used picks also offers to re-run with automatic grouping.
- **What is sent.** `config.kit_picks` is a list of `{t, bbox_xyxy, kit}`: the analysed frame's time in seconds, the clicked box in source pixels, and `team_a` or `team_b`. Track IDs are not sent, because they are shot-local and need not repeat in a new run. No names, numbers or identities are sent, and squad lists stay in the browser.
- **How the kits are set.** The server finds the track segment whose box matches the picked box (overlap of at least 0.5) on the analysed frame within half a sampling interval of `t`, and takes the median shirt colour over that whole segment, with the same torso crop used for every track. If the segment is cut at a kit change (Amendment 10), only the piece holding the pick is used. If no segment matches, or it has fewer than 3 clear crops, the colour of the picked frame alone is used. A pick with neither is not measured. (At first only the picked frame was measured. One bad frame, such as someone crossing in front, could then set a whole kit's colour: see docs/EVALUATION.md.) Each kit's colour is the median of its measured picks. Kit grouping then compares every track segment with those two colours instead of looking for two groups. A segment joins the kit it is clearly closest to, with the same rules as automatic grouping: confidence at least 0.35, within the outlier limit, and fewer than a third of its frames looking like neither kit. The outlier limit uses the median distance of the clearly assigned segments to their kit. The user's labels are kept, so kit A is `team_a` and the squad list for kit A applies to it.
- **When it still abstains.** If either kit has no measured pick, or the two picked colours are closer than the 18 that automatic grouping requires between kits, kit grouping is `unresolved` with a reason that says so. The crowd rule (Amendment 12) still sets aside a shot where one picked kit has more than 11 people on screen for at least 1 second. Per-shot grouping and the third colour are not used: the picks already say which two colours are the kits. Splitting tracks at a kit change (Amendment 10) uses the picked colours.
- **What it does not do.** Picks set colours, not people: within a run a pick only finds the shot-local segment under its box, to measure its shirt; it is never linked to a name, a person or a later run. Officials or staff dressed close to a picked kit still join it, as with automatic grouping. A player picked in the wrong kit pulls that kit's colour towards the other one. A segment that swaps from one person to another partway can also give a wrong colour. Two or three picks per kit, from different moments or shots, make the median robust, and the picker says so when a kit has only one.
- **Results.** `team_activity.method` is `user_kits`. `team_activity.user_kits` gives, for each kit, how many players were picked and how many were measured, or is `null` when no picks were given. The reason and a limitation say that the kit groups came from players picked by the user.

## Amendment 15 (23 Dec 2026): reviewing and correcting shots

SportIQ types a shot only by the share of grass-coloured pixels: 40% or more is a wide view, 15% to 40% medium, less is a close-up or non-pitch view, which is skipped. That can be wrong in both directions. On the Real Madrid–Juventus demo clip the pre-match ceremony counts as a good wide shot. Release 1.1 lists shot-by-shot review and correction. This is it.

- **The flow.** "Review and correct shots" under the shot timeline opens the original upload one shot at a time, with SportIQ's decision and the grass share behind it. For each shot the user can choose "Use it" or "Leave it out", and change its type. Choosing a type also sets use to what that type normally gets. "Go back to SportIQ's decision" undoes a change. "Re-run analysis with these shots" starts a new analysis of the same upload with the previous settings, picked kits and calibrations included. At least one shot must be kept. The analysis being reviewed does not change.
- **What is sent.** `config.shot_corrections` is a list (at most 500) of `{start_seconds, end_seconds, shot_type?, use?}`, only for shots that differ from SportIQ's decision. The server matches each to the detected shot whose time span overlaps it most, with an intersection over union of at least 0.5. Shot IDs are not used, because they are only numbered within a run. A correction that matches no shot is not applied, and the results say so.
- **What a correction does.**
  - *Type:* the shot follows the same rules as a shot SportIQ gave that type, including which shots can be calibrated and what counts as coverage. A shot shorter than 1.5 seconds stays limited whatever its type.
  - *Leave it out:* the shot becomes `unusable`, and nothing in it reaches the results: no track segments, kit grouping, shirt numbers, heatmaps, peak count or wide-shot seconds. A kit pick (Amendment 14) made in that shot still sets the kit colour, because the user chose that player.
  - *Use it anyway:* a shot whose type is normally skipped is used with quality `limited`. It never counts as usable-footage coverage.
- **What still applies.** The crowd rule (Amendment 12) still sets aside a used shot where one kit group has more than 11 people on screen. Cuts are unchanged: this does not move, split or join shots. The downloadable annotated preview is drawn before shots are judged, so it still shows boxes in every shot.
- **Results.** Every shot keeps SportIQ's decision in `automatic` (`shot_type`, `quality`). `user_correction` is `null`, or what the user changed (`shot_type`, `use`). `analysis.shot_corrections` lists the corrected shots and any that matched nothing. A limitation names each corrected shot, the timeline marks it "Changed by you", and the broadcast view says when a shot was left out by the user. A person's decision is never shown as an automatic one, and corrected shots are not evidence that shot typing is accurate.

## Amendment 16 (23 Dec 2026): event markers on analysed clips

Release 1.1 lists timeline event markers, only where a validated detector exists, otherwise labelled by the user. SportIQ has no validated event detector, so these are the user's own markers.

- **The flow.** Under the player on an analysis page, a row of buttons marks the moment the player is showing: goal, shot, save, big chance, corner, free kick, foul, offside, cards, substitution or key moment. The last one added can be undone. Markers appear as lettered pins over the shot timeline and as a list. Clicking either pauses the player at that moment, with the track-segment boxes drawn. In the list a marker can be moved by a second, given a note of up to 200 characters, or deleted.
- **What the list adds.** For each marker it shows the shot it falls in and how many track segments are on screen on the nearest analysed frame, or that the shot was left out of the analysis. Nothing is worked out about the event itself: not who took part, which team, or whether it happened.
- **Always the user's.** The list and exports say markers were added by the user, and the page says SportIQ does not detect events. Markers are never counted into a metric, written into the results or drawn into the broadcast video.
- **Storage.** Markers stay in the browser's local storage and are never sent to the API. They are kept per uploaded video, not per analysis, so re-running with picked kits or corrected shots keeps them. "Delete video" deletes them too. At most 500 per video.
- **Export and import.** CSV and JSON (`sportiq-markers/1`). Uploading the same clip again gives it a new ID, so markers from another upload can be imported after a warning. A file with a marker past the end of the video is refused.
- **Related changes.** The YouTube tagger gains "Free kick" (K). When the original upload is gone and the page falls back to the annotated preview, that player now follows timeline clicks too.

## Amendment 17 (23 Dec 2026): comparing two analyses

The last item on the Release 1.1 list. `/compare?a=<analysis>&b=<analysis>` puts two finished analyses side by side. It is reached from "Compare" on an analysis page and "Compare two" on the home page.

- **What is shown.** For each side: the player with the tracking drawn, the shot timeline with the user's event markers, the kit-colour groups and the activity map. Below them is a table of the figures already in the results: clip length, usable footage, shots found and used, most on screen at once, track segments, and segments with a shirt number read. A second table shows how each was analysed (shot corrections, kit picks, frame rate, detector, tracker). Nothing new is measured and nothing is sent to the API.
- **Two runs of one video.** Only here does the table have a "Change" column (second minus first, from the rounded figures on screen), because the footage is the same and the difference comes from the analysis. Shots whose use or type differs are listed when both runs cut the video at the same places. Both players can be kept on the same moment.
- **Two different clips.** Figures are listed without a change, a ranking or a verdict. The page says that length, camera angle and cuts change them, so they describe the footage and not the teams.
- **What the page warns about.** Different frame rates, detectors or trackers. Kit A and kit B are named separately in each analysis, so kit A on one side may be kit B on the other; SportIQ does not match them up. Each activity map has its own colour scale.
- **Missing figures** say "Not available", never 0, and get no change.
- **Limits.** Two uploads of the same file count as different clips, because each upload has its own ID. The picker lists the 100 newest analyses.

## Amendment 18 (23 Dec 2026): the tracker allows for camera movement

The first held-out tracking test showed that most track changes came with fast camera movement: a pan carries every player away from where the tracker expects them, often onto a team-mate.

- **Measuring the camera.** For each analysed picture, corners of the whole picture (players left out) are followed from the previous one on a half-size copy, or a quarter-size copy if that fails, and a pan, zoom and small roll is fitted. It always runs; it does not need a pitch calibration and is separate from the one used to carry a calibration through a shot.
- **Using it.** Each track's prediction, speed and last known places move with the camera before boxes are matched, and before a lost track is rejoined.
- **Running along with the pan.** A player who keeps pace with the camera stays put in the picture. Tracks still unmatched are tried once more there, with a stricter limit.
- **When the camera can't be measured** (heavy blur, a big jump), that picture is tracked as before.
- **Unchanged.** Tracks still end at every camera cut, IDs are shot-local, and no appearance model or identity is used. The tracker version is 0.4.0.
- **Evidence.** Designed on the demo clips, then scored once on the held-out clips. See `docs/EVALUATION.md`.

## Amendment 19 (23 Dec 2026): changes from the release check

The Phase 6 release check is reported in `docs/RELEASE_REPORT.md`. It changed this behaviour:

- **Small videos.** A video under 720 lines gets a warning after upload and a limitation in the results: players in wide views are then often too small to find. It can still be analysed.
- **Progress.** With the broadcast view on, the analysis fills the first half of the progress bar and writing the video the rest, counted in frames written.
- **Permission.** The confirmation is asked again for every file. An uploaded clip that was never analysed is deleted when another file replaces it.
- **Crowd rule message.** When every usable shot is set aside as crowded (Amendment 12), the reason says so and suggests picking the kits. The rule itself is unchanged.

## Amendment 20 (23 Dec 2026): a second look before a shot is called crowded

The better tracker follows more people at once. On the World Cup demo clip that pushed the maroon group to 12 or 13 on screen, because the goalkeeper in light blue and the officials are nearer to maroon than to yellow. The crowd rule (Amendment 12) then set aside the only shot, which was normal play.

- **The second look.** When whole-clip grouping leaves a shot over the limit, three shirt colours are tried with the test of Amendment 12: the rarest must be on screen at most 0.6 times as much as the less-seen kit and far from both kits, and the kits must still separate. If leaving that colour out brings at least one shot back within the limit, that grouping is used and its people stay `unresolved`.
- **Unchanged.** The limit of 11, the 1-second minimum and every other threshold. A shot still over the limit is set aside as before. Clips with no crowded shot, picked kits and per-shot grouping never use the second look.
- **What it does not do.** Officials whose shirts look close to a kit still join it.
- **Results.** `team_activity.third_colour` reports the colour left out, as before.

## Amendment 21 (23 Dec 2026): a tracking video to share

`scripts/render_tracking_video.py` draws the stored boxes on the original footage and joins chosen parts of finished analyses into one MP4.

- **Only stored results.** Between analysed frames a box moves in a straight line, as in the broadcast view. Nobody is drawn before their first or after their last detection. Labels are shot-local track numbers, never names.
- **Not presented as live.** The closing card says the boxes were added after the analysis.
- **Rights.** Demo clips are credited on screen from the list in `scripts/fetch_demo_clips.py`; other footage needs a credit line. Videos go to the git-ignored `data/demo_video/` and are never committed.

## Amendment 22 (23 Dec 2026): officials in a kit group, and the pitch map label

On the World Cup demo clip the referee and an assistant referee, both in black, were in the maroon group. On the pitch map they looked like players and bent that team's shape.

- **The shirt itself.** At broadcast size a shirt is a few blurred pixels mixed with grass, which pulls dark shirts towards the same murky green. A second colour is now measured from the 35% of the torso least like the grass around the person, black included.
- **Set aside, never added.** After automatic grouping, a segment whose shirt is more than 30 (CIE proportions) from the middle of its kit group becomes `unresolved`. The step cannot put anyone in a group, change the kit colours or affect the crowd rule. Picked kits are left as the user set them.
- **Abstains on a varied kit.** There are at most 4 officials to a team's 11 players. If the odd shirts are on screen more than 4/11 as much as the rest of the kit, the kit itself varies (sun and shade, a poor picture) and nobody is set aside. A kit group needs at least 5 segments.
- **Results.** `team_activity.odd_shirts` counts the segments set aside per kit, and a limitation says so.
- **What it does not do.** Officials in a colour really close to a kit still join it, and a short segment of a real player can be left out.
- **The label.** The mini-map in the broadcast view said "LIVE MAP". Nothing in SportIQ is live, so it now says "PITCH MAP".

## Amendment 23 (24 Dec 2026): running speeds and the runs view

Until now no speed was reported from video. The spec allowed one only with a validated calibration and camera movement taken into account. The pitch map now has both on calibrated shots, so one narrow speed is added.

- **What is reported.** `metrics.runs`: for each stable track segment, the average speed over its fastest 1.6 s, if that is at least 14.4 km/h. One number per segment, rounded to 1 km/h. It is not a top speed, and speeds are never added up into a distance.
- **When there is none.** The value is `null` with a status, never 0, if the shot has no calibration, if the calibration has only four points (they always fit, so it can't be checked), if its points are off by more than 0.5 m on average, or if fewer than 5 pictures a second were analysed.
- **What is left out.** Stretches with more than 15% of positions missing or a gap over 0.45 s, positions scattered more than 0.30 m around a smooth path, any step faster than 12 m/s, and boxes touching the edge of the picture. `left_out` counts the segments by reason.
- **The check.** `scripts/run_speed_test.py` measures every reported run a second time without SportIQ's boxes or carried calibration, and writes `docs/evaluation_run_speed.json`. `scripts/evaluate_synthetic.py` compares runs with the known speeds of the synthetic clip. The limits above were set before that measurement, except the 0.5 m one, which was added afterwards as an extra safeguard and changed no result.
- **The runs view.** `runs_view.webm` darkens the pitch, keeps people and lines lit, paints the last steps of each stable segment on the grass and labels reported runs while they happen. Calibrated shots only. Paths are cut where a box jumps. Someone SportIQ missed stays lit but has no ring. It is made together with the broadcast view video and can't fail an analysis.
- **Kit colours in videos.** Both videos now take each kit's colour from the shirts (the second colour of Amendment 22), because the colour used for grouping is mixed with grass. Grouping is unchanged.
- **Unchanged.** Distance, top speed in the match, possession, passes, ratings and xG stay out. Areas controlled by each team are not drawn, because one missed player makes them wrong.

## Amendment 24 (24 Dec 2026): details of runs, and "at least" numbers for each kit

The project owner asked for more information from the same footage. Two things are added, on the same shots and with the same calibration rules as Amendment 23.

- **Details of each run** in `metrics.runs`: the metres in a straight line from the first to the last position of its 1.6 s, the part of the pitch it started and ended in, and how close an opponent was at the start. The opponent's distance has 2.3 m added for the error of both positions, is rounded up, and is worded as "within", because somebody SportIQ missed can only have been closer. Above 10 m it is left out. These metres belong to one 1.6 s stretch. They are never added up, and there is still no distance covered.
- **Busiest moments** in `metrics.moments`: for each kit, the most track segments seen running, or inside one penalty area, at the same time. The number must hold for three analysed pictures in a row. One missed picture between two positions is filled in, as a run allows. A person counts as inside a penalty area only when at least 0.5 m inside its lines, the largest calibration error allowed.
- **Why "at least".** People SportIQ missed could only make these numbers larger, so a miss can't make them wrong. A person put in the wrong kit still can. That happens where people overlap, so overlapping boxes are not counted.
- **What was tried and dropped.** A number for people standing close together was removed before release: on the World Cup clip, one of its boxes covered players of both kits. A team's width, a share of the pitch and the exact number of people are left out, because one missed person makes them wrong.
- **Where it shows.** The Runs card lists both, and the runs view video shows the current numbers as "3+ running". Numbers below 2 are not shown.
- **Unchanged.** Distance covered, top speed in the match, possession, passes, ratings and xG stay out.

## Amendment 25 (24 Dec 2026): distance to the goal, how long a run lasted, and the end thirds

The project owner asked for more measures. Three are added, on the same shots and with the same calibration rules as Amendments 23 and 24.

- **Metres to the goal** in `metrics.runs` (`goal_from_m`, `goal_to_m`): from the runner to the nearest point between the posts, at the start and at the end of the 1.6 s, rounded to 1 m. The goal is the one nearest to where the run ended. Left out when the run ended more than 40 m from it. Which way a team attacks is still not known, so nothing is called an attack.
- **How long a run was kept up** (`kept_up_from`, `kept_up_seconds`): the time covered by overlapping 1.6 s stretches that are each a run and each pass every check of Amendment 23. It is worded "at least", because a track segment can end while the person runs on. It is a time. No metres are given for it, so there is still no distance covered.
- **The end thirds** in `metrics.moments` (`in_end_third`): the most track segments of one kit seen in the third of the pitch nearest one goal at the same time, under the same rules as the penalty area number.
- **What was tried and dropped.** The number of opponents a runner got goal-side of. Of three reported, two could be measured again and only one was confirmed, and the synthetic clip has no case to test it with. The metres moved in one unbroken track segment were also left out: a box that changes person would make them wrong, and they would read as a distance covered.
- **Unchanged.** Distance covered, top speed in the match, possession, passes, ratings and xG stay out.

## Amendment 26 (24 Dec 2026): insights from the runs

The project owner asked for insights: what the numbers say about the clip, and not only the numbers. `metrics.insights` (`pipeline/insights.py`) puts the measured runs together into at most four facts, on the same shots and with the same calibration rules as Amendments 23 to 25. It measures nothing new.

- **One kit running while the other isn't** (`more_running`): the moment when the share of people running differs most between the kits, such as "5 of 7 were running, and none of the 6 from the other kit". Only people whose pace is known are counted: inside a complete 1.6 s stretch with even positions, and with a box that overlaps nobody. It needs at least 5 such people in each kit, 3 runners, a difference of half or more, and three analysed pictures in a row. It is always worded as a share of the people who could be measured, never of the team.
- **Two running together** (`ran_together`): the two runs of one kit that went on at the same time the longest, for at least 1.6 s, and the distance they stayed within. The distance has the same 2.3 m of room as an opponent's (Amendment 24) and is left out above 10 m.
- **Where the runs went** (`towards_goal`, `ended_in_box`): how many of the reported runs ended at least 2 m nearer to the goal, and how many ended in a penalty area. Said only with 3 runs or more, and when it is most of them.
- **What was tried and dropped.** Who started to run first: a track segment can begin in the middle of a run. How far a runner got from the nearest opponent: somebody SportIQ missed may have been nearer.
- **Not allowed.** Insights never say why something happened, name an event such as a goal, or judge a player or team. Text that does so in a video is the narrator's.
- **Unchanged.** Distance covered, top speed in the match, possession, passes, ratings and xG stay out.

## Amendment 27 (24 Dec 2026): the long run, and no before-and-after count

The project owner asked for two more insights. One was built and one was tried and left out.

- **A long run** (`long_run`): the run that could be followed for the longest, from `kept_up_seconds` (Amendment 25), when it lasted at least 3.2 s, which is two measured stretches. It is worded "at least", and the text says that others may have run for longer. It is never called the longest run in the clip: a track segment can begin or end in the middle of a run. It stays a time and is never turned into metres.
- **Left out: running before and after a marked moment.** The idea was to compare how many people of each kit were running on each side of a user's event marker. On the World Cup clip, about eight yellow players are in the picture before the penalty, standing in a line close to the red ones, and SportIQ followed two of them at a time. After it, up to eight could be measured at a time. Such a count would compare different people. People stand close together before every penalty, corner and free kick, so this needs a detector and tracker that hold up in crowds first.
- `metrics.insights` now holds at most five facts. Everything else in Amendment 26 stays.

## Amendment 28 (24 Dec 2026): people who stand close together

Amendment 27 left an insight out because SportIQ misses too many people who stand close together. The project owner asked for that to be fixed first. One fix was tried, scored once and not made the default; two gaps in the kit groups that it brought to light were closed.

- **The cause.** YOLOX sees the picture 960 px wide (0.75 of the 1280-px analysis frame). Two people side by side often get one box there, and the box is then followed as one person of one kit.
- **What was tried.** Letting YOLOX see a picture 1.5 times larger (`SPORTIQ_YOLOX_SCALE=1.125`). Enlarging the 1280-px frame helped as much as using the full-size source. On the development clips it found many more people in line-ups, though some boxes in the World Cup penalty line still held two people.
- **Why it is not the default.** On the three held-out matches it found 5 more of the 252 people and added 11 more wrong boxes, so precision fell more than recall rose. Following people was better (identity recall 0.787 against 0.735), but well inside the margin of so small a test, and finding people takes about twice as long. The rule agreed beforehand was to leave it out unless it clearly helped.
- **It stays available** as the setting above. Results record it as `analysis.yolox_scale`.
- **Officials are no longer a crowd.** A shot is set aside when one kit group has more than 11 people on screen (Amendment 12). Referees and assistants in black counted with a maroon team could cause that. Before a shot is set aside, people whose own shirt is far from the kit are now taken out first, by the existing rule and limits of Amendment 22.
- **A ceremony that hides the kits.** If a clip's kits cannot be told apart, shots that are a crowd on their own are now set aside and the rest is grouped once more. If that gives no clear kits either, the first answer stands.
- **Unchanged.** At the default setting all three development clips group as before. The before-and-after count from Amendment 27 stays out.

## Amendment 29 (24 Dec 2026): after a marked moment

The project owner asked for two more insights. One was built and one was tried and left out.

- **What was seen after a marked moment.** In the list of event markers, each marker on a shot with a checked calibration can now say "Seen in the 3 s after it: Kit B: at least 5 in one penalty area, at least 3 running at once". These are the numbers of Amendment 24, with the same rules: steady for three analysed pictures, overlapping boxes not counted, two or more, always "at least".
- **Only after, only in the same shot.** It stops at the end of the shot, and needs at least 1 s of it. It is never set against the seconds before the marker, so Amendment 27's reason for dropping the before-and-after count still holds. When nobody could be counted there is no line, because that would not mean nobody was there.
- **The marker stays in the browser.** The results now carry the numbers for every analysed picture (`metrics.moments.over_time`, `sportiq-moments 1.2.0`), and the page picks out the seconds after the marker. This changes one thing in Amendment 16: the list now shows numbers next to an event. They describe the seconds after it. They don't say who took part, what caused what, or whether the event happened, and markers are still never sent, counted or drawn into a video.
- **Left out: opponents a runner ran past.** Amendment 25 already dropped a form of this. It was tried again with stricter limits: the opponent clearly nearer the goal line at the start of the run and clearly farther at the end, by more than two position errors (2.3 m), and within 10 m sideways when level. On the World Cup clip one case was left, and it was a player running off after the penalty, almost 10 m to the side of an opponent who was not challenging. Finding people in a larger picture (Amendment 28) also left one case, a different one. A number that changes with the setting and doesn't mean what it says is not shown.
- **Unchanged.** Distance covered, top speed in the match, possession, passes, ratings and xG stay out.

## Amendment 30 (25 Dec 2026): team names instead of kit letters

The project owner asked for the country or club to be named, and not a shirt colour or "Kit A".

- **The user types the names, once per analysis.** The fields of Amendment 7 are now used wherever the page talks about a kit: runs, insights, busiest moments, what was seen after a marker, the key under the player and the team shape. "5 of 7 from Ecuador were running. None of the 6 from Qatar were." Until a kit has a name it is still "Kit A" or "Kit B", and the Runs card has a "Name the teams" button.
- **SportIQ doesn't work out who is playing.** It sorts people by shirt colour, and the user says which colour is which team. The names stay in the browser, as in Amendment 7. The rendered videos are made on the server, so they keep colours and letters.
- **A name makes a mistake easier to see.** A goalkeeper or referee can be put in the wrong kit group, because their shirt matches neither team, and then counts for that team.
- The naming panel is now shown even when shirt numbers are not read.
