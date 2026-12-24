"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, apiUrl, fmtSeconds, type Results, type Shot } from "@/lib/api";
import {
  LANDMARKS, PITCH_LENGTH_M, PITCH_WIDTH_M, clientToSource, toCalibration, validatePoints, withCalibration, type MarkedPoint,
} from "@/lib/pitch";
import { Card, ErrorNote, SectionTitle, Spinner } from "../ui";

const STATUS_LABEL: Record<string, string> = {
  calibrated: "Calibrated",
  rejected: "Rejected (points did not fit)",
  rejected_not_wide: "Not a wide shot: cannot calibrate",
  failed: "Failed",
  not_provided: "Not calibrated",
  not_attempted: "Not calibrated",
  calibration_frame_not_sampled: "Calibration frame not analysed",
};

/**
 * Manual pitch calibration: pause the original upload on a frame, pick a landmark,
 * click where it is. Four or more landmarks start a new analysis with the
 * calibration; the server validates the fit and follows camera pans from there.
 */
export function PitchCalibrator({ results, open, onClose }: { results: Results; open: boolean; onClose: () => void }) {
  const router = useRouter();
  const eligible = useMemo(() => results.shots.filter((s) => s.shot_type === "wide" && s.quality !== "unusable" && s.duration_seconds >= 1), [results.shots]);
  const [shotId, setShotId] = useState<string | null>(eligible[0]?.shot_id ?? null);
  const [points, setPoints] = useState<MarkedPoint[]>([]);
  const [active, setActive] = useState<string>(LANDMARKS[0].key);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [videoError, setVideoError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [frameTime, setFrameTime] = useState(0);
  const videoRef = useRef<HTMLVideoElement>(null);
  const shot = eligible.find((s) => s.shot_id === shotId) ?? null;

  useEffect(() => {
    const v = videoRef.current;
    if (!open || !v || !shot) return;
    const t = Math.min(shot.start_seconds + 0.25, shot.end_seconds - 0.05);
    const seekTo = () => {
      v.pause();
      v.currentTime = t;
    };
    if (v.readyState >= 1) seekTo();
    else v.addEventListener("loadedmetadata", seekTo, { once: true });
    return () => v.removeEventListener("loadedmetadata", seekTo);
  }, [open, shot]);

  if (!open) return null;

  const validation = size ? validatePoints(points, size.w, size.h) : { ok: false as const, reason: "Loading the video…" };
  const marked = new Set(points.map((p) => p.landmark));

  function selectShot(s: Shot) {
    setShotId(s.shot_id);
    setPoints([]);
    setError(null);
  }

  function onClick(e: React.MouseEvent<HTMLDivElement>) {
    const v = videoRef.current;
    if (!v || !size) return;
    const p = clientToSource(e.clientX, e.clientY, v.getBoundingClientRect(), size.w, size.h);
    if (!p) return;
    setPoints((prev) => [...prev.filter((q) => q.landmark !== active), { landmark: active, image: p }]);
    const next = LANDMARKS.find((l) => !marked.has(l.key) && l.key !== active);
    if (next) setActive(next.key);
  }

  async function submit() {
    if (!shot || !validation.ok) return;
    setBusy(true);
    setError(null);
    try {
      const status = await api.status(results.analysis_id);
      const config = withCalibration(status.config ?? {}, toCalibration(frameTime, points), { start: shot.start_seconds, end: shot.end_seconds });
      const a = await api.startAnalysis(results.video_id, config);
      router.push(`/analysis/${a.analysis_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the calibrated analysis.");
      setBusy(false);
    }
  }

  const pct = (p: [number, number]) => (size ? { left: `${(p[0] / size.w) * 100}%`, top: `${(p[1] / size.h) * 100}%` } : {});

  return (
    <Card className="border-lime/40">
      <SectionTitle aside={<button type="button" onClick={onClose} className="text-sm text-muted hover:text-text">Close</button>}>
        Calibrate the pitch view
      </SectionTitle>
      <p className="mb-4 text-sm text-muted">
        Pick a landmark on the right, then click exactly where it is on the frame. Four or more landmarks that are not on one line are enough.
        SportIQ checks the fit (it rejects calibrations that are off by more than 1.5 m) and follows camera pans from this frame with optical flow.
        Only pitch markings are used: no faces, names or identities.
      </p>

      <div className="mb-3 flex flex-wrap gap-1" role="tablist" aria-label="Shot to calibrate">
        {eligible.map((s) => (
          <button key={s.shot_id} role="tab" aria-selected={s.shot_id === shotId} onClick={() => selectShot(s)}
            className={`rounded-md px-2.5 py-1 text-xs ${s.shot_id === shotId ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}>
            Shot {results.shots.indexOf(s) + 1} · {fmtSeconds(s.start_seconds)}
            {s.pitch_calibration?.status === "calibrated" ? " ✓" : ""}
          </button>
        ))}
      </div>

      {eligible.length === 0 ? (
        <p className="text-sm text-muted">No wide shot was found, and only wide shots show enough pitch markings to calibrate.</p>
      ) : videoError ? (
        <ErrorNote>The original upload is no longer stored, so it cannot be calibrated. Upload it again to calibrate.</ErrorNote>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1.7fr_1fr]">
          <div>
            <div className="relative cursor-crosshair select-none overflow-hidden rounded-lg border border-line bg-black" onClick={onClick}>
              <video
                ref={videoRef}
                src={apiUrl(results.artifacts.source_video_url) ?? undefined}
                muted
                playsInline
                preload="auto"
                onLoadedMetadata={(e) => setSize({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight })}
                onSeeked={(e) => setFrameTime(e.currentTarget.currentTime)}
                onError={() => setVideoError(true)}
                className="block w-full"
              />
              {points.map((p) => {
                const l = LANDMARKS.find((m) => m.key === p.landmark)!;
                return (
                  <span key={p.landmark} style={pct(p.image)} className="pointer-events-none absolute -translate-x-1/2 -translate-y-1/2">
                    <span className="block h-3.5 w-3.5 rounded-full border-2 border-ink bg-lime shadow" />
                    <span className={`absolute top-[-6px] whitespace-nowrap rounded bg-ink/85 px-1.5 py-0.5 text-[10px] text-text ${size && p.image[0] > size.w * 0.65 ? "right-4" : "left-4"}`}>{l.label}</span>
                  </span>
                );
              })}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>Frame at {fmtSeconds(frameTime)}</span>
              <button type="button" className="rounded border border-line px-2 py-0.5 hover:text-text" onClick={() => { if (videoRef.current && shot) videoRef.current.currentTime = Math.max(shot.start_seconds, videoRef.current.currentTime - 0.5); setPoints([]); }}>
                ← 0.5 s
              </button>
              <button type="button" className="rounded border border-line px-2 py-0.5 hover:text-text" onClick={() => { if (videoRef.current && shot) videoRef.current.currentTime = Math.min(shot.end_seconds - 0.05, videoRef.current.currentTime + 0.5); setPoints([]); }}>
                0.5 s →
              </button>
              <span>(moving the frame clears the points)</span>
              {shot && <span className="ml-auto">Current: {STATUS_LABEL[shot.pitch_calibration?.status] ?? shot.pitch_calibration?.status}</span>}
            </div>
          </div>

          <div className="space-y-3">
            <PitchDiagram active={active} marked={marked} onPick={setActive} />
            <label className="block text-xs text-muted">
              Landmark to place
              <select value={active} onChange={(e) => setActive(e.target.value)} className="mt-1 w-full rounded-lg border border-line bg-panel-2 px-2 py-1.5 text-sm text-text">
                {LANDMARKS.map((l) => (
                  <option key={l.key} value={l.key}>{marked.has(l.key) ? "✓ " : ""}{l.label}</option>
                ))}
              </select>
            </label>
            <ul className="space-y-1 text-xs">
              {points.map((p) => (
                <li key={p.landmark} className="flex items-center justify-between gap-2">
                  <span>{LANDMARKS.find((l) => l.key === p.landmark)?.label}</span>
                  <button type="button" onClick={() => setPoints((prev) => prev.filter((q) => q.landmark !== p.landmark))} className="text-muted hover:text-danger" aria-label={`Remove ${p.landmark}`}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
            <p className={`text-xs ${validation.ok ? "text-good" : "text-muted"}`}>{validation.ok ? `${points.length} landmarks: ready.` : validation.reason}</p>
            {validation.ok && points.length === 4 && (
              <p className="text-xs text-limited">Four landmarks always fit exactly, so the fit can&apos;t be checked. Add a fifth so SportIQ can verify it and measure running speeds.</p>
            )}
            {error && <ErrorNote>{error}</ErrorNote>}
            <button type="button" disabled={!validation.ok || busy} onClick={submit}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-lime px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-50">
              {busy && <Spinner />} Re-run analysis with this calibration
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}

function PitchDiagram({ active, marked, onPick }: { active: string; marked: Set<string>; onPick: (k: string) => void }) {
  const pad = 3;
  return (
    <svg viewBox={`${-pad} ${-pad} ${PITCH_LENGTH_M + 2 * pad} ${PITCH_WIDTH_M + 2 * pad}`} className="w-full rounded-lg border border-line bg-[#1f4a26]" role="group" aria-label="Pitch landmarks">
      <g fill="none" stroke="#d8e6d8" strokeWidth={0.4}>
        <rect x={0} y={0} width={PITCH_LENGTH_M} height={PITCH_WIDTH_M} />
        <line x1={52.5} y1={0} x2={52.5} y2={68} />
        <circle cx={52.5} cy={34} r={9.15} />
        <rect x={0} y={13.84} width={16.5} height={40.32} />
        <rect x={88.5} y={13.84} width={16.5} height={40.32} />
        <rect x={0} y={24.84} width={5.5} height={18.32} />
        <rect x={99.5} y={24.84} width={5.5} height={18.32} />
      </g>
      <text x={52.5} y={-0.8} textAnchor="middle" fontSize={2.4} fill="#cfe0cf">far touchline</text>
      {LANDMARKS.map((l) => (
        <circle key={l.key} cx={l.x} cy={l.y} r={l.key === active ? 2.2 : 1.4}
          fill={l.key === active ? "#c4f141" : marked.has(l.key) ? "#7fd18b" : "#ffffff"}
          stroke="#0b0f0c" strokeWidth={0.4} className="cursor-pointer" onClick={() => onPick(l.key)}>
          <title>{l.label}</title>
        </circle>
      ))}
    </svg>
  );
}
