"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { ErrorNote, Spinner } from "./ui";

export function DemoButton({ className = "" }: { className?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const video = await api.createDemo();
      // The demo clip ships its own known pitch geometry, so the mini-map works out of the box.
      const a = await api.startAnalysis(video.video_id, { sample_fps: 5, enable_team_clustering: true, ...(video.suggested_config ?? {}) });
      router.push(`/analysis/${a.analysis_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the demo.");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <button
        type="button"
        onClick={run}
        disabled={busy}
        className={`inline-flex items-center gap-2 rounded-xl border border-line bg-panel-2 px-4 py-2.5 text-sm font-medium hover:border-lime disabled:opacity-60 ${className}`}
      >
        {busy ? <Spinner /> : <span aria-hidden>▶</span>}
        {busy ? "Preparing demo clip…" : "Run the demo analysis"}
      </button>
      {error && <ErrorNote>{error === "Failed to fetch" ? "The SportIQ analysis service is not reachable. Start it on port 8000 (see README)." : error}</ErrorNote>}
    </div>
  );
}
