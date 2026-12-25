"use client";

import { apiUrl, fmtSeconds, type Results } from "@/lib/api";
import { insightsFrom, noRunsText, runDetails, runLabel, runMore, runsFrom, teamMoments } from "@/lib/runs";
import { kitNames, type Squads } from "@/lib/squad";
import { Card, InfoTip, SectionTitle } from "../ui";

/** The runs painted on the grass, and the speeds that could be measured (Amendments 23 to 27). Calibrated shots only. */
export function RunsView({ results, squads, onCalibrate, onNameTeams, onSeek }: { results: Results; squads: Squads; onNameTeams: () => void; onCalibrate: () => void; onSeek: (t: number, trackId?: string) => void }) {
  const metric = results.metrics.runs;
  if (!metric) return null; // an analysis from before this feature
  const video = apiUrl(results.artifacts.runs_view_url);
  const names = kitNames(squads);
  const unnamed = !squads.team_a.team.trim() || !squads.team_b.team.trim();
  const runs = runsFrom(metric);
  const moments = teamMoments(results.metrics.moments, names);
  const insights = insightsFrom(results.metrics.insights, names);
  const failed = results.runs_view?.status === "failed" || results.runs_view?.status === "writer_unavailable";
  const needsPitch = ["requires_pitch_calibration", "requires_checked_calibration", "requires_closer_calibration"].includes(metric.status ?? "");

  return (
    <Card className="overflow-hidden">
      <SectionTitle
        aside={
          <InfoTip text="Only for shots with a pitch calibration. A speed is the average over the fastest 1.6 seconds of a track segment. It is left out when positions are missing, uneven or impossible, or when the calibration can't be checked. It is not a player's top speed in the match." />
        }
      >
        Runs
      </SectionTitle>
      {video && (
        <video src={video} controls playsInline preload="metadata" aria-label="Runs painted on the pitch" className="mb-3 aspect-video w-full rounded-lg border border-line bg-black" />
      )}
      {failed && <p className="mb-3 text-sm text-muted">The runs video could not be made for this clip. All other results are unaffected.</p>}
      {runs.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {runs.map((r) => (
            <li key={r.track_id}>
              <button type="button" onClick={() => onSeek(r.start_seconds, r.track_id)} className="flex w-full items-baseline justify-between gap-3 rounded-lg border border-line px-3 py-2 text-left text-sm hover:border-lime">
                <span>
                  {runLabel(r, names)}
                  <span className="block text-xs text-muted">from {fmtSeconds(r.start_seconds)}</span>
                  {runDetails(r) && <span className="block text-xs text-muted">{runDetails(r)}</span>}
                  {runMore(r) && <span className="block text-xs text-muted">{runMore(r)}</span>}
                </span>
                <span className="tabular shrink-0 font-semibold">{r.speed_kmh} km/h</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">{noRunsText(metric.status)}</p>
      )}
      {runs.length > 0 && (
        <p className="mt-3 text-xs text-muted">
          Averages over 1.6 seconds, one per track segment. One player can have several segments. People SportIQ missed have no ring and no speed.
        </p>
      )}
      {insights.length > 0 && (
        <div className="mt-4">
          <h3 className="mb-2 text-sm font-semibold">What stands out</h3>
          <ul className="grid gap-2 sm:grid-cols-2">
            {insights.map((i) => (
              <li key={i.text}>
                <button type="button" onClick={() => onSeek(i.timestamp_seconds)} className="h-full w-full rounded-lg border border-line px-3 py-2 text-left text-sm hover:border-lime">
                  {i.text}
                  <span className="block text-xs text-muted">
                    {i.detail} From {fmtSeconds(i.timestamp_seconds)}.
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {moments.length > 0 && (
        <div className="mt-4">
          <h3 className="mb-2 text-sm font-semibold">Busiest moments</h3>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {moments.map((m) => (
              <li key={m.kit + m.text}>
                <button type="button" onClick={() => onSeek(m.timestamp_seconds)} className="w-full rounded-lg border border-line px-3 py-2 text-left text-sm hover:border-lime">
                  {m.text}
                  <span className="block text-xs text-muted">
                    {m.kit}, at {fmtSeconds(m.timestamp_seconds)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">Counted from the people SportIQ followed. Anyone it missed would make the real number higher.</p>
        </div>
      )}
      {unnamed && (runs.length > 0 || moments.length > 0) && (
        <button type="button" onClick={onNameTeams} className="no-print mt-3 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime">
          Name the teams
        </button>
      )}
      {needsPitch && (
        <button type="button" onClick={onCalibrate} className="no-print mt-3 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime">
          Mark the pitch
        </button>
      )}
    </Card>
  );
}
