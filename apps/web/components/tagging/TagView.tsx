"use client";

import dynamic from "next/dynamic";
import { use } from "react";

// Client-only: tags live in browser storage and the player is YouTube's iframe.
const Tagger = dynamic(() => import("./Tagger").then((m) => m.Tagger), {
  ssr: false,
  loading: () => <p className="mx-auto max-w-3xl px-4 py-10 text-muted">Loading tagger…</p>,
});

export function TagView({ params }: { params: Promise<{ videoId: string }> }) {
  const { videoId } = use(params);
  return <Tagger key={videoId} videoId={videoId} />;
}
