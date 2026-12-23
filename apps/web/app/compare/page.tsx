import { Suspense } from "react";
import { CompareView } from "@/components/compare/CompareView";

export default function ComparePage() {
  return (
    <Suspense fallback={<p className="mx-auto max-w-6xl px-4 py-10 text-muted">Loading…</p>}>
      <CompareView />
    </Suspense>
  );
}
