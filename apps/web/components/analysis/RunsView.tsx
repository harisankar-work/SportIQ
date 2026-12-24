"use client";

import { apiUrl, fmtSeconds, type Results } from "@/lib/api";
import { noRunsText, runLabel, runsFrom } from "@/lib/runs";
import { Card, InfoTip, SectionTitle } from "../ui";

/** The runs painted on the grass, and the speeds that could be measured (Amendment 23). Calibrated shots only. */
export function RunsView({ results, onCalibrate, onSeek }: { results: Results; onCalibrate: () => void; onSeek: (t: number, trackId: string) => void }) {
  const metric = results.metrics.runs;
  if (!metric) return null; // an analysis from before this feature
  const video = apiUrl(results.artifacts.runs_view_url);
  const runs = runsFrom(metric);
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
                  {runLabel(r)}
                  <span className="block text-xs text-muted">from {fmtSeconds(r.start_seconds)}</span>
                </span>
                <span className="tabular font-semibold">{r.speed_kmh} km/h</span>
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
      {needsPitch && (
        <button type="button" onClick={onCalibrate} className="no-print mt-3 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime">
          Mark the pitch
        </button>
      )}
    </Card>
  );
}
