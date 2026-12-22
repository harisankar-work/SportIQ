import { Suspense } from "react";
import { AnalysisView } from "@/components/analysis/AnalysisView";

export default function AnalysisPage({ params }: PageProps<"/analysis/[analysisId]">) {
  return (
    <Suspense fallback={<p className="mx-auto max-w-3xl px-4 py-10 text-muted">Loading analysis…</p>}>
      <AnalysisView params={params} />
    </Suspense>
  );
}
