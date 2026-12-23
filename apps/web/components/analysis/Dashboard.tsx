"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { api, apiUrl, fmtSeconds, type JerseyNumbersValue, type MetricValue, type Results, type Shot, type Track } from "@/lib/api";
import { Card, InfoTip, QualityBadge, SectionTitle } from "../ui";
import { AnnotatedPlayer, teamColor } from "./AnnotatedPlayer";
import { BroadcastView } from "./BroadcastView";
import { MarkerBar, MarkerList, MarkerPins } from "./EventMarkers";
import { KitPicker } from "./KitPicker";
import { PitchCalibrator } from "./PitchCalibrator";
import { ShotReview } from "./ShotReview";
import { SquadPanel } from "./SquadPanel";
import { SHOT_TYPE_LABEL, correctionText } from "@/lib/shots";
import { addMarker, markersKey, newMarkerSet, parseMarkers, removeMarker, MAX_MARKERS, type Marker, type MarkerSet } from "@/lib/markers";
import { makeId, type EventType } from "@/lib/tags";
import { peakFromResults } from "@/lib/tracks";
import { emptySquads, kitLabel, lookupName, normaliseSquads, storageKey as squadKey, type KitKey, type Squads } from "@/lib/squad";

const EXCLUDED: { key: string; label: string; why: string }[] = [
  { key: "possession_percentage", label: "Possession %", why: "Highlights skip most of the match, so possession can't be estimated." },
  { key: "pass_count", label: "Pass count", why: "Needs reliable ball tracking, which is not part of this version." },
  { key: "distance_covered_m", label: "Distance covered", why: "Needs a validated pitch calibration and camera-motion compensation." },
  { key: "top_speed_kmh", label: "Top speed", why: "Needs a validated pitch calibration and camera-motion compensation." },
  { key: "player_ratings", label: "Player ratings", why: "Out of scope: SportIQ doesn't score or identify people." },
];

export function Dashboard({ results }: { results: Results }) {
  const router = useRouter();
  const [time, setTime] = useState(0);
  const [seek, setSeek] = useState<{ t: number; n: number } | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [showAllTracks, setShowAllTracks] = useState(false);
  const [calibrating, setCalibrating] = useState(false);
  const [pickingKits, setPickingKits] = useState(false);
  const [reviewingShots, setReviewingShots] = useState(false);
  const [heatKey, setHeatKey] = useState(results.artifacts.heatmap_urls[0]?.key ?? null);
  const m = results.metrics;
  const team = m.team_activity;
  const palette = (team?.cluster_colors_hex ?? null) as Record<string, string> | null;
  const teamResolved = team?.status === "resolved";
  const userKits = team?.method === "user_kits" ? (team.user_kits as Record<KitKey, { picked: number; measured: number }> | null) : null;
  // Squad lists live only in this browser (Amendment 7). Dashboard renders client-side after results load.
  const [squads, setSquadsState] = useState<Squads>(() => {
    if (typeof window === "undefined") return emptySquads();
    try {
      return normaliseSquads(JSON.parse(localStorage.getItem(squadKey(results.analysis_id)) ?? "null"));
    } catch {
      return emptySquads();
    }
  });
  const setSquads = useCallback((s: Squads) => {
    setSquadsState(s);
    try {
      localStorage.setItem(squadKey(results.analysis_id), JSON.stringify(s));
    } catch {}
  }, [results.analysis_id]);
  // Event markers the user adds (Amendment 16): kept per uploaded video, so a re-run of it keeps them.
  const duration = results.source.duration_seconds;
  const [markers, setMarkersState] = useState<MarkerSet>(() => {
    try {
      const raw = localStorage.getItem(markersKey(results.video_id));
      const r = raw ? parseMarkers(raw, results.video_id, duration) : null;
      if (r?.ok) return r.set;
    } catch {}
    return newMarkerSet(results.video_id);
  });
  const [lastMarkerId, setLastMarkerId] = useState<string | null>(null);
  const setMarkers = useCallback((s: MarkerSet) => {
    setMarkersState(s);
    try {
      localStorage.setItem(markersKey(results.video_id), JSON.stringify(s));
    } catch {}
  }, [results.video_id]);
  const markNow = (type: EventType) => {
    const id = makeId();
    setMarkers(addMarker(markers, type, time, duration, id));
    setLastMarkerId(id);
  };
  const readNumbers = useMemo(() => {
    const out: Record<KitKey, number[]> = { team_a: [], team_b: [] };
    const v = m.jersey_numbers?.value as JerseyNumbersValue | null | undefined;
    for (const g of v?.groups ?? []) if (g.kit_group === "team_a" || g.kit_group === "team_b") out[g.kit_group].push(g.number);
    return out;
  }, [m.jersey_numbers]);

  const goTo = useCallback((t: number, trackId: string | null = null) => {
    setSeek((s) => ({ t, n: (s?.n ?? 0) + 1 }));
    setHighlight(trackId);
    document.getElementById("player")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const peak = useMemo(() => peakFromResults(m.peak_visible_tracks, results.tracks), [m.peak_visible_tracks, results.tracks]);
  const segmentsTip =
    "A track segment is one unbroken stretch in which SportIQ followed one person. The same player starts a new segment after every camera cut, and when hidden for more than about 1.6 seconds, so segments are not players.";

  const stableTracks = useMemo(
    () => results.tracks.filter((t) => t.stable).sort((a, b) => b.observed_frames - a.observed_frames),
    [results.tracks],
  );

  async function deleteAnalysis() {
    if (!confirm("Delete this analysis and its generated files? The uploaded video and any other analyses of it stay. This cannot be undone.")) return;
    await api.deleteAnalysis(results.analysis_id);
    router.push("/analyse");
  }

  async function deleteAll() {
    if (!confirm("Delete the uploaded video, every analysis of it, all generated files and your event markers on it? This cannot be undone.")) return;
    await api.deleteVideo(results.video_id);
    try {
      localStorage.removeItem(markersKey(results.video_id));
    } catch {}
    router.push("/analyse");
  }

  const heat = results.artifacts.heatmap_urls.find((h) => h.key === heatKey);
  const zones = m.screen_space_activity?.zone_shares as Record<string, number> | null;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Link href="/analyse" className="no-print text-sm text-muted hover:text-text">← New analysis</Link>
          <h1 className="mt-1 text-2xl font-bold tracking-tight break-all sm:text-3xl">{results.source.filename}</h1>
          <p className="text-sm text-muted">
            {results.analysis.status === "completed" ? "Analysis complete" : "Analysis complete, with limitations"} · {results.analysis.sampled_frames} frames analysed at{" "}
            {results.analysis.sample_fps} fps in {results.analysis.processing_seconds.toFixed(1)}s
          </p>
        </div>
        <div className="no-print flex flex-wrap gap-2">
          <a href={apiUrl(results.artifacts.results_json_url) ?? "#"} className="rounded-lg border border-line px-3 py-2 text-sm hover:border-lime">Export JSON</a>
          <a href={apiUrl(results.artifacts.observations_csv_url) ?? "#"} className="rounded-lg border border-line px-3 py-2 text-sm hover:border-lime">Export CSV</a>
          <button type="button" onClick={() => window.print()} className="rounded-lg border border-line px-3 py-2 text-sm hover:border-lime">Print / PDF report</button>
          <button type="button" onClick={deleteAnalysis} className="rounded-lg border border-line px-3 py-2 text-sm text-muted hover:border-danger hover:text-danger">Delete analysis</button>
          <button type="button" onClick={deleteAll} className="rounded-lg border border-line px-3 py-2 text-sm text-muted hover:border-danger hover:text-danger">Delete video</button>
        </div>
      </header>

      <BroadcastView
        results={results}
        onCalibrate={() => {
          setCalibrating(true);
          setTimeout(() => document.getElementById("calibrate")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
        }}
      />
      <div id="calibrate" className="scroll-mt-4">
        <PitchCalibrator results={results} open={calibrating} onClose={() => setCalibrating(false)} />
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Clip duration" value={fmtSeconds(results.source.duration_seconds)} quality="good" tip="Length of the uploaded video." />
        <Stat
          label="Usable footage coverage"
          value={m.usable_footage_coverage.value == null ? "Not available" : `${Math.round((m.usable_footage_coverage.value as number) * 100)}%`}
          quality={m.usable_footage_coverage.quality}
          tip={m.usable_footage_coverage.definition as string}
          sub={`${fmtSeconds(results.coverage.usable_shot_seconds)} usable`}
        />
        <Stat
          label="Most on screen at once"
          value={peak ? String(peak.value) : "Not available"}
          quality={peak ? "good" : "unavailable"}
          tip={`Most people tracked in a single analysed frame: players, referees and any false detections. Broadcast cameras rarely show the whole pitch, so this is usually below 22. ${segmentsTip}`}
          sub={peak ? `at ${fmtSeconds(peak.atSeconds)} · ${m.tracked_appearances.value ?? 0} track segments in all` : undefined}
        />
        <Stat
          label="Usable wide-shot duration"
          value={m.usable_wide_shot_seconds.value == null ? "Not available" : fmtSeconds(m.usable_wide_shot_seconds.value as number)}
          quality={m.usable_wide_shot_seconds.quality}
          tip={m.usable_wide_shot_seconds.definition as string}
          sub={`${results.shots.filter((s) => s.shot_type === "wide" && s.quality !== "unusable").length} of ${results.shots.length} shots`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.6fr_1fr]">
        <Card>
          <div id="player" className="scroll-mt-4" />
          <SectionTitle aside={<InfoTip text="Boxes and trails are drawn from the saved observations at the analysed frame rate. Trails connect consecutive observations within one shot and break at cuts and gaps over one second." />}>
            Annotated video
          </SectionTitle>
          <AnnotatedPlayer results={results} seek={seek} onTime={setTime} highlight={highlight} />
          <div className="mt-5">
            <MarkerBar
              time={time}
              full={markers.markers.length >= MAX_MARKERS}
              last={markers.markers.find((x) => x.id === lastMarkerId) ?? null}
              onAdd={markNow}
              onUndo={() => lastMarkerId && setMarkers(removeMarker(markers, lastMarkerId))}
            />
          </div>
          <div className="mt-3">
            <ShotTimeline markers={markers.markers} shots={results.shots} duration={duration} time={time} onSeek={(t) => goTo(t)} peakByShot={peak?.byShot ?? {}} />
            <button
              type="button"
              onClick={() => {
                setReviewingShots(true);
                setTimeout(() => document.getElementById("shots")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
              }}
              className="no-print mt-3 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime"
            >
              Review and correct shots
            </button>
          </div>
        </Card>

        <div className="space-y-6">
          <Card>
            <SectionTitle aside={<QualityBadge quality={m.screen_space_activity.quality} />}>Activity map</SectionTitle>
            {heat ? (
              <>
                {results.artifacts.heatmap_urls.length > 1 && (
                  <div role="tablist" aria-label="Heatmap" className="mb-3 flex flex-wrap gap-1">
                    {results.artifacts.heatmap_urls.map((h) => (
                      <button key={h.key} role="tab" aria-selected={h.key === heatKey} onClick={() => setHeatKey(h.key)} className={`rounded-md px-2.5 py-1 text-xs ${h.key === heatKey ? "bg-lime text-ink" : "border border-line text-muted hover:text-text"}`}>
                        {h.label}
                      </button>
                    ))}
                  </div>
                )}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={apiUrl(heat.url) ?? ""} alt={`Screen-space activity heatmap: ${heat.label}`} className="w-full rounded-lg border border-line" />
                <p className="mt-2 text-xs text-muted">
                  <strong className="text-text">Screen-space activity</strong>: where tracked players stood on screen, normalised by observed time. It is not a pitch map and not complete positioning across the match.
                </p>
                {zones && (
                  <div className="mt-3">
                    <p className="mb-1 text-xs text-muted">Share of observations by screen third</p>
                    <div className="flex h-6 overflow-hidden rounded text-[10px] font-medium text-ink">
                      {(["left_third", "centre_third", "right_third"] as const).map((k, i) => (
                        <div key={k} style={{ width: `${zones[k] * 100}%`, background: ["#9cc42a", "#c4f141", "#dff79a"][i] }} className="grid place-items-center tabular">
                          {zones[k] >= 0.08 ? `${Math.round(zones[k] * 100)}%` : ""}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <p className="text-sm text-muted">Not available: no stable tracks were observed in usable shots.</p>
            )}
          </Card>

          <Card>
            <SectionTitle aside={<QualityBadge quality={team?.quality} />}>Kit-colour groups</SectionTitle>
            {teamResolved && team?.value ? (
              <TeamActivity value={team.value as Record<string, { tracked_appearances: number; observed_track_seconds: number }>} palette={palette} squads={squads} />
            ) : (
              <p className="text-sm text-muted">
                {team?.status === "disabled" ? "Kit-colour grouping was turned off for this analysis." : `Unresolved. ${team?.reason ?? ""} SportIQ abstains rather than forcing a team assignment.`}
              </p>
            )}
            {userKits && (
              <p className="mt-3 text-sm text-text">
                {teamResolved
                  ? `Set from the players you picked: ${userKits.team_a?.measured ?? 0} for kit A, ${userKits.team_b?.measured ?? 0} for kit B.`
                  : `Players you picked: ${userKits.team_a?.measured ?? 0} of ${userKits.team_a?.picked ?? 0} measured for kit A, ${userKits.team_b?.measured ?? 0} of ${userKits.team_b?.picked ?? 0} for kit B.`}
              </p>
            )}
            <p className="mt-3 text-xs text-muted">
              {userKits && teamResolved ? "Each track segment joined the picked kit its shirt colour is clearly closest to." : "Groups are colour clusters."} Team names come only from your squad lists below. Referees and goalkeepers usually fall into “unresolved”.
            </p>
            {team?.status !== "disabled" && (
              <button
                type="button"
                onClick={() => {
                  setPickingKits(true);
                  setTimeout(() => document.getElementById("kits")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
                }}
                className="no-print mt-3 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime"
              >
                {userKits ? "Change the picked kits" : "Pick the kits yourself"}
              </button>
            )}
          </Card>

          <MarkerList results={results} set={markers} onChange={setMarkers} onSeek={(t) => goTo(t)} />
        </div>
      </div>

      <div id="shots" className="scroll-mt-4">
        <ShotReview results={results} open={reviewingShots} onClose={() => setReviewingShots(false)} />
      </div>

      <div id="kits" className="scroll-mt-4">
        <KitPicker results={results} open={pickingKits} onClose={() => setPickingKits(false)} />
      </div>

      <ShirtNumbers metric={m.jersey_numbers} tracks={results.tracks} palette={teamResolved ? palette : null} squads={squads} kitsResolved={teamResolved} onSelect={goTo} />

      {m.jersey_numbers?.status !== "disabled" && (
        <SquadPanel squads={squads} onChange={setSquads} kitsResolved={teamResolved} palette={teamResolved ? palette : null} readNumbers={readNumbers} />
      )}

      <Card>
        <SectionTitle aside={<span className="flex items-center gap-2 text-xs text-muted">{stableTracks.length} segments<InfoTip text={segmentsTip} /></span>}>Track segments</SectionTitle>
        {stableTracks.length > 0 && (
          <p className="mb-3 text-sm text-muted">
            Each card is one unbroken stretch of following one person, not one player. The same player gets a new segment after every camera cut.
            {peak ? ` At most ${peak.value} were on screen at once (${fmtSeconds(peak.atSeconds)}).` : ""}
          </p>
        )}
        {stableTracks.length === 0 ? (
          <p className="text-sm text-muted">No stable tracks: no player was observed in at least 3 analysed frames of a usable shot.</p>
        ) : (
          <>
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {(showAllTracks ? stableTracks : stableTracks.slice(0, 12)).map((t) => (
                <TrackCard key={t.track_id} track={t} palette={teamResolved ? palette : null} name={lookupName(t.team_cluster, t.jersey_number?.value, teamResolved, squads)} active={highlight === t.track_id} onSelect={() => goTo(t.observations[0].timestamp_seconds, t.track_id)} />
              ))}
            </ul>
            {stableTracks.length > 12 && (
              <button type="button" onClick={() => setShowAllTracks((v) => !v)} className="no-print mt-3 text-sm text-lime underline">
                {showAllTracks ? "Show fewer" : `Show all ${stableTracks.length} segments`}
              </button>
            )}
          </>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <SectionTitle>Quality and limitations</SectionTitle>
          <ul className="space-y-2 text-sm">
            {results.limitations.map((l) => (
              <li key={l} className="flex gap-2"><span aria-hidden className="text-limited">!</span><span>{l}</span></li>
            ))}
          </ul>
          <dl className="mt-4 grid grid-cols-2 gap-2 text-xs text-muted">
            <dt>Detector</dt><dd className="text-text">{results.analysis.model_name} {results.analysis.model_version}</dd>
            <dt>Tracker</dt><dd className="text-text">{results.analysis.tracker}</dd>
            <dt>Confidence threshold</dt><dd className="text-text tabular">{results.analysis.detector_confidence}</dd>
            <dt>Raw detections</dt><dd className="text-text tabular">{results.analysis.raw_detections}</dd>
            <dt>Pipeline / schema</dt><dd className="text-text">{results.pipeline_version} / {results.schema_version}</dd>
          </dl>
        </Card>
        <Card>
          <SectionTitle>Deliberately not measured</SectionTitle>
          <ul className="space-y-3 text-sm">
            {EXCLUDED.map((e) => (
              <li key={e.key} className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-medium">{e.label}</p>
                  <p className="text-xs text-muted">{e.why}</p>
                </div>
                <QualityBadge quality={m[e.key]?.value == null ? "unavailable" : "limited"} />
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

function Stat({ label, value, quality, tip, sub }: { label: string; value: string; quality?: string; tip?: string; sub?: string }) {
  return (
    <div className="print-plain rounded-2xl border border-line bg-panel/80 p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs text-muted">{label}</p>
        {tip && <InfoTip text={tip} label={`How is ${label.toLowerCase()} calculated?`} />}
      </div>
      <p className={`tabular mt-2 text-2xl font-semibold ${value === "Not available" ? "text-base text-muted" : ""}`}>{value}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <QualityBadge quality={quality} />
        {sub && <span className="text-[11px] text-muted">{sub}</span>}
      </div>
    </div>
  );
}

function ShotTimeline({ shots, markers, duration, time, onSeek, peakByShot }: { shots: Shot[]; markers: Marker[]; duration: number; time: number; onSeek: (t: number) => void; peakByShot: Record<string, number> }) {
  const colour = (q: string) => (q === "good" ? "bg-good/70" : q === "limited" ? "bg-limited/70" : "bg-unavail/40");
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
      <ul className="mt-3 grid gap-2 sm:grid-cols-3">
        {shots.map((s) => (
          <li key={s.shot_id}>
            <button type="button" onClick={() => onSeek(s.start_seconds + 0.01)} className="flex w-full gap-3 rounded-lg border border-line p-2 text-left hover:border-lime">
              {s.thumbnail ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={apiUrl(s.thumbnail) ?? ""} alt="" className="h-12 w-20 shrink-0 rounded object-cover" />
              ) : (
                <span className="h-12 w-20 shrink-0 rounded bg-ink" />
              )}
              <span className="min-w-0 text-xs">
                <span className="block font-medium">{s.shot_id} · {fmtSeconds(s.start_seconds)}–{fmtSeconds(s.end_seconds)}</span>
                <span className="block text-muted">{SHOT_TYPE_LABEL[s.shot_type]}</span>
                <span className="block text-muted">{s.stable_tracks} segments{(s.peak_visible_tracks ?? peakByShot[s.shot_id]) ? `, up to ${s.peak_visible_tracks ?? peakByShot[s.shot_id]} at once` : ""}{s.flags.length ? ` · ${s.flags.join(", ").replaceAll("_", " ")}` : ""}</span>
                {correctionText(s) && <span className="block text-lime">{correctionText(s)}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TeamActivity({ value, palette, squads }: { value: Record<string, { tracked_appearances: number; observed_track_seconds: number }>; palette: Record<string, string> | null; squads: Squads }) {
  const rows = Object.entries(value);
  const max = Math.max(1, ...rows.map(([, v]) => v.observed_track_seconds));
  return (
    <ul className="space-y-3">
      {rows.map(([k, v]) => (
        <li key={k}>
          <div className="mb-1 flex justify-between text-xs">
            <span className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-sm border border-line" style={{ background: teamColor(k, palette) }} />
              {kitLabel(k, squads)}
            </span>
            <span className="tabular text-muted">{v.tracked_appearances} appearances · {v.observed_track_seconds.toFixed(1)} track-seconds</span>
          </div>
          <div className="h-2 rounded bg-line">
            <div className="h-2 rounded" style={{ width: `${(v.observed_track_seconds / max) * 100}%`, background: teamColor(k, palette) }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function ShirtNumbers({ metric, tracks, palette, squads, kitsResolved, onSelect }: {
  metric: MetricValue | undefined;
  tracks: Track[];
  palette: Record<string, string> | null;
  squads: Squads;
  kitsResolved: boolean;
  onSelect: (t: number, trackId: string | null) => void;
}) {
  if (!metric) return null;
  const v = metric.value as JerseyNumbersValue | null;
  const byId = new Map(tracks.map((t) => [t.track_id, t]));
  const empty =
    metric.status === "disabled"
      ? "Shirt-number reading was switched off for this analysis."
      : metric.status === "too_small"
        ? "No numbers read: players were too small on screen. Numbers need a closer camera angle (digits at least about 10 pixels tall)."
        : "No numbers read: no track had several frames that agreed on a number.";
  return (
    <Card>
      <SectionTitle
        aside={
          <span className="flex items-center gap-2">
            <span className="rounded-full border border-limited/50 px-2 py-0.5 text-xs text-limited">Experimental</span>
            <InfoTip text="Digits are read with an OpenCV classifier on each frame. A track gets a number only when at least three frames agree. Tracks with the same kit group and number are linked across camera cuts. Not evaluated on real broadcast footage." />
          </span>
        }
      >
        Shirt numbers
      </SectionTitle>
      {!v ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <>
          <p className="mb-3 text-sm text-muted">
            Read for {v.tracks_with_number} of {v.stable_tracks} stable tracks
            {v.too_small_tracks ? `; ${v.too_small_tracks} were too small on screen to read` : ""}.
          </p>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {v.groups.map((g) => {
              const first = byId.get(g.track_ids[0]);
              const who = lookupName(g.kit_group, g.number, kitsResolved, squads);
              return (
                <li key={`${g.kit_group}-${g.number}`}>
                  <button
                    type="button"
                    onClick={() => first && onSelect(first.observations[0].timestamp_seconds, first.track_id)}
                    className="flex w-full items-center gap-3 rounded-lg border border-line p-3 text-left hover:border-lime"
                  >
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg font-mono text-lg font-semibold text-ink" style={{ background: teamColor(g.kit_group, palette) }}>
                      {g.number}
                    </span>
                    <span className="text-xs">
                      <span className="block font-medium text-text">#{g.number} · {kitLabel(g.kit_group, squads)}</span>
                      {who.status === "named" && <span className="block text-text" title="From your squad list, matched by kit group and shirt number">{who.name} <span className="text-muted">(your squad list)</span></span>}
                      {who.status === "not_in_squad" && <span className="block text-muted">Not in your squad list</span>}
                      <span className="block text-muted">
                        {g.shot_ids.length > 1 ? `Linked across ${g.shot_ids.length} shots` : "1 shot"} · {g.track_ids.length} track{g.track_ids.length > 1 ? "s" : ""} · {g.observed_seconds.toFixed(1)}s
                      </span>
                      {g.conflict && <span className="block text-danger">Conflict: two tracks with this number overlap in time</span>}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          {v.unlinked_track_ids.length > 0 && (
            <p className="mt-3 text-xs text-muted">{v.unlinked_track_ids.length} numbered track(s) have no kit group, so they are not linked across shots.</p>
          )}
        </>
      )}
      <p className="mt-3 text-xs text-muted">Numbers are only shown when several frames agree. A name appears only when your squad list has that number for that kit group; SportIQ never recognises people.</p>
    </Card>
  );
}

function TrackCard({ track, palette, name, active, onSelect }: { track: Track; palette: Record<string, string> | null; name: ReturnType<typeof lookupName>; active: boolean; onSelect: () => void }) {
  const c = teamColor(palette ? track.team_cluster : null, palette);
  return (
    <li>
      <button type="button" onClick={onSelect} aria-pressed={active} className={`w-full rounded-lg border p-3 text-left text-xs hover:border-lime ${active ? "border-lime bg-lime/5" : "border-line"}`}>
        <span className="flex items-center justify-between">
          <span className="flex items-center gap-2 font-mono font-medium text-text">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />
            {track.shot_id.replace("shot_", "S")}·T{track.track_id.split("_").pop()}
          </span>
          <span className="flex items-center gap-2">
            {track.jersey_number?.value != null && (
              <span className="rounded bg-text/10 px-1.5 font-mono font-semibold text-text" title={`Read in ${track.jersey_number.reads} of ${track.jersey_number.attempts} frames`}>
                #{track.jersey_number.value}
              </span>
            )}
            {name.status === "named" && <span className="max-w-[9rem] truncate text-text" title={`${name.name}, from your squad list`}>{name.name}</span>}
            <span className="tabular text-muted">{track.observed_duration_seconds.toFixed(1)}s</span>
          </span>
        </span>
        <span className="mt-1 block text-muted">
          {track.observed_frames} frames · conf {track.mean_detection_confidence.toFixed(2)}
          {track.quality_flags.length ? ` · ${track.quality_flags.join(", ").replaceAll("_", " ")}` : ""}
          {track.rejoins ? ` · picked up again after a gap${track.rejoins > 1 ? ` (${track.rejoins}×)` : ""}` : ""}
          {track.split_from ? ` · split from T${track.split_from.split("_").pop()} where the shirt switched kit` : ""}
        </span>
      </button>
    </li>
  );
}
