import { Suspense } from "react";
import { MatchView } from "@/components/matches/MatchView";

export default function MatchPage({ params }: PageProps<"/matches/[competitionId]/[seasonId]/[matchId]">) {
  return (
    <Suspense fallback={<p className="mx-auto max-w-3xl px-4 py-10 text-muted">Loading match…</p>}>
      <MatchView params={params} />
    </Suspense>
  );
}
