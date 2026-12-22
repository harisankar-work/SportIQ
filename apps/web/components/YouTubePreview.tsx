"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api, fmtSeconds, type YouTubeResolve } from "@/lib/api";
import { parseYouTubeUrl } from "@/lib/youtube";
import { ErrorNote, Spinner } from "./ui";

/**
 * YouTube link -> official embedded player (privacy-enhanced youtube-nocookie domain).
 * Preview only: nothing is downloaded, captured or analysed from YouTube.
 */
export function YouTubePreview() {
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [resolved, setResolved] = useState<YouTubeResolve | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setResolved(null);
    const local = parseYouTubeUrl(url);
    if (!local.ok) {
      setError(local.error);
      return;
    }
    setLoading(true);
    try {
      const r = await api.resolveYouTube(url);
      if (!r.valid) setError(r.message);
      else setResolved(r);
    } catch {
      // Backend offline: the official embed still works from the locally parsed ID.
      const start = local.startSeconds ? `?start=${local.startSeconds}` : "";
      setResolved({
        valid: true,
        video_id: local.videoId,
        embed_url: `https://www.youtube-nocookie.com/embed/${local.videoId}${start}`,
        watch_url: `https://www.youtube.com/watch?v=${local.videoId}`,
        start_seconds: local.startSeconds,
        metadata: { title: null, channel_title: null, duration_seconds: null, thumbnail_url: null },
        analysis_mode: "preview_only",
        message: "YouTube preview is available. To run computer-vision analysis, upload a copy you are authorised to process.",
      });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={onSubmit} className="flex flex-col gap-2 sm:flex-row" noValidate>
        <label htmlFor="yt-url" className="sr-only">YouTube video URL</label>
        <input
          id="yt-url"
          type="url"
          inputMode="url"
          autoComplete="off"
          placeholder="Paste a YouTube link, e.g. https://youtu.be/…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          aria-invalid={!!error}
          aria-describedby="yt-note"
          className="min-w-0 flex-1 rounded-xl border border-line bg-ink/70 px-4 py-3 text-sm placeholder:text-muted/70 focus:border-lime focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading || !url.trim()}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-lime px-5 py-3 text-sm font-semibold text-ink hover:bg-lime-dim disabled:opacity-50"
        >
          {loading && <Spinner />} Preview video
        </button>
      </form>
      <p id="yt-note" className="text-xs text-muted">
        YouTube links are <strong className="text-text">preview-only</strong>: SportIQ plays them through the official YouTube player and never downloads them.
        To analyse footage, <Link href="/analyse" className="text-lime underline">upload a video you are authorised to process</Link>.
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      {resolved?.embed_url && (
        <div className="overflow-hidden rounded-2xl border border-line bg-panel">
          <div className="aspect-video w-full bg-ink">
            <iframe
              className="h-full w-full"
              src={resolved.embed_url}
              title={resolved.metadata.title ?? "YouTube video preview"}
              allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              referrerPolicy="strict-origin-when-cross-origin"
              allowFullScreen
            />
          </div>
          <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <span className="mb-1 inline-block rounded-full border border-limited/40 bg-limited/10 px-2 py-0.5 text-[11px] font-medium text-limited">
                Preview only
              </span>
              <p className="truncate text-sm font-medium">{resolved.metadata.title ?? `YouTube video ${resolved.video_id}`}</p>
              <p className="text-xs text-muted">
                {[resolved.metadata.channel_title, resolved.metadata.duration_seconds != null ? fmtSeconds(resolved.metadata.duration_seconds) : null]
                  .filter(Boolean)
                  .join(" · ") || "Title and channel appear here when a YouTube Data API key is configured on the server."}
              </p>
            </div>
            <Link href="/analyse" className="shrink-0 rounded-xl border border-lime px-4 py-2 text-center text-sm font-medium text-lime hover:bg-lime hover:text-ink">
              Upload an authorised video file to analyse
            </Link>
          </div>
          <p className="border-t border-line px-4 py-3 text-xs text-muted">{resolved.message}</p>
        </div>
      )}
    </div>
  );
}
