"use client";

import { use, useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Dashboard } from "@/components/analysis/Dashboard";
import { Processing } from "@/components/analysis/Processing";
import { ErrorNote } from "@/components/ui";
import { api, ApiError, type AnalysisStatus, type Results } from "@/lib/api";

const DONE = new Set(["completed", "completed_with_limitations"]);
const TERMINAL = new Set([...DONE, "failed", "cancelled"]);

export function AnalysisView({ params }: { params: Promise<{ analysisId: string }> }) {
  const { analysisId } = use(params);
  const router = useRouter();
  const [status, setStatus] = useState<AnalysisStatus | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Poll the worker's real job state. Survives refresh: state lives on the server.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    async function tick() {
      try {
        const s = await api.status(analysisId);
        if (cancelled) return;
        setStatus(s);
        setError(null);
        if (DONE.has(s.status)) {
          const r = await api.results(analysisId);
          if (!cancelled) setResults(r);
          return;
        }
        if (TERMINAL.has(s.status)) return;
      } catch (e) {
        if (cancelled) return;
        if (e instanceof ApiError && (e.status === 404 || e.status === 410)) {
          // Gone for good (deleted by the user or by the retention policy): stop polling.
          setStatus(null);
          setError(`${e.message} Analyses and uploads are removed automatically after the retention period, or when deleted.`);
          return;
        }
        setError(e instanceof Error ? (e.message === "Failed to fetch" ? "Lost connection to the analysis service. Retrying…" : e.message) : "Error");
      }
      timer = setTimeout(tick, 1000);
    }
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [analysisId]);

  const cancel = useCallback(async () => setStatus(await api.cancel(analysisId)), [analysisId]);
  const retry = useCallback(async () => {
    const r = await api.retry(analysisId);
    router.push(`/analysis/${r.analysis_id}`);
  }, [analysisId, router]);

  if (results) return <Dashboard results={results} />;

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-10">
      <Link href="/analyse" className="text-sm text-muted hover:text-text">← New analysis</Link>
      {error && <ErrorNote>{error}</ErrorNote>}
      {status ? <Processing status={status} onCancel={cancel} onRetry={retry} /> : !error && <p className="text-muted">Loading analysis…</p>}
    </div>
  );
}
