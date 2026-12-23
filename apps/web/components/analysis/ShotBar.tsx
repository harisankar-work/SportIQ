import { fmtSeconds, type Shot } from "@/lib/api";
import type { Marker } from "@/lib/markers";
import { SHOT_TYPE_LABEL } from "@/lib/shots";
import { MarkerPins } from "./EventMarkers";

const colour = (q: string) => (q === "good" ? "bg-good/70" : q === "limited" ? "bg-limited/70" : "bg-unavail/40");

/** The shots of a clip as one bar, with the user's event markers above it and the playhead on it. */
export function ShotBar({ shots, markers, duration, time, onSeek }: { shots: Shot[]; markers: Marker[]; duration: number; time: number; onSeek: (t: number) => void }) {
  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold">Shot timeline</h3>
        <span className="flex gap-3 text-[11px] text-muted">
          <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-sm bg-good/70" />Usable</span>
          <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-sm bg-limited/70" />Limited</span>
          <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-sm bg-unavail/40" />Excluded</span>
        </span>
      </div>
      <MarkerPins markers={markers} duration={duration} onSeek={onSeek} />
      <div className="relative flex h-9 overflow-hidden rounded-lg border border-line">
        {shots.map((s) => (
          <button
            key={s.shot_id}
            type="button"
            onClick={() => onSeek(s.start_seconds + 0.01)}
            style={{ width: `${(s.duration_seconds / duration) * 100}%` }}
            className={`${colour(s.quality)} border-r border-ink/60 text-[10px] font-medium text-ink last:border-r-0 hover:brightness-110`}
            aria-label={`${s.shot_id}: ${SHOT_TYPE_LABEL[s.shot_type]}, ${fmtSeconds(s.start_seconds)} to ${fmtSeconds(s.end_seconds)}, ${s.quality}`}
            title={`${s.shot_id} · ${SHOT_TYPE_LABEL[s.shot_type]}`}
          >
            {s.duration_seconds / duration > 0.08 ? s.shot_id.replace("shot_", "#") : ""}
          </button>
        ))}
        <span aria-hidden className="pointer-events-none absolute inset-y-0 w-0.5 bg-lime" style={{ left: `${Math.min(100, (time / duration) * 100)}%` }} />
      </div>
    </div>
  );
}
