"use client";

import { useState } from "react";
import { apiUrl, fmtSeconds, type Results } from "@/lib/api";
import { kitNames, type KitKey, type Squads } from "@/lib/squad";
import { Card, InfoTip, SectionTitle } from "../ui";

/**
 * The OpenCV-rendered broadcast view (broadcast.webm) and the tactical snapshot.
 * Both are rendered server-side from the uploaded footage and the saved results.
 */
export function BroadcastView({ results, squads, onCalibrate }: { results: Results; squads: Squads; onCalibrate: () => void }) {
  const video = apiUrl(results.artifacts.broadcast_video_url);
  const snapshot = apiUrl(results.artifacts.tactical_snapshot_url);
  const [tab, setTab] = useState<"video" | "snapshot">("video");
  const b = results.broadcast;
  if (!b) return null;
  if (b.status === "disabled") {
    return (
      <Card>
        <SectionTitle>Broadcast view</SectionTitle>
        <p className="text-sm text-muted">
          The broadcast view video and tactical snapshot were switched off when this analysis was started, to make it faster. All other results are unaffected.
        </p>
      </Card>
    );
  }
  if (!video) {
    return (
      <Card>
        <SectionTitle>Broadcast view</SectionTitle>
        <p className="text-sm text-muted">
          {b.status === "failed" ? "The broadcast view could not be rendered for this video. All other results are unaffected." : "This server could not encode the broadcast view video."}
        </p>
      </Card>
    );
  }
  const calibrated = b.mini_map === "calibrated_shots_only";
  const demo = results.shots.some((s) => s.pitch_calibration?.source === "demo_generator");
  const unverified = results.shots.some((s) => s.pitch_calibration?.status === "calibrated" && s.pitch_calibration.fit_check === "unverified_minimum_points");
  const shape = b.snapshot?.team_shape_visible;

  return (
    <Card className="overflow-hidden">
      <SectionTitle
        aside={
          <div className="flex items-center gap-2">
            <div role="tablist" aria-label="Broadcast view" className="flex gap-1">
              <button role="tab" aria-selected={tab === "video"} onClick={() => setTab("video")}
                className={`rounded-md px-2.5 py-1 text-xs ${tab === "video" ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}>
                Broadcast video
              </button>
              <button role="tab" aria-selected={tab === "snapshot"} disabled={!snapshot} onClick={() => setTab("snapshot")}
                className={`rounded-md px-2.5 py-1 text-xs disabled:opacity-40 ${tab === "snapshot" ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}
                title={snapshot ? undefined : "Needs at least one calibrated shot"}>
                Tactical snapshot
              </button>
            </div>
            <InfoTip text="Rendered with OpenCV from your upload: rings at each tracked player's feet in kit-group colour, shirt numbers only where several frames agreed, trails over the last 2 s, team-shape outlines, and a mini-map for shots with a validated pitch calibration. Zones on the map are 'nearest visible player' and are clipped to what the camera shows; players off camera are unknown." />
          </div>
        }
      >
        Broadcast view
      </SectionTitle>

      {tab === "video" ? (
        <video
          key={video}
          src={video}
          controls
          playsInline
          preload="auto"
          aria-label="Broadcast view video"
          className="aspect-video w-full rounded-lg border border-line bg-black"
        />
      ) : (
        snapshot && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={snapshot} alt={`Tactical snapshot at ${fmtSeconds(b.snapshot?.timestamp_seconds ?? 0)}: broadcast frame beside a top-down pitch view`} className="w-full rounded-lg border border-line" />
        )
      )}

      <div className="mt-3 flex flex-col gap-3 text-xs text-muted sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-1">
          <p>
            {calibrated ? (
              <>
                Mini-map on for calibrated shots{demo ? " (geometry supplied by the synthetic demo generator, not estimated)" : ""}. Camera pans are followed with optical flow.
                {unverified && <span className="text-limited"> A shot was calibrated with only four landmarks, so its fit could not be checked.</span>}
              </>
            ) : (
              <>No shot is calibrated yet, so there is no mini-map. Mark four pitch landmarks on a wide shot to turn it on.</>
            )}
          </p>
          {tab === "snapshot" && shape && (
            <p>
              Team shape at {fmtSeconds(b.snapshot!.timestamp_seconds)} (visible players only):{" "}
              {Object.entries(shape).map(([k, v]) => (
                <span key={k} className="mr-3 text-text">
                  {kitNames(squads)[k as KitKey] ?? k}: {v.width_m == null ? "n/a" : `${v.width_m} m wide × ${v.depth_m} m deep`}
                </span>
              ))}
            </p>
          )}
        </div>
        <div className="no-print flex shrink-0 gap-2">
          <button type="button" onClick={onCalibrate} className="rounded-lg border border-line px-3 py-1.5 text-xs text-text hover:border-lime">
            {calibrated ? "Adjust pitch calibration" : "Calibrate pitch"}
          </button>
          <a href={tab === "video" ? video : snapshot ?? video} download className="rounded-lg border border-line px-3 py-1.5 text-xs text-text hover:border-lime">
            Download {tab === "video" ? "video" : "image"}
          </a>
        </div>
      </div>
    </Card>
  );
}
