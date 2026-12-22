"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { parseYouTubeUrl } from "@/lib/youtube";
import { ErrorNote } from "./ui";

/**
 * YouTube link -> manual tagging page. The video plays in YouTube's official
 * embedded player; SportIQ only records the times the user tags.
 */
export function YouTubeTagStart({ compact = false }: { compact?: boolean }) {
  const router = useRouter();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const r = parseYouTubeUrl(url);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setError(null);
    router.push(`/tag/${r.videoId}${r.startSeconds ? `?t=${r.startSeconds}` : ""}`);
  }

  return (
    <div className="space-y-3">
      <form onSubmit={onSubmit} className="flex flex-col gap-2 sm:flex-row" noValidate>
        <label htmlFor="yt-url" className="sr-only">YouTube video URL</label>
        <input
          id="yt-url"
          type="url"
          inputMode="url"
          autoComplete="off"
          placeholder="Paste a YouTube match link, e.g. https://youtu.be/…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          aria-invalid={!!error}
          aria-describedby="yt-note"
          className="min-w-0 flex-1 rounded-xl border border-line bg-ink/70 px-4 py-3 text-sm placeholder:text-muted/70 focus:border-lime focus:outline-none"
        />
        <button type="submit" disabled={!url.trim()} className="rounded-xl bg-lime px-5 py-3 text-sm font-semibold text-ink hover:bg-lime-dim disabled:opacity-50">
          Start tagging
        </button>
      </form>
      {!compact && (
        <p id="yt-note" className="text-xs text-muted">
          The video plays in YouTube&apos;s own player. SportIQ never downloads or analyses YouTube videos; it records the moments you tag, and saves them in this browser.
        </p>
      )}
      {error && <ErrorNote>{error}</ErrorNote>}
    </div>
  );
}
