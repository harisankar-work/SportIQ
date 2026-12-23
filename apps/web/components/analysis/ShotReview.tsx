"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, apiUrl, fmtSeconds, type Results } from "@/lib/api";
import {
  SHOT_TYPES, SHOT_TYPE_LABEL, automaticChoice, automaticReason, canRerun, changedShots, currentChoice, sameChoice, toCorrections, withShotCorrections, withType,
  type ShotChoice,
} from "@/lib/shots";
import { Card, ErrorNote, SectionTitle, Spinner } from "../ui";

/**
 * Shot-by-shot review (Amendment 15): watch each shot, see why SportIQ used or skipped it, and correct it.
 * Nothing changes in this analysis; a new one applies the corrections and marks them as the user's.
 */
export function ShotReview({ results, open, onClose }: { results: Results; open: boolean; onClose: () => void }) {
  const router = useRouter();
  const shots = results.shots;
  const [index, setIndex] = useState(0);
  const [choices, setChoices] = useState<Record<string, ShotChoice>>({});
  const [videoError, setVideoError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const shot = shots[index];

  // Show the start of the selected shot, whenever another one is selected.
  useEffect(() => {
    const v = videoRef.current;
    if (!open || !v || !shot) return;
    const seekTo = () => {
      v.pause();
      v.currentTime = shot.start_seconds + 0.01;
    };
    if (v.readyState >= 1) seekTo();
    else v.addEventListener("loadedmetadata", seekTo, { once: true });
    return () => v.removeEventListener("loadedmetadata", seekTo);
  }, [open, shot]);

  if (!open || !shot) return null;

  const choice = choices[shot.shot_id] ?? currentChoice(shot);
  const auto = automaticChoice(shot);
  // A cut is found on the first analysed frame after it, so the shot's own picture can end one step earlier.
  const lastFrame = Math.max(shot.start_seconds, shot.end_seconds - 1 / results.analysis.sample_fps - 0.02);
  const changed = changedShots(shots, choices);
  const ready = canRerun(shots, choices);
  const set = (c: ShotChoice) => setChoices((m) => ({ ...m, [shot.shot_id]: c }));

  function playShot() {
    const v = videoRef.current;
    if (!v) return;
    if (v.currentTime < shot.start_seconds || v.currentTime >= lastFrame - 0.1) v.currentTime = shot.start_seconds + 0.01;
    void v.play();
  }

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const status = await api.status(results.analysis_id);
      const a = await api.startAnalysis(results.video_id, withShotCorrections(status.config ?? {}, toCorrections(shots, choices)));
      router.push(`/analysis/${a.analysis_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the new analysis.");
      setBusy(false);
    }
  }

  return (
    <Card className="border-lime/40">
      <SectionTitle aside={<button type="button" onClick={onClose} className="text-sm text-muted hover:text-text">Close</button>}>
        Review the shots
      </SectionTitle>
      <p className="mb-4 text-sm text-muted">
        SportIQ decides from the share of grass in the picture whether a shot is match play, and it can be wrong: a ceremony on the pitch looks like a wide view.
        Leave out shots that aren&apos;t play, bring back ones it skipped, or fix a type, then re-run. The new results mark every shot you changed.
      </p>

      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Shot to review">
        {shots.map((s, i) => {
          const c = choices[s.shot_id] ?? currentChoice(s);
          const isChanged = !sameChoice(c, currentChoice(s));
          return (
            <button key={s.shot_id} type="button" role="tab" aria-selected={i === index} onClick={() => setIndex(i)}
              className={`rounded-md px-2.5 py-1 text-xs ${i === index ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}>
              <span className={c.use ? "" : "line-through"}>Shot {i + 1}</span>
              <span className="sr-only">{c.use ? ", used" : ", left out"}</span>
              {isChanged && <span> · changed</span>}
            </button>
          );
        })}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.7fr_1fr]">
        <div>
          {videoError ? (
            <ErrorNote>The original upload is no longer stored, so a new analysis can&apos;t be started from it. Upload it again to correct its shots.</ErrorNote>
          ) : (
            <video
              ref={videoRef}
              src={apiUrl(results.artifacts.source_video_url) ?? undefined}
              muted
              playsInline
              preload="auto"
              onTimeUpdate={(e) => {
                const v = e.currentTarget;
                if (v.paused || v.currentTime < lastFrame) return;
                v.pause();
                v.currentTime = lastFrame;
              }}
              onError={() => setVideoError(true)}
              className="block w-full rounded-lg border border-line bg-black"
            />
          )}
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
            <button type="button" disabled={index === 0} onClick={() => setIndex(index - 1)} className="rounded border border-line px-2 py-0.5 hover:text-text disabled:opacity-40">← Previous shot</button>
            <button type="button" disabled={videoError} onClick={playShot} className="rounded border border-line px-2 py-0.5 hover:text-text disabled:opacity-40">Play this shot</button>
            <button type="button" disabled={index === shots.length - 1} onClick={() => setIndex(index + 1)} className="rounded border border-line px-2 py-0.5 hover:text-text disabled:opacity-40">Next shot →</button>
            <span className="ml-auto">
              Shot {index + 1} of {shots.length} · {fmtSeconds(shot.start_seconds)}–{fmtSeconds(shot.end_seconds)} · {shot.stable_tracks} track segments
            </span>
          </div>
        </div>

        <div className="space-y-4">
          <div>
            <h3 className="text-sm font-semibold">SportIQ&apos;s decision</h3>
            <p className="mt-1 text-xs text-muted">{SHOT_TYPE_LABEL[auto.type]}, {auto.use ? "used" : "skipped"}. {automaticReason(shot)}</p>
          </div>

          <fieldset>
            <legend className="mb-1 text-sm font-semibold">Use this shot?</legend>
            <div className="grid grid-cols-2 gap-2">
              {[true, false].map((use) => (
                <label key={String(use)} className={`cursor-pointer rounded-lg border px-3 py-2 text-center text-sm has-focus-visible:outline-2 has-focus-visible:outline-lime ${choice.use === use ? "border-transparent bg-lime text-ink" : "border-line text-muted hover:text-text"}`}>
                  <input type="radio" name="use-shot" className="sr-only" checked={choice.use === use} onChange={() => set({ ...choice, use })} />
                  {use ? "Use it" : "Leave it out"}
                </label>
              ))}
            </div>
          </fieldset>

          <label className="block text-sm font-semibold">
            Shot type
            <select value={choice.type} onChange={(e) => set(withType(e.target.value as ShotChoice["type"]))}
              className="mt-1 block w-full rounded-lg border border-line bg-ink px-3 py-2 text-sm font-normal text-text">
              {SHOT_TYPES.map((t) => <option key={t} value={t}>{SHOT_TYPE_LABEL[t]}</option>)}
            </select>
          </label>

          {!sameChoice(choice, auto) && (
            <button type="button" onClick={() => set(auto)} className="text-xs text-muted underline hover:text-text">Go back to SportIQ&apos;s decision</button>
          )}

          <div className="space-y-2 border-t border-line pt-4">
            <p className={`text-xs ${ready.ok ? "text-good" : "text-muted"}`} aria-live="polite">
              {ready.ok ? `${changed.length} shot${changed.length === 1 ? "" : "s"} changed: ready.` : ready.reason}
            </p>
            {error && <ErrorNote>{error}</ErrorNote>}
            <button type="button" disabled={!ready.ok || busy || videoError} onClick={start}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-lime px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-50">
              {busy && <Spinner />} Re-run analysis with these shots
            </button>
          </div>
        </div>
      </div>
    </Card>
  );
}
