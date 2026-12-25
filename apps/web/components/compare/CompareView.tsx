"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnnotatedPlayer, teamColor, type Seek } from "@/components/analysis/AnnotatedPlayer";
import { ShotBar } from "@/components/analysis/ShotBar";
import { Card, ErrorNote, SectionTitle, Spinner } from "@/components/ui";
import { api, apiUrl, type Results } from "@/lib/api";
import { compareAnalyses } from "@/lib/compare";
import { loadMarkers } from "@/lib/markers";
import { formatDuration, type AnalysisListItem } from "@/lib/recent";
import { kitLabel, loadSquads } from "@/lib/squad";

type Side = "a" | "b";
const LIST_LIMIT = 100; // the most the API returns at once
const FINISHED = new Set(["completed", "completed_with_limitations"]);

/** Results of one finished analysis. While a newly chosen one loads, neither the old results nor an old error show. */
function useResults(id: string | null) {
  const [state, setState] = useState<{ id: string; results?: Results; error?: string } | null>(null);
  useEffect(() => {
    if (!id) return;
    let live = true;
    api.results(id).then(
      (results) => live && setState({ id, results }),
      (e: unknown) => live && setState({ id, error: e instanceof Error && e.message !== "Failed to fetch" ? e.message : "The SportIQ analysis service is not reachable." }),
    );
    return () => {
      live = false;
    };
  }, [id]);
  return state && state.id === id ? state : null;
}

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function CompareView() {
  const router = useRouter();
  const params = useSearchParams();
  const ids = { a: params.get("a") || null, b: params.get("b") || null };
  const [list, setList] = useState<{ items: AnalysisListItem[]; total: number } | null>(null);
  const [listError, setListError] = useState(false);
  const same = ids.a !== null && ids.a === ids.b;
  const a = useResults(ids.a);
  const b = useResults(same ? null : ids.b);

  useEffect(() => {
    let live = true;
    api.listAnalyses(LIST_LIMIT, 0).then(
      (r) => live && setList({ items: r.analyses.filter((x) => FINISHED.has(x.status)), total: r.total }),
      () => live && setListError(true),
    );
    return () => {
      live = false;
    };
  }, []);

  const choose = (side: Side, id: string) => {
    const next = new URLSearchParams(params.toString());
    if (id) next.set(side, id);
    else next.delete(side);
    router.replace(`/compare?${next}`, { scroll: false });
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Compare two analyses</h1>
        <p className="mt-1 text-sm text-muted">Pick two clips, or two runs of the same clip to see what your kit picks or shot corrections changed.</p>
      </header>

      <div className="no-print grid gap-3 sm:grid-cols-2">
        {(["a", "b"] as const).map((side) => (
          <Picker key={side} label={side === "a" ? "First" : "Second"} value={ids[side]} other={ids[side === "a" ? "b" : "a"]} items={list?.items ?? null} onChoose={(id) => choose(side, id)} />
        ))}
      </div>
      {listError && <ErrorNote>Past analyses can&apos;t be listed, because the SportIQ analysis service is not reachable. Start it on port 8000 (see README).</ErrorNote>}
      {list && list.total > LIST_LIMIT && <p className="text-xs text-muted">Only the {LIST_LIMIT} newest analyses are listed.</p>}
      {list && list.items.length < 2 && (
        <p className="text-sm text-muted">You need two finished analyses to compare. <Link href="/analyse" className="text-lime underline">Analyse a video</Link></p>
      )}

      {same && <ErrorNote>Pick two different analyses.</ErrorNote>}
      {a?.error && <ErrorNote>First: {a.error}</ErrorNote>}
      {b?.error && <ErrorNote>Second: {b.error}</ErrorNote>}
      {ids.a && ids.b && !same && !a?.error && !b?.error && !(a?.results && b?.results) && (
        <p className="flex items-center gap-2 text-sm text-muted"><Spinner /> Loading both analyses…</p>
      )}
      {!same && a?.results && b?.results && <Comparison key={`${a.id} ${b.id}`} a={a.results} b={b.results} />}
    </div>
  );
}

function Picker({ label, value, other, items, onChoose }: { label: string; value: string | null; other: string | null; items: AnalysisListItem[] | null; onChoose: (id: string) => void }) {
  const otherVideo = items?.find((x) => x.analysis_id === other)?.video_id;
  const option = (x: AnalysisListItem) => (
    <option key={x.analysis_id} value={x.analysis_id} disabled={x.analysis_id === other}>
      {[x.filename, formatDuration(x.duration_seconds), when(x.completed_at ?? x.created_at)].filter(Boolean).join(" · ")}
    </option>
  );
  const sameVideo = items?.filter((x) => x.video_id === otherVideo) ?? [];
  const rest = items?.filter((x) => x.video_id !== otherVideo) ?? [];
  return (
    <label className="text-sm">
      <span className="mb-1 block text-muted">{label}</span>
      <select value={value ?? ""} onChange={(e) => onChoose(e.target.value)} className="w-full rounded-lg border border-line bg-ink/70 px-3 py-2">
        <option value="">{items ? "Choose an analysis" : "Loading…"}</option>
        {value && !items?.some((x) => x.analysis_id === value) && <option value={value}>{value}</option>}
        {otherVideo ? (
          <>
            <optgroup label="Same video">{sameVideo.map(option)}</optgroup>
            {rest.length > 0 && <optgroup label="Other videos">{rest.map(option)}</optgroup>}
          </>
        ) : rest.map(option)}
      </select>
    </label>
  );
}

function Comparison({ a, b }: { a: Results; b: Results }) {
  const c = useMemo(() => compareAnalyses(a, b), [a, b]);
  const names = c.sameVideo ? { a: "Run 1", b: "Run 2" } : { a: "Clip 1", b: "Clip 2" };
  const [seeks, setSeeks] = useState<Record<Side, Seek | null>>({ a: null, b: null });
  const [linked, setLinked] = useState(true);
  const times = useRef<Record<Side, number>>({ a: 0, b: 0 });
  const setTimeA = useCallback((t: number) => { times.current.a = t; }, []);
  const setTimeB = useCallback((t: number) => { times.current.b = t; }, []);

  const seekTo = (to: Partial<Record<Side, number>>, play = false) =>
    setSeeks((s) => {
      const next = (side: Side): Seek | null => {
        const t = to[side];
        return t === undefined ? s[side] : { t, n: (s[side]?.n ?? 0) + 1, play };
      };
      return { a: next("a"), b: next("b") };
    });
  const jump = (side: Side, t: number) => seekTo(c.sameVideo && linked ? { a: t, b: t } : { [side]: t });
  // Two runs of one video stay on the same moment; different clips each go on from where they are.
  const both = (play: boolean) => seekTo({ a: times.current.a, b: c.sameVideo && linked ? times.current.a : times.current.b }, play);

  const button = "rounded-lg border border-line px-3 py-1.5 text-sm hover:border-lime";
  const cell = "py-2 pr-3 align-top";
  return (
    <>
      <div className="no-print flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => both(true)} className={button}>Play both</button>
        <button type="button" onClick={() => both(false)} className={button}>Pause both</button>
        {c.sameVideo && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-lime" checked={linked} onChange={(e) => setLinked(e.target.checked)} />
            Keep both on the same moment
          </label>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Pane name={names.a} results={a} seek={seeks.a} onTime={setTimeA} onSeek={(t) => jump("a", t)} />
        <Pane name={names.b} results={b} seek={seeks.b} onTime={setTimeB} onSeek={(t) => jump("b", t)} />
      </div>

      <Card>
        <SectionTitle>What was measured</SectionTitle>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th scope="col" className={`${cell} font-normal`}><span className="sr-only">Measure</span></th>
                <th scope="col" className={`${cell} font-normal`}>{names.a}</th>
                <th scope="col" className={`${cell} font-normal`}>{names.b}</th>
                {c.sameVideo && <th scope="col" className={`${cell} font-normal`}>Change</th>}
              </tr>
            </thead>
            <tbody className="tabular">
              {c.rows.map((r) => (
                <tr key={r.label} className="border-t border-line/60">
                  <th scope="row" className={`${cell} text-left font-normal text-muted`}>{r.label}</th>
                  <td className={cell}>{r.a ?? <span className="text-muted">Not available</span>}</td>
                  <td className={cell}>{r.b ?? <span className="text-muted">Not available</span>}</td>
                  {c.sameVideo && <td className={`${cell} ${r.change && r.change !== "No change" ? "" : "text-muted"}`}>{r.change ?? "–"}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="mt-4 space-y-1.5 text-sm text-muted">
          {c.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        {c.sameVideo && (
          <Card>
            <SectionTitle>Shots that changed</SectionTitle>
            {c.shotChanges === null ? (
              <p className="text-sm text-muted">The two runs cut the video into different shots, so they can&apos;t be matched one to one.</p>
            ) : c.shotChanges.length === 0 ? (
              <p className="text-sm text-muted">Both runs treated every shot the same way.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {c.shotChanges.map((s) => (
                  <li key={s.shot}>
                    <button type="button" onClick={() => jump("a", s.start + 0.01)} className="w-full rounded-lg border border-line p-3 text-left hover:border-lime">
                      <span className="font-medium">Shot {s.shot}</span> <span className="tabular text-muted">{formatDuration(s.start)}–{formatDuration(s.end)}</span>
                      <span className="mt-1 block text-muted">{names.a}: <span className="text-text">{s.from}</span></span>
                      <span className="block text-muted">{names.b}: <span className="text-text">{s.to}</span></span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
        <Card className={c.sameVideo ? "" : "lg:col-span-2"}>
          <SectionTitle>How each was analysed</SectionTitle>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted">
                <tr>
                  <th scope="col" className={`${cell} font-normal`}><span className="sr-only">Setting</span></th>
                  <th scope="col" className={`${cell} font-normal`}>{names.a}</th>
                  <th scope="col" className={`${cell} font-normal`}>{names.b}</th>
                </tr>
              </thead>
              <tbody>
                {c.setup.map((s) => (
                  <tr key={s.label} className="border-t border-line/60">
                    <th scope="row" className={`${cell} text-left font-normal text-muted`}>{s.label}{s.differs && <span className="block text-xs text-lime">Different</span>}</th>
                    <td className={`${cell} break-words`}>{s.a}</td>
                    <td className={`${cell} break-words`}>{s.b}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}

function Pane({ name, results, seek, onTime, onSeek }: { name: string; results: Results; seek: Seek | null; onTime: (t: number) => void; onSeek: (t: number) => void }) {
  const [time, setTime] = useState(0);
  const report = useCallback((t: number) => { setTime(t); onTime(t); }, [onTime]);
  const duration = results.source.duration_seconds;
  // Markers and squad names are the user's own and live only in this browser. This page only reads them.
  const [markers] = useState(() => loadMarkers(results.video_id, duration).markers);
  const [squads] = useState(() => loadSquads(results.analysis_id));
  const team = results.metrics.team_activity;
  const palette = (team?.cluster_colors_hex ?? null) as Record<string, string> | null;
  const kits = team?.status === "resolved" ? (team.value as Record<string, { tracked_appearances: number; observed_track_seconds: number }> | null) : null;
  const heat = results.artifacts.heatmap_urls.find((h) => h.key === "all");
  return (
    <Card className="min-w-0 space-y-5">
      <div>
        <h2 className="text-base font-semibold tracking-tight">{name}</h2>
        <p className="break-all text-sm text-muted">{results.source.filename} · {when(results.analysis.completed_at)}</p>
        <Link href={`/analysis/${results.analysis_id}`} className="no-print text-sm text-lime underline">Open the full analysis</Link>
      </div>
      <AnnotatedPlayer results={results} squads={squads} seek={seek} onTime={report} highlight={null} startMuted />
      <ShotBar shots={results.shots} markers={markers} duration={duration} time={time} onSeek={onSeek} />
      <div>
        <h3 className="mb-2 text-sm font-semibold">Kit-colour groups</h3>
        {kits ? (
          <ul className="space-y-1.5 text-sm">
            {Object.entries(kits).map(([k, v]) => (
              <li key={k} className="flex items-center gap-2">
                <span aria-hidden className="h-3 w-3 shrink-0 rounded-sm border border-line" style={{ background: teamColor(k, palette) }} />
                {kitLabel(k, squads)}
                <span className="tabular ml-auto text-right text-muted">{v.tracked_appearances} segments · {Math.round(v.observed_track_seconds)} s followed</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">{!team || team.status === "disabled" ? "Turned off for this analysis." : "Unresolved: the kits couldn't be told apart reliably."}</p>
        )}
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold">Activity map</h3>
        {heat ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={apiUrl(heat.url) ?? ""} alt={`Screen-space activity heatmap for ${name}, all tracked people`} className="w-full rounded-lg border border-line" />
            <p className="mt-2 text-xs text-muted">Where tracked people stood on screen, not on the pitch. Each map has its own colour scale, so compare the shape and not the brightness.</p>
          </>
        ) : (
          <p className="text-sm text-muted">Not available: no stable tracks were observed in usable shots.</p>
        )}
      </div>
    </Card>
  );
}
