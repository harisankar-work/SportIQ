"use client";

import dynamic from "next/dynamic";
import { use } from "react";

// Client-only: the data is fetched by the browser straight from StatsBomb.
const MatchExplorer = dynamic(() => import("./MatchExplorer").then((m) => m.MatchExplorer), {
  ssr: false,
  loading: () => <p className="mx-auto max-w-3xl px-4 py-10 text-muted">Loading match…</p>,
});

export function MatchView({ params }: { params: Promise<{ competitionId: string; seasonId: string; matchId: string }> }) {
  const p = use(params);
  return <MatchExplorer key={p.matchId} competitionId={p.competitionId} seasonId={p.seasonId} matchId={p.matchId} />;
}
