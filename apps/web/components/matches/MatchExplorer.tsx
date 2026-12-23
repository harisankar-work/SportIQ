"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  defensiveActions, densityGrid, fetchEvents, fetchLineups, fetchMatches, fmtMinute, keyEvents, medianX, mirror, parseId, passNetwork,
  playerMap, shootout, shots, teamSummary, xgRace,
  type KeyEvent, type LineupTeam, type Match, type PassNetwork, type Pt, type SbEvent, type Shot, type Side,
} from "@/lib/statsbomb";
import { parseYouTubeUrl } from "@/lib/youtube";
import { AWAY_COLOR, HOME_COLOR, PITCH_L, PITCH_W, PitchSvg } from "../pitch/PitchSvg";
import { Card, ErrorNote, SectionTitle } from "../ui";
import { Attribution } from "./Attribution";

const COLOR: Record<Side, string> = { home: HOME_COLOR, away: AWAY_COLOR };

interface Loaded {
  match: Match;
  events: SbEvent[];
  lineups: LineupTeam[];
}

/** Home marks are circles, away marks squares: shape carries identity as well as colour. */
function Mark({ side, x, y, r, filled, stroke }: { side: Side; x: number; y: number; r: number; filled: boolean; stroke?: string }) {
  const c = {
    fill: filled ? COLOR[side] : "#16223b",
    fillOpacity: filled ? 0.95 : 0.6,
    stroke: stroke ?? (filled ? "#e8eef9" : COLOR[side]),
    strokeWidth: filled ? 0.35 : 0.55,
  };
  return side === "home" ? <circle cx={x} cy={y} r={r} {...c} /> : <rect x={x - r * 0.88} y={y - r * 0.88} width={r * 1.76} height={r * 1.76} rx={0.3} {...c} />;
}

function Swatch({ side }: { side: Side }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden className="shrink-0">
      {side === "home" ? <circle cx="6" cy="6" r="5" fill={COLOR[side]} /> : <rect x="1.5" y="1.5" width="9" height="9" rx="1" fill={COLOR[side]} />}
    </svg>
  );
}

export function MatchExplorer({ competitionId, seasonId, matchId }: { competitionId: string; seasonId: string; matchId: string }) {
  const c = parseId(competitionId);
  const s = parseId(seasonId);
  const m = parseId(matchId);
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(c && s && m ? null : "That is not a valid match address.");

  useEffect(() => {
    if (!c || !s || !m) return;
    Promise.all([fetchMatches(c, s), fetchEvents(m), fetchLineups(m)])
      .then(([matches, events, lineups]) => {
        const match = matches.find((x) => x.match_id === m);
        if (!match) throw new Error("This match is not in that competition's StatsBomb data.");
        setData({ match, events, lineups });
      })
      .catch((e: Error) => setError(e.message));
  }, [c, s, m]);

  if (error) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-10">
        <ErrorNote>{error}</ErrorNote>
        <Link href="/matches" className="text-lime underline">Pick another match</Link>
      </div>
    );
  }
  if (!data) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10 text-muted">
        <p>Fetching the match from StatsBomb (a full match is about 4 MB of events)…</p>
      </div>
    );
  }
  return <Explorer {...data} />;
}

function Explorer({ match, events, lineups }: Loaded) {
  const homeId = match.home_team.home_team_id;
  const awayId = match.away_team.away_team_id;
  const names: Record<Side, string> = { home: match.home_team.home_team_name, away: match.away_team.away_team_name };
  const players = useMemo(() => playerMap(lineups), [lineups]);
  const shotList = useMemo(() => shots(events, homeId, players), [events, homeId, players]);
  const pens = useMemo(() => shootout(events, homeId), [events, homeId]);
  const keys = useMemo(() => keyEvents(events, homeId, players), [events, homeId, players]);
  const summary = useMemo(() => ({ home: teamSummary(events, shotList, "home", homeId), away: teamSummary(events, shotList, "away", homeId) }), [events, shotList, homeId]);
  const nets = useMemo(() => ({ home: passNetwork(events, homeId, players), away: passNetwork(events, awayId, players) }), [events, homeId, awayId, players]);
  const defence = useMemo(() => ({ home: defensiveActions(events, homeId).map((d) => d.p), away: defensiveActions(events, awayId).map((d) => d.p) }), [events, homeId, awayId]);
  const [selected, setSelected] = useState<string | null>(null);
  const shot = shotList.find((x) => x.id === selected) ?? shotList.find((x) => x.goal && x.freeze.length) ?? shotList.find((x) => x.freeze.length) ?? shotList[0] ?? null;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <Link href="/matches" className="text-sm text-muted hover:text-text">← All matches</Link>
      <Scoreboard match={match} names={names} pens={pens} keys={keys} />
      <div className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
        <Highlights matchId={match.match_id} names={names} />
        <StatsTable names={names} summary={summary} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <ShotMap shots={shotList} names={names} selected={shot?.id ?? null} onSelect={setSelected} />
        <FreezeFrame shot={shot} names={names} />
      </div>

      <XgRace shots={shotList} names={names} />

      <div className="grid gap-6 lg:grid-cols-2">
        {(["home", "away"] as const).map((side) => <Network key={side} side={side} name={names[side]} net={nets[side]} />)}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        {(["home", "away"] as const).map((side) => <Defence key={side} side={side} name={names[side]} points={defence[side]} />)}
      </div>
      <Attribution />
    </div>
  );
}

function Scoreboard({ match, names, pens, keys }: { match: Match; names: Record<Side, string>; pens: ReturnType<typeof shootout>; keys: KeyEvent[] }) {
  const icon: Record<KeyEvent["kind"], string> = { goal: "⚽", penalty_goal: "⚽", own_goal: "⚽", yellow: "🟨", second_yellow: "🟨🟥", red: "🟥", sub: "" };
  const list = (side: Side) => keys.filter((k) => k.side === side && k.kind !== "sub");
  return (
    <Card className="!p-6">
      <p className="text-center text-xs uppercase tracking-[0.2em] text-muted">
        {match.competition.competition_name} {match.season.season_name}{match.competition_stage?.name ? ` · ${match.competition_stage.name}` : ""} · {match.match_date}{match.stadium?.name ? ` · ${match.stadium.name}` : ""}
      </p>
      <div className="mt-4 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 sm:gap-4">
        <h1 className="flex flex-col-reverse items-end justify-end gap-1 text-right text-sm font-bold sm:flex-row sm:items-center sm:gap-2 sm:text-3xl"><span className="max-w-full break-words">{names.home}</span><Swatch side="home" /></h1>
        <div className="text-center">
          <p className="tabular whitespace-nowrap font-mono text-3xl font-bold sm:text-5xl">{match.home_score}<span className="text-muted">–</span>{match.away_score}</p>
          {pens && <p className="mx-auto max-w-20 text-xs text-muted sm:max-w-none sm:text-sm">{pens.home}–{pens.away} on penalties</p>}
        </div>
        <h1 className="flex flex-col items-start gap-1 text-sm font-bold sm:flex-row sm:items-center sm:gap-2 sm:text-3xl"><Swatch side="away" /><span className="max-w-full break-words">{names.away}</span></h1>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-6 text-sm">
        {(["home", "away"] as const).map((side) => (
          <ul key={side} className={`space-y-1 ${side === "home" ? "text-right" : ""}`}>
            {list(side).map((k, i) => (
              <li key={i} className={k.kind.includes("goal") ? "text-text" : "text-muted"}>
                {side === "home" ? <>{k.text} <span className="tabular font-mono text-xs text-muted">{fmtMinute(k.minute, k.second)}</span> {icon[k.kind]}</> : <>{icon[k.kind]} <span className="tabular font-mono text-xs text-muted">{fmtMinute(k.minute, k.second)}</span> {k.text}</>}
              </li>
            ))}
          </ul>
        ))}
      </div>
    </Card>
  );
}

function Highlights({ matchId, names }: { matchId: number; names: Record<Side, string> }) {
  const key = `sportiq.highlights.v1.${matchId}`;
  const [videoId, setVideoId] = useState<string | null>(() => {
    try {
      const v = localStorage.getItem(key);
      return v && /^[A-Za-z0-9_-]{11}$/.test(v) ? v : null;
    } catch {
      return null;
    }
  });
  const [input, setInput] = useState("");
  const [err, setErr] = useState<string | null>(null);
  function submit(e: FormEvent) {
    e.preventDefault();
    const r = parseYouTubeUrl(input);
    if (!r.ok) return setErr(r.error);
    setErr(null);
    setVideoId(r.videoId);
    try {
      localStorage.setItem(key, r.videoId);
    } catch {
      /* fine for this visit */
    }
  }
  const search = `https://www.youtube.com/results?search_query=${encodeURIComponent(`${names.home} vs ${names.away} highlights`)}`;
  return (
    <Card>
      <SectionTitle aside={videoId && <button type="button" onClick={() => { setVideoId(null); try { localStorage.removeItem(key); } catch { /* ignore */ } }} className="text-xs text-muted underline">change video</button>}>Watch the highlights</SectionTitle>
      {videoId ? (
        <div className="aspect-video overflow-hidden rounded-xl border border-line bg-ink">
          <iframe
            className="h-full w-full"
            src={`https://www.youtube-nocookie.com/embed/${videoId}?rel=0&playsinline=1`}
            title="YouTube highlights"
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
          />
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <p className="text-sm text-muted">
            Paste a YouTube link to watch the match next to the analysis. It plays in YouTube&apos;s own player.{" "}
            <a href={search} target="_blank" rel="noreferrer" className="text-lime underline">Find highlights on YouTube ↗</a>
          </p>
          <div className="flex gap-2">
            <input value={input} onChange={(e) => setInput(e.target.value)} type="url" placeholder="https://youtu.be/…" aria-label="YouTube highlights link" className="w-full min-w-0 flex-1 rounded-lg border border-line bg-ink px-3 py-2 text-sm" />
            <button className="rounded-lg bg-lime px-4 py-2 text-sm font-medium text-ink hover:bg-lime-dim">Show</button>
          </div>
          {err && <ErrorNote>{err}</ErrorNote>}
        </form>
      )}
    </Card>
  );
}

function StatsTable({ names, summary }: { names: Record<Side, string>; summary: Record<Side, ReturnType<typeof teamSummary>> }) {
  const rows: { label: string; v: (s: Side) => number | null; fmt?: (n: number) => string }[] = [
    { label: "Goals", v: (s) => summary[s].goals },
    { label: "Expected goals (xG)", v: (s) => summary[s].xg, fmt: (n) => n.toFixed(2) },
    { label: "Shots", v: (s) => summary[s].shots },
    { label: "On target", v: (s) => summary[s].onTarget },
    { label: "Passes completed", v: (s) => summary[s].passesCompleted },
    { label: "Pass completion", v: (s) => summary[s].completionPct, fmt: (n) => `${n}%` },
    { label: "Pressures", v: (s) => summary[s].pressures },
  ];
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">penalty shoot-out excluded</span>}>Match stats</SectionTitle>
      <div className="mb-2 flex justify-between text-sm font-medium">
        <span className="flex items-center gap-1.5"><Swatch side="home" />{names.home}</span>
        <span className="flex items-center gap-1.5">{names.away}<Swatch side="away" /></span>
      </div>
      <ul className="space-y-2.5">
        {rows.map((r) => {
          const h = r.v("home"), a = r.v("away");
          const tot = (h ?? 0) + (a ?? 0);
          const f = (n: number | null) => (n == null ? "–" : r.fmt ? r.fmt(n) : String(n));
          return (
            <li key={r.label}>
              <div className="flex items-baseline justify-between text-sm">
                <span className="tabular font-mono">{f(h)}</span>
                <span className="text-xs text-muted">{r.label}</span>
                <span className="tabular font-mono">{f(a)}</span>
              </div>
              {h != null && a != null && tot > 0 && (
                <div className="mt-1 flex h-1.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
                  <div className="rounded-l-full" style={{ width: `${(h / tot) * 100}%`, background: HOME_COLOR }} />
                  <div className="rounded-r-full" style={{ width: `${(a / tot) * 100}%`, background: AWAY_COLOR }} />
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <p className="mt-3 text-xs text-muted">From StatsBomb&apos;s event data. Throw-ins are not counted as passes.</p>
    </Card>
  );
}

function ShotMap({ shots: list, names, selected, onSelect }: { shots: Shot[]; names: Record<Side, string>; selected: string | null; onSelect: (id: string) => void }) {
  // Home attacks right, away attacks left. Circle area follows xG.
  const r = (xg: number | null) => 0.9 + Math.sqrt(xg ?? 0.05) * 3.2;
  const pos = (s: Shot) => (s.side === "home" ? s.p : mirror(s.p));
  const ordered = [...list].sort((a, b) => (b.xg ?? 0) - (a.xg ?? 0)); // big marks underneath
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">{names.home} attack → · ← {names.away} attack</span>}>Shot map</SectionTitle>
      <PitchSvg board label={`Shot map: ${list.length} shots`}>
        {ordered.map((s) => {
          const q = pos(s);
          return (
            <g key={s.id} onClick={() => onSelect(s.id)} className="cursor-pointer">
              <title>{`${s.player} · ${fmtMinute(s.minute, s.second)} · ${s.outcome}${s.kind && s.kind !== "Open Play" ? ` (${s.kind})` : ""} · xG ${s.xg != null ? s.xg.toFixed(2) : "n/a"}`}</title>
              <circle cx={q.x} cy={q.y} r={r(s.xg) + 1.2} fill="transparent" />
              <Mark side={s.side} x={q.x} y={q.y} r={r(s.xg)} filled={s.goal} stroke={s.id === selected ? "#ffffff" : undefined} />
              {s.id === selected && <circle cx={q.x} cy={q.y} r={r(s.xg) + 1} fill="none" stroke="#fff" strokeWidth={0.4} strokeDasharray="1 0.8" />}
            </g>
          );
        })}
      </PitchSvg>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <span className="flex items-center gap-1.5"><Swatch side="home" /><span className="text-text">{names.home}</span></span>
        <span className="flex items-center gap-1.5"><Swatch side="away" /><span className="text-text">{names.away}</span></span>
        <span>filled = goal · hollow = no goal · bigger = higher xG</span>
        <span>Click a shot to see where everyone stood.</span>
      </div>
    </Card>
  );
}

function FreezeFrame({ shot, names }: { shot: Shot | null; names: Record<Side, string> }) {
  if (!shot) return <Card><SectionTitle>Shot freeze frame</SectionTitle><p className="text-sm text-muted">No shots in this match.</p></Card>;
  const other: Side = shot.side === "home" ? "away" : "home";
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">{names[shot.side]} attacking →</span>}>The moment of the shot</SectionTitle>
      <p className="mb-2 text-sm">
        <span className="font-semibold">{shot.player}</span> <span className="tabular font-mono text-muted">{fmtMinute(shot.minute, shot.second)}</span>{" "}
        · {shot.outcome}{shot.kind ? ` · ${shot.kind}` : ""}{shot.bodyPart ? ` · ${shot.bodyPart}` : ""} · xG <span className="tabular font-mono">{shot.xg != null ? shot.xg.toFixed(2) : "n/a"}</span>
      </p>
      <PitchSvg board label={`Freeze frame of ${shot.player}'s shot`}>
        <g>
          {shot.end && <line x1={shot.p.x} y1={shot.p.y} x2={shot.end.x} y2={shot.end.y} stroke="#e8eef9" strokeWidth={0.4} strokeDasharray="1.2 0.8" />}
          {shot.freeze.map((f, i) => (
            <g key={i}>
              <title>{`${f.name}${f.keeper ? " (goalkeeper)" : ""} · ${f.teammate ? names[shot.side] : names[other]}`}</title>
              <Mark side={f.teammate ? shot.side : other} x={f.p.x} y={f.p.y} r={1.1} filled />
              {f.keeper && <circle cx={f.p.x} cy={f.p.y} r={2} fill="none" stroke="#fbbf24" strokeWidth={0.4} />}
            </g>
          ))}
          <circle cx={shot.p.x} cy={shot.p.y} r={1.8} fill="#ffffff" stroke={COLOR[shot.side]} strokeWidth={0.6} />
        </g>
      </PitchSvg>
      <p className="mt-2 text-xs text-muted">
        {shot.freeze.length
          ? `White: shooter. ${names[shot.side]} and ${names[other]} players as StatsBomb recorded them at the moment of the shot; the amber ring is the goalkeeper. Dashed line: where the shot ended.`
          : "StatsBomb has no freeze frame for this shot (penalties and some older matches have none)."}
      </p>
    </Card>
  );
}

function XgRace({ shots: list, names }: { shots: Shot[]; names: Record<Side, string> }) {
  const pts = xgRace(list);
  const maxMin = Math.max(90, Math.ceil((pts.at(-1)?.minute ?? 90) / 15) * 15);
  const maxXg = Math.max(1, Math.ceil(Math.max(...pts.map((p) => Math.max(p.home, p.away))) * 2) / 2);
  const W = 640, H = 220, padL = 34, padB = 22, padT = 10, padR = 10;
  const x = (m: number) => padL + (Math.min(m, maxMin) / maxMin) * (W - padL - padR);
  const y = (v: number) => padT + (1 - v / maxXg) * (H - padT - padB);
  const step = (side: Side) => {
    let d = `M ${x(0)} ${y(0)}`;
    let prev = 0;
    for (const p of pts.slice(1)) {
      d += ` H ${x(p.minute)} V ${y(p[side])}`;
      prev = p[side];
    }
    return d + ` H ${x(maxMin)} V ${y(prev)}`;
  };
  const final = pts.at(-1)!;
  const ticks = Array.from({ length: maxMin / 15 + 1 }, (_, i) => i * 15);
  const yTicks = Array.from({ length: Math.round(maxXg / 0.5) + 1 }, (_, i) => i * 0.5);
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">cumulative StatsBomb xG; dots are goals</span>}>xG race</SectionTitle>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`xG race: ${names.home} ${final.home.toFixed(2)}, ${names.away} ${final.away.toFixed(2)}`}>
        {yTicks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="#233150" strokeWidth={1} />
            <text x={padL - 6} y={y(t) + 4} textAnchor="end" fontSize={10} fill="#93a3c0">{t.toFixed(1)}</text>
          </g>
        ))}
        {ticks.map((t) => <text key={t} x={x(t)} y={H - 6} textAnchor="middle" fontSize={10} fill="#93a3c0">{t}&apos;</text>)}
        {[45, 90, 105].filter((t) => t < maxMin).map((t) => <line key={t} x1={x(t)} x2={x(t)} y1={padT} y2={H - padB} stroke="#233150" strokeDasharray="3 3" />)}
        {(["home", "away"] as const).map((side) => <path key={side} d={step(side)} fill="none" stroke={COLOR[side]} strokeWidth={2} strokeLinejoin="round" />)}
        {pts.filter((p) => p.goal).map((p, i) => {
          const s = p.goal!;
          return (
            <g key={i}>
              <title>{`Goal, ${names[s]} · ${Math.floor(p.minute) + 1}'`}</title>
              {s === "home" ? <circle cx={x(p.minute)} cy={y(p[s])} r={5} fill={COLOR[s]} stroke="#111b30" strokeWidth={2} /> : <rect x={x(p.minute) - 4.5} y={y(p[s]) - 4.5} width={9} height={9} rx={1.5} fill={COLOR[s]} stroke="#111b30" strokeWidth={2} />}
            </g>
          );
        })}
      </svg>
      <div className="mt-1 flex flex-wrap gap-4 text-sm">
        {(["home", "away"] as const).map((s) => <span key={s} className="flex items-center gap-1.5"><Swatch side={s} />{names[s]} <span className="tabular font-mono">{final[s].toFixed(2)}</span></span>)}
      </div>
    </Card>
  );
}

function Network({ side, name, net }: { side: Side; name: string; net: PassNetwork }) {
  const byId = new Map(net.nodes.map((n) => [n.id, n]));
  const maxT = Math.max(1, ...net.nodes.map((n) => n.touches));
  const maxE = Math.max(1, ...net.edges.map((e) => e.count));
  const label = (p: Pt, n: { name: string }) => (
    <text x={p.x} y={p.y + 5.2} textAnchor="middle" fontSize={2.3} fill="#e8eef9" pointerEvents="none">{n.name}</text>
  );
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">{net.untilMinute != null ? `until ${net.untilMinute}' (first change)` : "whole match"} · {net.passes} passes</span>}>
        <span className="flex items-center gap-1.5"><Swatch side={side} />{name} passing network</span>
      </SectionTitle>
      {net.nodes.length < 2 ? (
        <p className="text-sm text-muted">Not enough completed passes before the first substitution to draw a network.</p>
      ) : (
        <PitchSvg board label={`${name} passing network`}>
          {net.edges.map((e) => {
            const a = byId.get(e.a)!, b = byId.get(e.b)!;
            return (
              <line key={`${e.a}-${e.b}`} x1={a.p.x} y1={a.p.y} x2={b.p.x} y2={b.p.y} stroke={COLOR[side]} strokeOpacity={0.25 + 0.6 * (e.count / maxE)} strokeWidth={0.25 + 1.4 * (e.count / maxE)} strokeLinecap="round">
                <title>{`${a.name} ↔ ${b.name}: ${e.count} passes`}</title>
              </line>
            );
          })}
          {net.nodes.map((n) => {
            const r = 1.4 + 1.8 * Math.sqrt(n.touches / maxT);
            return (
              <g key={n.id}>
                <title>{`${n.name}${n.number != null ? ` #${n.number}` : ""}: ${n.touches} completed passes made or received`}</title>
                <Mark side={side} x={n.p.x} y={n.p.y} r={r} filled />
                {n.number != null && <text x={n.p.x} y={n.p.y + 0.9} textAnchor="middle" fontSize={2.3} fontWeight={700} fill="#0b1324" pointerEvents="none">{n.number}</text>}
                {label(n.p, n)}
              </g>
            );
          })}
          <text x={PITCH_L - 1} y={PITCH_W + 2.4} textAnchor="end" fontSize={2.2} fill="#93a3c0">attacking →</text>
        </PitchSvg>
      )}
      <p className="mt-2 text-xs text-muted">Each player sits at the average spot where they passed and received. Lines join pairs with 3+ completed passes; thicker means more.</p>
    </Card>
  );
}

function Defence({ side, name, points }: { side: Side; name: string; points: Pt[] }) {
  const g = densityGrid(points, 12, 8);
  const max = Math.max(1, ...g.flat());
  const mx = medianX(points);
  return (
    <Card>
      <SectionTitle aside={<span className="text-xs text-muted">{points.length} actions</span>}>
        <span className="flex items-center gap-1.5"><Swatch side={side} />{name} defensive actions</span>
      </SectionTitle>
      <PitchSvg board label={`${name} defensive actions heatmap`}>
        {g.map((row, r) => row.map((n, c) => n > 0 && (
          <rect key={`${r}-${c}`} x={(c * PITCH_L) / 12 + 0.2} y={(r * PITCH_W) / 8 + 0.2} width={PITCH_L / 12 - 0.4} height={PITCH_W / 8 - 0.4} rx={0.5} fill={COLOR[side]} fillOpacity={0.1 + 0.75 * (n / max)}>
            <title>{`${n} defensive action${n === 1 ? "" : "s"}`}</title>
          </rect>
        )))}
        {mx != null && (
          <g pointerEvents="none">
            <line x1={mx} x2={mx} y1={0} y2={PITCH_W} stroke="#e8eef9" strokeWidth={0.4} strokeDasharray="1.5 1" />
            <text x={mx + 1} y={3} fontSize={2.3} fill="#e8eef9">median {mx} m</text>
          </g>
        )}
        <text x={PITCH_L - 1} y={PITCH_W + 2.4} textAnchor="end" fontSize={2.2} fill="#93a3c0">attacking →</text>
      </PitchSvg>
      <p className="mt-2 text-xs text-muted">
        Pressures, tackles, interceptions, recoveries, blocks, clearances and fouls, with {name}&apos;s own goal on the left. The dashed line is the median distance of those actions from their own goal: further right means they defended higher up the pitch.
      </p>
    </Card>
  );
}
