# Privacy, content rights and retention

## YouTube
- YouTube URLs are parsed for a video ID and played in the **official embedded player** via the IFrame Player API (`youtube-nocookie.com`, YouTube's privacy-enhanced host). The player stays visible and unmodified.
- **Manual tagging:** the tagging page reads only the player's current playback time (a documented IFrame API call) when the user presses a shortcut. Every tag is the user's own observation. SportIQ never reads video frames, and nothing about the video is analysed automatically.
- Tags are stored in the user's browser (`localStorage`, key `sportiq.tags.v1.<videoId>`) and are never sent to the SportIQ server. Users can export them (CSV/JSON) or delete them on the page; clearing browser data also removes them. Imported files are validated and capped in size.
- Loading the player contacts YouTube, so YouTube's terms and privacy policy apply to playback. Videos whose owners disable embedding can't be tagged.
- With `YOUTUBE_DATA_API_KEY` configured (server-side only), SportIQ calls the documented YouTube Data API v3 `videos.list` endpoint for title, channel, duration and thumbnail. Without a key, those fields are `null`.
- SportIQ **never** downloads, imports, caches, scrapes or screen-captures YouTube audiovisual content. The [YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies) prohibit that without prior written approval. A public YouTube video is not permission to process it.
- Automated tests (`test_youtube_resolve_never_downloads`) assert that resolving a link makes no network fetch without a key and writes nothing to disk.
- Links: [YouTube Terms of Service](https://www.youtube.com/t/terms) · [Google Privacy Policy](https://policies.google.com/privacy).

## Uploads
- Users must confirm they own the footage or have permission to process it. The server rejects uploads without that confirmation.
- Files are treated as untrusted. The container signature is checked rather than the extension. ffprobe and OpenCV are invoked without a shell. Files are stored under opaque generated IDs (never the original filename). The artifact endpoint only serves whitelisted names inside the analysis folder, so path traversal is blocked. Uploads are rate-limited per client. There is no generic URL fetcher, so there is no SSRF surface.
- **Delete:** `DELETE /api/v1/videos/{id}` (the "Delete video" button in the UI) removes the original upload, all derived artefacts and results. `DELETE /api/v1/analyses/{id}` ("Delete analysis") removes one analysis's results and files but keeps the upload.
- **Event markers** the user adds to an analysed clip stay in their browser (`localStorage`, key `sportiq.markers.v1.<videoId>`) and are never sent to the server. "Delete video" removes them too. The automatic clean-up below runs on the server and can't reach them, so they stay in the browser until they are deleted on the page or the browser data is cleared.
- **Automatic retention clean-up:** the worker enforces the retention policy at start-up and then every `SPORTIQ_PURGE_INTERVAL_MINUTES` (default 10):
  - Original uploads older than `SPORTIQ_KEEP_ORIGINAL_HOURS` (default 24) are deleted, unless an analysis of that video is still queued or running. Finished results stay viewable; the dashboard switches to the OpenCV-rendered annotated preview once the original is gone.
  - Finished analyses (completed, failed or cancelled) older than `SPORTIQ_KEEP_RESULTS_DAYS` (default 7), measured from completion, are deleted with all their artefacts (results JSON, CSV, heatmaps, thumbnails, annotated preview).
  - A video record is removed once it has no stored original and no remaining analyses.
  - Setting either limit to `0` disables that rule.
  - The current policy is reported by `GET /health` under `retention`.

## Broadcast view and calibration

The broadcast view (`broadcast.webm`, `tactical_snapshot.png`) is rendered from the uploaded file only, on the server, and is deleted with the analysis under the same retention rules. It is never rendered from YouTube. Pitch calibration uses clicked pitch markings only. Overlays show kit-group colours and agreed shirt numbers; they never show names, and track IDs are not shown at all in the broadcast view.

## People in the footage
- No face recognition or biometric identification.
- Track IDs are local to one camera shot and do not identify anyone.
- **Shirt numbers (experimental, on by default, can be switched off per analysis):** SportIQ may read the number printed on a shirt and link tracks with the same kit group and number across camera cuts. SportIQ never works out who someone is, and no face, body or gait features are used. A name appears only next to a number that is on a squad list the user entered (or filled from StatsBomb's open lineups) for that kit group. Squad lists stay in the user's browser (`localStorage`); they are never sent to the server and are not in the results, exports or video. Numbers are stored only in the analysis results and are deleted with them.
- SportIQ does not score, rank or rate people.
