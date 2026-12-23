"use client";

import { useState } from "react";
import { errorText, type AnalysisStatus } from "@/lib/api";
import { Card, ErrorNote, Spinner } from "../ui";

// Stages mirror what the worker actually reports. Cut detection, player detection
// and tracking run in one streaming pass over the frames, so they share a stage.
const STAGES = [
  { key: "queued", label: "Waiting for the worker" },
  { key: "inspecting", label: "Inspecting video" },
  { key: "analysing_frames", label: "Detecting camera cuts and players, tracking movement" },
  { key: "building_report", label: "Grouping kit colours and building the visual report" },
  { key: "rendering", label: "Rendering the broadcast view" },
];

export function Processing({ status, onCancel, onRetry }: { status: AnalysisStatus; onCancel: () => Promise<void>; onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The broadcast view can be switched off when the analysis is started; then there is no render stage.
  const stages = status.config?.enable_broadcast_render === false ? STAGES.filter((s) => s.key !== "rendering") : STAGES;
  const idx = stages.findIndex((s) => s.key === status.stage);
  const failed = status.status === "failed";
  const cancelled = status.status === "cancelled";
  const running = status.status === "queued" || status.status === "processing";

  const act = (fn: () => Promise<void>) => async () => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(errorText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <div aria-live="polite" className="space-y-5">
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-xl font-semibold tracking-tight">
            {failed ? "Analysis failed" : cancelled ? "Analysis cancelled" : running ? "Analysing your footage" : "Opening the results"}
          </h1>
          {!failed && !cancelled && <Spinner />}
        </div>
        <p className={failed ? "text-danger" : "text-muted"}>{status.message}</p>

        {running && (
          <>
            {status.progress_percent != null ? (
              <div className="h-2 overflow-hidden rounded bg-line" role="progressbar" aria-valuenow={Math.round(status.progress_percent)} aria-valuemin={0} aria-valuemax={100} aria-label="Analysis progress">
                <div className="h-full bg-lime transition-all duration-500" style={{ width: `${status.progress_percent}%` }} />
              </div>
            ) : (
              <p className="text-xs text-muted">Progress appears once the worker starts reading frames.</p>
            )}
            <ol className="space-y-2">
              {stages.map((s, i) => {
                const state = i < idx ? "done" : i === idx ? "current" : "todo";
                return (
                  <li key={s.key} className="flex items-center gap-3 text-sm">
                    <span
                      aria-hidden
                      className={`grid h-5 w-5 place-items-center rounded-full border text-[10px] ${
                        state === "done" ? "border-good bg-good/20 text-good" : state === "current" ? "border-lime text-lime" : "border-line text-muted"
                      }`}
                    >
                      {state === "done" ? "✓" : i + 1}
                    </span>
                    <span className={state === "todo" ? "text-muted" : ""}>{s.label}</span>
                    <span className="sr-only">{state === "done" ? "(done)" : state === "current" ? "(in progress)" : "(pending)"}</span>
                  </li>
                );
              })}
            </ol>
          </>
        )}

        <div className="flex flex-wrap gap-3">
          {running && (
            <button type="button" onClick={act(onCancel)} disabled={busy} className="rounded-xl border border-line px-4 py-2 text-sm hover:border-danger hover:text-danger disabled:opacity-50">
              Cancel analysis
            </button>
          )}
          {(failed || cancelled) && (
            <button type="button" onClick={act(onRetry)} disabled={busy} className="rounded-xl bg-lime px-4 py-2 text-sm font-semibold text-ink hover:bg-lime-dim disabled:opacity-50">
              Retry analysis
            </button>
          )}
        </div>
        {error && <ErrorNote>{error}</ErrorNote>}
        {running && <p className="text-xs text-muted">You can refresh or leave this page; the job keeps running on the server.</p>}
      </div>
    </Card>
  );
}
