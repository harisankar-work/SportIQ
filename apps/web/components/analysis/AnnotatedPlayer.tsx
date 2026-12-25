"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { apiUrl, type Results } from "@/lib/api";
import { kitLabel, type Squads } from "@/lib/squad";

type Entry = { trackId: string; shotId: string; bbox: [number, number, number, number]; conf: number; team: string | null; number: number | null };

/** Go to a moment. The player pauses there unless `play` is set; a new `n` repeats the same jump. */
export type Seek = { t: number; n: number; play?: boolean };

const UNRESOLVED = "#e8eef9";
const HIGHLIGHT = "#c4f141";

export function teamColor(team: string | null | undefined, palette: Record<string, string> | null | undefined) {
  if (team && palette && palette[team]) return palette[team];
  return UNRESOLVED;
}

/**
 * Plays the original upload with a canvas overlay of the observed detections
 * (boxes, shot-local IDs, observed trails). Falls back to the OpenCV-rendered
 * annotated preview if the original is no longer stored.
 */
export function AnnotatedPlayer({
  results,
  squads,
  seek,
  onTime,
  highlight,
  startMuted = false,
}: {
  results: Results;
  squads: Squads;
  seek: Seek | null;
  onTime: (t: number) => void;
  highlight: string | null;
  startMuted?: boolean;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [useFallback, setUseFallback] = useState(false);
  const [showBoxes, setShowBoxes] = useState(true);
  const [showTrails, setShowTrails] = useState(true);
  const fps = results.analysis.sample_fps;
  const palette = (results.metrics.team_activity?.cluster_colors_hex ?? null) as Record<string, string> | null;
  const teamResolved = results.metrics.team_activity?.status === "resolved";

  const { byFrame, byTrack } = useMemo(() => {
    const byFrame = new Map<number, Entry[]>();
    const byTrack = new Map<string, { ts: number; x: number; y: number }[]>();
    for (const t of results.tracks) {
      if (!t.stable) continue;
      const pts: { ts: number; x: number; y: number }[] = [];
      for (const o of t.observations) {
        const k = Math.round(o.timestamp_seconds * fps);
        const list = byFrame.get(k) ?? [];
        list.push({ trackId: t.track_id, shotId: t.shot_id, bbox: o.bbox_xyxy, conf: o.confidence, team: teamResolved ? t.team_cluster : null, number: t.jersey_number?.value ?? null });
        byFrame.set(k, list);
        pts.push({ ts: o.timestamp_seconds, x: o.footpoint_image_xy[0], y: o.footpoint_image_xy[1] });
      }
      byTrack.set(t.track_id, pts);
    }
    return { byFrame, byTrack };
  }, [results, fps, teamResolved]);

  useEffect(() => {
    if (seek && videoRef.current) {
      videoRef.current.currentTime = seek.t;
      if (seek.play) videoRef.current.play().catch(() => {});
      else videoRef.current.pause();
    }
  }, [seek]);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || useFallback) return;
    let raf = 0;
    let lastReported = -1;

    const draw = () => {
      const rect = video.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
        canvas.width = Math.round(rect.width * dpr);
        canvas.height = Math.round(rect.height * dpr);
      }
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, rect.width, rect.height);
      const vw = video.videoWidth || results.source.width;
      const vh = video.videoHeight || results.source.height;
      const s = Math.min(rect.width / vw, rect.height / vh);
      const ox = (rect.width - vw * s) / 2;
      const oy = (rect.height - vh * s) / 2;
      const t = video.currentTime;
      if (Math.abs(t - lastReported) > 0.1) {
        lastReported = t;
        onTime(t);
      }
      const entries = byFrame.get(Math.round(t * fps)) ?? [];
      for (const e of entries) {
        const hl = highlight === e.trackId;
        const colour = hl ? HIGHLIGHT : teamColor(e.team, palette);
        if (showTrails) {
          const pts = (byTrack.get(e.trackId) ?? []).filter((p) => p.ts <= t + 1e-3 && p.ts >= t - 3);
          ctx.strokeStyle = colour;
          ctx.globalAlpha = 0.8;
          ctx.lineWidth = hl ? 3 : 1.5;
          ctx.beginPath();
          pts.forEach((p, i) => {
            const x = ox + p.x * s;
            const y = oy + p.y * s;
            if (i === 0 || p.ts - pts[i - 1].ts > 1.0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          });
          ctx.stroke();
          ctx.globalAlpha = 1;
        }
        if (showBoxes) {
          const [x1, y1, x2, y2] = e.bbox;
          ctx.strokeStyle = colour;
          ctx.lineWidth = hl ? 3 : 2;
          ctx.strokeRect(ox + x1 * s, oy + y1 * s, (x2 - x1) * s, (y2 - y1) * s);
          const label = `T${e.trackId.split("_").pop()}${e.number != null ? ` #${e.number}` : ""}`;
          ctx.font = "600 11px ui-monospace, monospace";
          const w = ctx.measureText(label).width + 6;
          ctx.fillStyle = colour;
          ctx.fillRect(ox + x1 * s, oy + y1 * s - 14, w, 14);
          ctx.fillStyle = "#070d1a";
          ctx.fillText(label, ox + x1 * s + 3, oy + y1 * s - 3);
        }
      }
    };

    const loop = () => {
      draw();
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [byFrame, byTrack, fps, highlight, palette, showBoxes, showTrails, useFallback, onTime, results.source.width, results.source.height]);

  const fallbackSrc = apiUrl(results.artifacts.annotated_preview_url);

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-xl bg-ink">
        {!useFallback ? (
          <>
            <video
              ref={videoRef}
              src={apiUrl(results.artifacts.source_video_url) ?? undefined}
              controls
              playsInline
              muted={startMuted}
              onError={() => setUseFallback(true)}
              className="aspect-video w-full"
              aria-label="Uploaded video with detection overlay"
            />
            <canvas ref={canvasRef} aria-hidden className="pointer-events-none absolute inset-0 h-full w-full" />
          </>
        ) : fallbackSrc ? (
          <video ref={videoRef} src={fallbackSrc} controls playsInline muted={startMuted} onTimeUpdate={(e) => onTime(e.currentTarget.currentTime)} className="aspect-video w-full" aria-label="Annotated preview rendered by OpenCV" />
        ) : (
          <p className="p-6 text-sm text-muted">The original video is no longer stored and no annotated preview is available.</p>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
        {!useFallback && (
          <>
            <label className="flex items-center gap-2"><input type="checkbox" className="accent-lime" checked={showBoxes} onChange={(e) => setShowBoxes(e.target.checked)} /> Boxes</label>
            <label className="flex items-center gap-2"><input type="checkbox" className="accent-lime" checked={showTrails} onChange={(e) => setShowTrails(e.target.checked)} /> Trails (last 3 s)</label>
          </>
        )}
        {useFallback && <span>Showing the OpenCV-rendered preview ({fps} fps) because the original upload is no longer stored.</span>}
        <span className="flex items-center gap-3">
          {teamResolved && palette ? (
            Object.entries(palette).map(([k, c]) => (
              <span key={k} className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{kitLabel(k, squads)}</span>
            ))
          ) : null}
          <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: UNRESOLVED }} />{teamResolved ? "Unresolved" : "Tracked person"}</span>
        </span>
        <span>T-numbers restart in every shot and are not player identities.</span>
      </div>
    </div>
  );
}
