"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, apiUrl, fmtSeconds, type Results } from "@/lib/api";
import {
  MAX_KIT_PICKS, analysedFrames, busiestFrame, canSubmit, pickAdvice, pickCounts, togglePick, withKitPicks, type KitPick, type PickedKit,
} from "@/lib/kits";
import { Card, ErrorNote, SectionTitle, Spinner } from "../ui";

const PICK_COLOUR: Record<PickedKit, string> = { team_a: "#c4f141", team_b: "#60a5fa" };
const LETTER: Record<PickedKit, string> = { team_a: "A", team_b: "B" };

/**
 * Picking the two kits by hand (Amendment 14): pause the original upload on an analysed frame and click
 * players of each team. A new analysis measures their shirt colour from the video and puts every track
 * segment in the picked kit it is clearly closest to; anyone else stays unresolved.
 */
export function KitPicker({ results, open, onClose }: { results: Results; open: boolean; onClose: () => void }) {
  const router = useRouter();
  const shots = useMemo(() => results.shots.filter((s) => s.quality !== "unusable" && s.stable_tracks > 0), [results.shots]);
  const [shotId, setShotId] = useState<string | null>(shots[0]?.shot_id ?? null);
  const frames = useMemo(() => (shotId ? analysedFrames(results.tracks, shotId) : []), [results.tracks, shotId]);
  const [frameByShot, setFrameByShot] = useState<Record<string, number>>({});
  const idx = shotId ? (frameByShot[shotId] ?? busiestFrame(frames)) : -1;
  const frame = idx >= 0 ? frames[idx] ?? null : null;
  const [picks, setPicks] = useState<KitPick[]>([]);
  const [active, setActive] = useState<PickedKit>("team_a");
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [videoError, setVideoError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const team = results.metrics.team_activity;
  const usedPicks = team?.method === "user_kits";

  useEffect(() => {
    const v = videoRef.current;
    if (!open || !v || !frame) return;
    const seekTo = () => {
      v.pause();
      v.currentTime = frame.t + 0.001;
    };
    if (v.readyState >= 1) seekTo();
    else v.addEventListener("loadedmetadata", seekTo, { once: true });
    return () => v.removeEventListener("loadedmetadata", seekTo);
  }, [open, frame]);

  if (!open) return null;

  const counts = pickCounts(picks);
  const ready = canSubmit(picks);
  const advice = pickAdvice(picks);
  const shotNumber = (id: string) => results.shots.findIndex((s) => s.shot_id === id) + 1;
  const pickShot = (p: KitPick) => p.trackId.split("_track_")[0];
  const goFrame = (i: number) => shotId && setFrameByShot((m) => ({ ...m, [shotId]: Math.max(0, Math.min(frames.length - 1, i)) }));

  async function start(next: KitPick[]) {
    setBusy(true);
    setError(null);
    try {
      const status = await api.status(results.analysis_id);
      const a = await api.startAnalysis(results.video_id, withKitPicks(status.config ?? {}, next));
      router.push(`/analysis/${a.analysis_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the new analysis.");
      setBusy(false);
    }
  }

  const boxStyle = (b: [number, number, number, number]) =>
    size
      ? { left: `${(b[0] / size.w) * 100}%`, top: `${(b[1] / size.h) * 100}%`, width: `${((b[2] - b[0]) / size.w) * 100}%`, height: `${((b[3] - b[1]) / size.h) * 100}%` }
      : { display: "none" };

  return (
    <Card className="border-lime/40">
      <SectionTitle aside={<button type="button" onClick={onClose} className="text-sm text-muted hover:text-text">Close</button>}>
        Pick the kits
      </SectionTitle>
      <p className="mb-4 text-sm text-muted">
        Choose kit A or kit B, then click a player wearing that kit. Two or three players per kit, from different shots, work best.
        A new analysis measures their shirt colour from the video and puts each track segment in the kit it is clearly closest to.
        Referees, staff and anyone else stay unresolved unless they dress like a kit. Only shirt colour is used: no faces, names or identities.
      </p>

      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Shot to pick from">
        {shots.map((s) => (
          <button key={s.shot_id} role="tab" aria-selected={s.shot_id === shotId} onClick={() => setShotId(s.shot_id)}
            className={`rounded-md px-2.5 py-1 text-xs ${s.shot_id === shotId ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}>
            Shot {shotNumber(s.shot_id)} · {fmtSeconds(s.start_seconds)}
          </button>
        ))}
      </div>

      {shots.length === 0 ? (
        <p className="text-sm text-muted">No usable shot has track segments to pick from.</p>
      ) : videoError ? (
        <ErrorNote>The original upload is no longer stored, so players can&apos;t be picked on it. Upload it again to pick the kits.</ErrorNote>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1.7fr_1fr]">
          <div>
            <div className="relative select-none overflow-hidden rounded-lg border border-line bg-black">
              <video
                ref={videoRef}
                src={apiUrl(results.artifacts.source_video_url) ?? undefined}
                muted
                playsInline
                preload="auto"
                onLoadedMetadata={(e) => setSize({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight })}
                onError={() => setVideoError(true)}
                className="block w-full"
              />
              {frame?.boxes.map((b) => {
                const picked = picks.find((p) => p.t === frame.t && p.trackId === b.trackId);
                return (
                  <button
                    key={b.trackId}
                    type="button"
                    style={{ ...boxStyle(b.bbox), borderColor: picked ? PICK_COLOUR[picked.kit] : "rgba(255,255,255,0.75)" }}
                    className={`absolute rounded-sm border-2 ${picked ? "" : "border-dashed hover:bg-white/15"}`}
                    aria-label={picked ? `Picked for kit ${LETTER[picked.kit]}; click to change` : `Pick this player for kit ${LETTER[active]}`}
                    title={picked ? `Kit ${LETTER[picked.kit]}` : `Pick for kit ${LETTER[active]}`}
                    onClick={() => setPicks((prev) => togglePick(prev, frame.t, b, active))}
                  >
                    {picked && (
                      <span className="absolute -top-4 left-0 rounded px-1 text-[10px] font-bold text-ink" style={{ background: PICK_COLOUR[picked.kit] }}>
                        {LETTER[picked.kit]}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              <button type="button" disabled={idx <= 0} onClick={() => goFrame(idx - 1)} className="rounded border border-line px-2 py-0.5 hover:text-text disabled:opacity-40">← Frame</button>
              <input type="range" min={0} max={Math.max(0, frames.length - 1)} value={Math.max(0, idx)} onChange={(e) => goFrame(Number(e.target.value))}
                aria-label="Analysed frame" className="w-40 accent-lime" />
              <button type="button" disabled={idx >= frames.length - 1} onClick={() => goFrame(idx + 1)} className="rounded border border-line px-2 py-0.5 hover:text-text disabled:opacity-40">Frame →</button>
              <button type="button" onClick={() => goFrame(busiestFrame(frames))} className="rounded border border-line px-2 py-0.5 hover:text-text">Busiest frame</button>
              {frame && <span className="ml-auto">{fmtSeconds(frame.t)} · {frame.boxes.length} track segments</span>}
            </div>
          </div>

          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Kit to pick">
              {(["team_a", "team_b"] as PickedKit[]).map((k) => (
                <button key={k} type="button" role="radio" aria-checked={active === k} onClick={() => setActive(k)}
                  className={`rounded-lg border px-3 py-2 text-sm ${active === k ? "border-transparent text-ink" : "border-line text-muted hover:text-text"}`}
                  style={active === k ? { background: PICK_COLOUR[k] } : undefined}>
                  Kit {LETTER[k]} · {counts[k]} picked
                </button>
              ))}
            </div>
            <ul className="space-y-1 text-xs">
              {picks.map((p) => (
                <li key={`${p.t}-${p.trackId}`} className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm" style={{ background: PICK_COLOUR[p.kit] }} />
                    Kit {LETTER[p.kit]}: shot {shotNumber(pickShot(p))} at {fmtSeconds(p.t)}
                  </span>
                  <button type="button" onClick={() => setPicks((prev) => prev.filter((q) => q !== p))} className="text-muted hover:text-danger">Remove</button>
                </li>
              ))}
            </ul>
            <p className={`text-xs ${ready.ok ? "text-good" : "text-muted"}`}>
              {ready.ok ? `${picks.length} player${picks.length === 1 ? "" : "s"} picked: ready.` : ready.reason}
              {picks.length >= MAX_KIT_PICKS && ` That's the most one analysis takes (${MAX_KIT_PICKS}).`}
            </p>
            {advice && <p className="text-xs text-limited">{advice}</p>}
            {error && <ErrorNote>{error}</ErrorNote>}
            <button type="button" disabled={!ready.ok || busy} onClick={() => start(picks)}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-lime px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-50">
              {busy && <Spinner />} Re-run analysis with these kits
            </button>
            {usedPicks && (
              <button type="button" disabled={busy} onClick={() => start([])}
                className="w-full rounded-xl border border-line px-4 py-2 text-sm text-muted hover:text-text disabled:opacity-50">
                Re-run with automatic kit grouping instead
              </button>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}
