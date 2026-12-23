"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { formatAgo, formatDuration, isActive, statusInfo, type AnalysisListItem, type StatusTone } from "@/lib/recent";
import { Spinner } from "./ui";

const PAGE = 8;
const POLL_MS = 5000;

const TONE: Record<StatusTone, string> = {
  good: "bg-good",
  warn: "bg-limited",
  busy: "bg-lime animate-pulse",
  bad: "bg-danger",
  muted: "bg-unavail",
};

export function RecentAnalyses() {
  const [items, setItems] = useState<AnalysisListItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [shown, setShown] = useState(PAGE);
  const [error, setError] = useState<string | null>(null);

  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    api.listAnalyses(shown, 0).then(
      (r) => {
        if (!live) return;
        setItems(r.analyses);
        setTotal(r.total);
        setError(null);
      },
      (e: unknown) => {
        if (live) setError(e instanceof Error && e.message !== "Failed to fetch" ? e.message : "unreachable");
      },
    );
    return () => {
      live = false;
    };
  }, [shown, tick]);

  // Keep queued/processing rows up to date until they finish.
  const anyActive = !!items?.some((a) => isActive(a.status));
  useEffect(() => {
    if (!anyActive) return;
    const t = setInterval(() => setTick((n) => n + 1), POLL_MS);
    return () => clearInterval(t);
  }, [anyActive]);

  return (
    <section aria-labelledby="recent" className="border-t border-line/70 py-12">
      <div className="mb-4 flex items-baseline justify-between gap-4">
        <h2 id="recent" className="text-2xl font-semibold tracking-tight">Recent analyses</h2>
        {items && total > 0 && (
          <span className="flex flex-wrap justify-end gap-x-4 text-sm text-muted">
            {total} stored on this computer
            {total > 1 && <Link href="/compare" className="text-lime underline">Compare two</Link>}
          </span>
        )}
      </div>

      {error === "unreachable" && (
        <p className="rounded-2xl border border-line bg-panel/70 p-5 text-sm text-muted">
          The SportIQ analysis service is not reachable, so past analyses can&apos;t be listed. Start it on port 8000 (see README).
        </p>
      )}
      {error && error !== "unreachable" && (
        <p className="rounded-2xl border border-line bg-panel/70 p-5 text-sm text-muted">Could not load past analyses: {error}</p>
      )}
      {!error && items === null && (
        <p className="flex items-center gap-2 text-sm text-muted"><Spinner /> Loading past analyses…</p>
      )}
      {!error && items?.length === 0 && (
        <p className="rounded-2xl border border-line bg-panel/70 p-5 text-sm text-muted">
          No analyses yet. Upload a video or run the demo, and it will appear here.
        </p>
      )}

      {!error && items && items.length > 0 && (
        <>
          <ul className="divide-y divide-line/70 overflow-hidden rounded-2xl border border-line bg-panel/70">
            {items.map((a) => {
              const s = statusInfo(a.status);
              const dur = formatDuration(a.duration_seconds);
              return (
                <li key={a.analysis_id}>
                  <Link
                    href={`/analysis/${a.analysis_id}`}
                    className="flex items-center gap-4 px-5 py-3 hover:bg-panel-2 focus-visible:bg-panel-2"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium" title={a.filename}>{a.filename}</span>
                      <span className="mt-0.5 flex items-center gap-2 text-sm text-muted">
                        <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${TONE[s.tone]}`} />
                        {s.label}
                      </span>
                    </span>
                    {dur && <span className="shrink-0 font-mono text-sm text-muted">{dur}</span>}
                    <span className="w-20 shrink-0 text-right text-sm text-muted">{formatAgo(a.created_at)}</span>
                    <span aria-hidden className="text-muted">→</span>
                  </Link>
                </li>
              );
            })}
          </ul>
          {total > items.length && (
            <button
              type="button"
              onClick={() => setShown((n) => n + PAGE)}
              className="mt-3 rounded-xl border border-line bg-panel-2 px-4 py-2 text-sm hover:border-lime"
            >
              Show {Math.min(PAGE, total - items.length)} more
            </button>
          )}
        </>
      )}
    </section>
  );
}
