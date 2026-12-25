"use client";

import { useState, type ChangeEvent } from "react";
import type { Results } from "@/lib/api";
import { download } from "@/lib/download";
import { MAX_MARKERS, MAX_MARKER_NOTE, markersToCSV, momentContext, newMarkerSet, parseMarkers, removeMarker, updateMarker, type Marker, type MarkerSet } from "@/lib/markers";
import { afterMarker } from "@/lib/runs";
import { kitNames, type Squads } from "@/lib/squad";
import { EVENTS, eventInfo, fmtClock, type EventType } from "@/lib/tags";
import { Card, ErrorNote, SectionTitle } from "../ui";

/** Buttons under the player that mark the moment it is showing (Amendment 16). */
export function MarkerBar({ time, full, last, onAdd, onUndo }: {
  time: number;
  full: boolean;
  last: Marker | null; // the marker just added, while it can still be undone
  onAdd: (type: EventType) => void;
  onUndo: () => void;
}) {
  return (
    <div className="no-print">
      <h3 className="mb-2 text-sm font-semibold">Mark what happens at <span className="tabular text-lime">{fmtClock(time)}</span></h3>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Add an event marker at the current time">
        {EVENTS.map((e) => (
          <button key={e.type} type="button" disabled={full} onClick={() => onAdd(e.type)}
            className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs hover:border-lime disabled:opacity-50">
            <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: e.color }} />
            {e.label}
          </button>
        ))}
      </div>
      <p className="mt-2 min-h-5 text-xs text-muted" role="status">
        {full ? `That's the most one video takes (${MAX_MARKERS} markers).` : last ? (
          <>
            {eventInfo(last.type).label} marked at {fmtClock(last.t)}.{" "}
            <button type="button" onClick={onUndo} className="text-lime underline">Undo</button>
          </>
        ) : null}
      </p>
    </div>
  );
}

/** Markers as pins over the shot timeline. */
export function MarkerPins({ markers, duration, onSeek }: { markers: Marker[]; duration: number; onSeek: (t: number) => void }) {
  if (markers.length === 0) return null;
  return (
    <div className="relative mb-1 h-6" role="group" aria-label="Event markers you added">
      {markers.map((m) => {
        const e = eventInfo(m.type);
        const text = `${e.label} at ${fmtClock(m.t)}${m.note ? `: ${m.note}` : ""}`;
        return (
          <button key={m.id} type="button" onClick={() => onSeek(m.t)} title={`${text} (added by you)`} aria-label={`Go to ${text}`}
            style={{ left: `${Math.min(100, (m.t / duration) * 100)}%`, background: e.color }}
            className="absolute top-0 grid h-5 w-5 -translate-x-1/2 place-items-center rounded-full border border-ink text-[10px] font-bold text-ink hover:z-10 hover:scale-110 focus-visible:z-10">
            {e.key.toUpperCase()}
          </button>
        );
      })}
    </div>
  );
}

/** The user's markers as an editable list, with what the analysis has at each moment. */
export function MarkerList({ results, squads, set, onChange, onSeek }: { results: Results; squads: Squads; set: MarkerSet; onChange: (s: MarkerSet) => void; onSeek: (t: number) => void }) {
  const [error, setError] = useState<string | null>(null);
  const duration = results.source.duration_seconds;
  const patch = (id: string, p: Partial<Omit<Marker, "id">>) => onChange(updateMarker(set, id, p, duration));

  async function onImport(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    setError(null);
    if (!file) return;
    if (file.size > 1_000_000) return setError("That file is too large for a marker export.");
    const r = parseMarkers(await file.text(), results.video_id, duration);
    if (!r.ok) return setError(r.error);
    const warnings = [
      r.otherVideo ? "These markers were made on a different upload. Use them only if it is the same clip." : "",
      set.markers.length ? `This replaces your ${set.markers.length} current marker${set.markers.length === 1 ? "" : "s"}.` : "",
    ].filter(Boolean);
    if (warnings.length && !window.confirm(`${warnings.join(" ")} Import ${r.set.markers.length} markers?`)) return;
    onChange(r.set);
  }

  function clearAll() {
    if (window.confirm("Delete all your markers on this video from this browser? This can't be undone unless you exported them.")) onChange(newMarkerSet(results.video_id));
  }

  const button = "rounded-lg border border-line px-3 py-1.5 hover:border-lime disabled:opacity-50";
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">Added by you</span>}>Event markers</SectionTitle>
      {set.markers.length === 0 ? (
        <p className="text-sm text-muted">No markers yet. Pause the video at a goal, shot, corner or free kick and press its button under the player.</p>
      ) : (
        <ul className="max-h-96 space-y-1.5 overflow-y-auto pr-1 print:max-h-none">
          {set.markers.map((m) => {
            const e = eventInfo(m.type);
            const c = momentContext(results.shots, results.tracks, m.t, results.analysis.sample_fps);
            const after = afterMarker(results.metrics.moments, results.shots, m.t, kitNames(squads));
            const name = `${e.label} at ${fmtClock(m.t)}`;
            return (
              <li key={m.id} className="rounded-lg border border-line p-2 text-sm">
                <div className="flex items-center gap-2">
                  <button type="button" onClick={() => onSeek(m.t)} className="tabular text-lime hover:underline" aria-label={`Go to ${name}`}>{fmtClock(m.t)}</button>
                  <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: e.color }} />
                  <span className="font-medium">{e.label}</span>
                  <span className="no-print ml-auto flex items-center gap-2 text-xs text-muted">
                    <button type="button" onClick={() => patch(m.id, { t: m.t - 1 })} className="hover:text-text" aria-label={`Move ${name} one second earlier`}>−1s</button>
                    <button type="button" onClick={() => patch(m.id, { t: m.t + 1 })} className="hover:text-text" aria-label={`Move ${name} one second later`}>+1s</button>
                    <button type="button" onClick={() => onChange(removeMarker(set, m.id))} className="hover:text-danger" aria-label={`Delete ${name}`}>✕</button>
                  </span>
                </div>
                {c && (
                  <p className="mt-1 text-xs text-muted">
                    Shot {c.shot}: {c.used ? `${c.segments} track segment${c.segments === 1 ? "" : "s"} on screen` : "left out of the analysis"}
                  </p>
                )}
                {after && (
                  <div className="mt-1 text-xs">
                    <p className="text-muted">Seen in the {after.seconds} s after it:</p>
                    {after.kits.map((k) => (
                      <p key={k.kit}>
                        <span className="font-medium">{k.kit}</span>: {k.text}
                      </p>
                    ))}
                  </div>
                )}
                <input value={m.note} maxLength={MAX_MARKER_NOTE} placeholder="Note (optional)" aria-label={`Note for ${name}`}
                  onChange={(ev) => patch(m.id, { note: ev.target.value })}
                  className={`mt-1.5 w-full rounded border border-line bg-ink px-2 py-1 text-xs ${m.note ? "" : "print:hidden"}`} />
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">SportIQ does not detect events. Markers are your own, stay in this browser, and are kept when you re-run this video.</p>
      {set.markers.some((m) => afterMarker(results.metrics.moments, results.shots, m.t)) && (
        <p className="mt-1 text-xs text-muted">Counted from the people SportIQ followed. Anyone it missed would make the real number higher.</p>
      )}
      <div className="no-print mt-3 flex flex-wrap gap-2 text-xs">
        <button type="button" disabled={!set.markers.length} onClick={() => download("sportiq-markers.csv", markersToCSV(set), "text/csv")} className={button}>Export CSV</button>
        <button type="button" disabled={!set.markers.length} onClick={() => download("sportiq-markers.json", JSON.stringify(set, null, 2), "application/json")} className={button}>Export JSON</button>
        <label className={`cursor-pointer has-focus-visible:outline-2 has-focus-visible:outline-lime ${button}`}>
          Import JSON
          <input type="file" accept="application/json,.json" onChange={onImport} className="sr-only" />
        </label>
        <button type="button" disabled={!set.markers.length} onClick={clearAll} className={`text-muted hover:text-danger ${button}`}>Delete all</button>
      </div>
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
    </Card>
  );
}
