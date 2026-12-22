# Privacy, content rights and retention

## YouTube
- YouTube URLs are parsed for a video ID and shown in the **official embedded player** (`youtube-nocookie.com`, YouTube's privacy-enhanced embed). The player stays visible and unmodified.
- With `YOUTUBE_DATA_API_KEY` configured (server-side only), SportIQ calls the documented YouTube Data API v3 `videos.list` endpoint for title, channel, duration and thumbnail. Without a key, those fields are `null`.
- SportIQ **never** downloads, imports, caches, scrapes or screen-captures YouTube audiovisual content. The [YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies) prohibit that without prior written approval. A public YouTube video is not permission to process it.
- Automated tests (`test_youtube_resolve_never_downloads`) assert that resolving a link makes no network fetch without a key and writes nothing to disk.
- Links: [YouTube Terms of Service](https://www.youtube.com/t/terms) · [Google Privacy Policy](https://policies.google.com/privacy).

## Uploads
- Users must confirm they own the footage or have permission to process it. The server rejects uploads without that confirmation.
- Files are treated as untrusted. The container signature is checked rather than the extension. ffprobe and OpenCV are invoked without a shell. Files are stored under opaque generated IDs (never the original filename). The artifact endpoint only serves whitelisted names inside the analysis folder, so path traversal is blocked. Uploads are rate-limited per client. There is no generic URL fetcher, so there is no SSRF surface.
- **Delete:** `DELETE /api/v1/videos/{id}` (the "Delete" button in the UI) removes the original upload, all derived artefacts and results.
- **Automatic retention clean-up:** the worker enforces the retention policy at start-up and then every `SPORTIQ_PURGE_INTERVAL_MINUTES` (default 10):
  - Original uploads older than `SPORTIQ_KEEP_ORIGINAL_HOURS` (default 24) are deleted, unless an analysis of that video is still queued or running. Finished results stay viewable; the dashboard switches to the OpenCV-rendered annotated preview once the original is gone.
  - Finished analyses (completed, failed or cancelled) older than `SPORTIQ_KEEP_RESULTS_DAYS` (default 7), measured from completion, are deleted with all their artefacts (results JSON, CSV, heatmaps, thumbnails, annotated preview).
  - A video record is removed once it has no stored original and no remaining analyses.
  - Setting either limit to `0` disables that rule.
  - The current policy is reported by `GET /health` under `retention`.

## People in the footage
- No face recognition, biometric identification, jersey OCR or cross-shot re-identification.
- Track IDs are local to one camera shot and do not identify anyone.
- SportIQ does not score, rank or rate people.
