import { MatchPicker } from "@/components/matches/MatchPicker";

export const metadata = { title: "Real match analysis · SportIQ" };

export default function MatchesPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-10">
      <div className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-lime">Real match data</p>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Pick a match. Get the analysis. No clicking.</h1>
        <p className="text-muted">
          Shot maps, xG race, passing networks and pressing maps for World Cups, Euros, Messi&apos;s Barcelona and more, built from professional event data that StatsBomb publishes for free. Paste the YouTube highlights to watch alongside.
        </p>
      </div>
      <MatchPicker />
    </div>
  );
}
