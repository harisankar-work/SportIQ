// StatsBomb open data: fetching and pure analysis.
//
// Licence (StatsBomb Public Data User Agreement): the data may be used for
// analysis and research; it must not be redistributed or provided to third
// parties, nor exploited commercially, and published analysis must carry the
// StatsBomb logo. So SportIQ never stores or bundles it: the browser fetches it
// from StatsBomb's own GitHub repository each time, for the person running the app.
//
// Coordinates: StatsBomb uses a 120 x 80 pitch with the origin top-left, and
// every event is recorded from the acting team's point of view, attacking
// towards x = 120. Values below are converted to metres on a 105 x 68 pitch.

export const SB_BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data";
const L = 105;
const W = 68;

export interface Pt {
  x: number;
  y: number;
}

export interface Competition {
  competition_id: number;
  season_id: number;
  competition_name: string;
  season_name: string;
  country_name: string;
  competition_gender: string;
  match_available_360: string | null;
}

export interface Match {
  match_id: number;
  match_date: string;
  kick_off: string | null;
  home_team: { home_team_id: number; home_team_name: string };
  away_team: { away_team_id: number; away_team_name: string };
  home_score: number;
  away_score: number;
  competition_stage?: { name: string };
  stadium?: { name: string } | null;
  competition: { competition_id: number; competition_name: string };
  season: { season_id: number; season_name: string };
  match_status_360?: string;
}

interface Named {
  id: number;
  name: string;
}

export interface SbEvent {
  id: string;
  index: number;
  period: number;
  minute: number;
  second: number;
  type: Named;
  team: Named;
  player?: Named;
  location?: number[];
  pass?: { recipient?: Named; end_location?: number[]; outcome?: Named; type?: Named };
  shot?: {
    statsbomb_xg?: number;
    end_location?: number[];
    outcome?: Named;
    body_part?: Named;
    type?: Named;
    freeze_frame?: { location: number[]; player: Named; position?: Named; teammate: boolean }[];
  };
  substitution?: { replacement?: Named };
  foul_committed?: { card?: Named };
  bad_behaviour?: { card?: Named };
  duel?: { type?: Named };
}

export interface LineupTeam {
  team_id: number;
  team_name: string;
  lineup: { player_id: number; player_name: string; player_nickname: string | null; jersey_number: number }[];
}

// ---------- fetching (browser, no storage) ----------

const cache = new Map<string, Promise<unknown>>();

export function sbUrl(path: string): string {
  return `${SB_BASE}/${path}`;
}

async function getJson<T>(path: string, fetchImpl: typeof fetch = fetch): Promise<T> {
  const url = sbUrl(path);
  let p = cache.get(url) as Promise<T> | undefined;
  if (!p) {
    p = fetchImpl(url).then((r) => {
      if (!r.ok) throw new Error(r.status === 404 ? "StatsBomb has no data at that address." : `StatsBomb data request failed (${r.status}).`);
      return r.json() as Promise<T>;
    });
    p.catch(() => cache.delete(url));
    cache.set(url, p);
  }
  return p;
}

export const fetchCompetitions = () => getJson<Competition[]>("competitions.json");
export const fetchMatches = (c: number, s: number) => getJson<Match[]>(`matches/${c}/${s}.json`);
export const fetchEvents = (m: number) => getJson<SbEvent[]>(`events/${m}.json`);
export const fetchLineups = (m: number) => getJson<LineupTeam[]>(`lineups/${m}.json`);

export function isId(v: unknown): v is number {
  return typeof v === "number" && Number.isInteger(v) && v > 0 && v < 1e9;
}

export function parseId(s: string | null | undefined): number | null {
  if (!s || !/^\d{1,9}$/.test(s)) return null;
  const n = Number(s);
  return isId(n) ? n : null;
}

// ---------- geometry ----------

export function toMetres(loc: number[] | undefined): Pt | null {
  if (!loc || loc.length < 2 || !Number.isFinite(loc[0]) || !Number.isFinite(loc[1])) return null;
  const r = (v: number) => Math.round(v * 10) / 10;
  return { x: r(Math.min(120, Math.max(0, loc[0])) * (L / 120)), y: r(Math.min(80, Math.max(0, loc[1])) * (W / 80)) };
}

/** Rotate 180 degrees, to show a team attacking right to left. */
export function mirror(p: Pt): Pt {
  return { x: Math.round((L - p.x) * 10) / 10, y: Math.round((W - p.y) * 10) / 10 };
}

// ---------- players ----------

export interface PlayerInfo {
  name: string; // nickname if StatsBomb has one, otherwise full name
  short: string;
  number: number | null;
}

export function playerMap(lineups: LineupTeam[]): Map<number, PlayerInfo> {
  const m = new Map<number, PlayerInfo>();
  for (const t of lineups) {
    for (const p of t.lineup) {
      const name = p.player_nickname || p.player_name;
      m.set(p.player_id, { name, short: shortName(name), number: p.jersey_number ?? null });
    }
  }
  return m;
}

const PARTICLES = new Set(["de", "di", "da", "do", "dos", "das", "del", "della", "van", "von", "der", "den", "la", "le", "ten", "ter", "mac", "el", "al", "ben", "bin"]);

/** Surname for chart labels, keeping particles: "Ángel Di María" -> "Di María". */
export function shortName(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length < 2) return name.trim();
  let i = parts.length - 1;
  while (i > 1 && PARTICLES.has(parts[i - 1].toLowerCase())) i -= 1;
  if (i === 1 && PARTICLES.has(parts[0].toLowerCase())) i = 0;
  return parts.slice(i).join(" ");
}

export function playerName(players: Map<number, PlayerInfo>, p?: Named): string {
  if (!p) return "Unknown";
  return players.get(p.id)?.name ?? p.name;
}

// ---------- shots ----------

export type Side = "home" | "away";

export interface FreezePlayer {
  p: Pt;
  teammate: boolean;
  keeper: boolean;
  name: string;
}

export interface Shot {
  id: string;
  side: Side;
  player: string;
  minute: number;
  second: number;
  period: number;
  xg: number | null;
  outcome: string;
  goal: boolean;
  onTarget: boolean;
  p: Pt; // attacking right
  end: Pt | null;
  bodyPart: string;
  kind: string; // Open Play, Penalty, Free Kick...
  freeze: FreezePlayer[];
}

const ON_TARGET = new Set(["Goal", "Saved", "Saved To Post"]);
const SHOOTOUT = 5;

export function sideOf(e: SbEvent, homeId: number): Side {
  return e.team.id === homeId ? "home" : "away";
}

/** Shots in play (periods 1-4). Penalty shoot-out kicks are left out; see shootout(). */
export function shots(events: SbEvent[], homeId: number, players: Map<number, PlayerInfo> = new Map()): Shot[] {
  const out: Shot[] = [];
  for (const e of events) {
    if (e.type.name !== "Shot" || e.period >= SHOOTOUT || !e.shot) continue;
    const p = toMetres(e.location);
    if (!p) continue;
    const outcome = e.shot.outcome?.name ?? "Unknown";
    const xg = e.shot.statsbomb_xg;
    out.push({
      id: e.id,
      side: sideOf(e, homeId),
      player: playerName(players, e.player),
      minute: e.minute,
      second: e.second,
      period: e.period,
      xg: typeof xg === "number" && Number.isFinite(xg) ? xg : null,
      outcome,
      goal: outcome === "Goal",
      onTarget: ON_TARGET.has(outcome),
      p,
      end: toMetres(e.shot.end_location),
      bodyPart: e.shot.body_part?.name ?? "",
      kind: e.shot.type?.name ?? "",
      freeze: (e.shot.freeze_frame ?? []).flatMap((f) => {
        const q = toMetres(f.location);
        return q ? [{ p: q, teammate: f.teammate, keeper: f.position?.name === "Goalkeeper", name: playerName(players, f.player) }] : [];
      }),
    });
  }
  return out;
}

export function shootout(events: SbEvent[], homeId: number): { home: number; away: number; kicks: number } | null {
  const k = events.filter((e) => e.type.name === "Shot" && e.period === SHOOTOUT);
  if (!k.length) return null;
  const g = (s: Side) => k.filter((e) => sideOf(e, homeId) === s && e.shot?.outcome?.name === "Goal").length;
  return { home: g("home"), away: g("away"), kicks: k.length };
}

export interface XgPoint {
  minute: number; // match minute incl. seconds
  home: number;
  away: number;
  goal: Side | null;
}

/** Cumulative xG step series, one point per shot, starting at 0. */
export function xgRace(list: Shot[]): XgPoint[] {
  const pts: XgPoint[] = [{ minute: 0, home: 0, away: 0, goal: null }];
  let h = 0;
  let a = 0;
  for (const s of [...list].sort((x, y) => x.minute * 60 + x.second - (y.minute * 60 + y.second))) {
    if (s.side === "home") h += s.xg ?? 0;
    else a += s.xg ?? 0;
    pts.push({ minute: s.minute + s.second / 60, home: Math.round(h * 100) / 100, away: Math.round(a * 100) / 100, goal: s.goal ? s.side : null });
  }
  return pts;
}

// ---------- team summary ----------

export interface TeamSummary {
  goals: number;
  shots: number;
  onTarget: number;
  xg: number | null; // null when StatsBomb gives no xG for this match
  passes: number;
  passesCompleted: number;
  completionPct: number | null;
  pressures: number;
}

export function teamSummary(events: SbEvent[], list: Shot[], side: Side, homeId: number): TeamSummary {
  const mine = list.filter((s) => s.side === side);
  const withXg = mine.filter((s) => s.xg != null);
  const ev = events.filter((e) => e.period < SHOOTOUT && sideOf(e, homeId) === side);
  const passes = ev.filter((e) => e.type.name === "Pass" && e.pass?.type?.name !== "Throw-in");
  const completed = passes.filter((e) => !e.pass?.outcome).length;
  const ownGoalsFor = ev.filter((e) => e.type.name === "Own Goal For").length;
  return {
    goals: mine.filter((s) => s.goal).length + ownGoalsFor,
    shots: mine.length,
    onTarget: mine.filter((s) => s.onTarget).length,
    xg: mine.length && withXg.length === mine.length ? Math.round(withXg.reduce((a, s) => a + (s.xg ?? 0), 0) * 100) / 100 : mine.length ? null : 0,
    passes: passes.length,
    passesCompleted: completed,
    completionPct: passes.length ? Math.round((completed / passes.length) * 1000) / 10 : null,
    pressures: ev.filter((e) => e.type.name === "Pressure").length,
  };
}

// ---------- passing network ----------

export interface NetNode {
  id: number;
  name: string;
  number: number | null;
  p: Pt;
  touches: number; // completed passes made + received in the window
}

export interface NetEdge {
  a: number;
  b: number;
  count: number;
}

export interface PassNetwork {
  nodes: NetNode[];
  edges: NetEdge[];
  untilMinute: number | null; // window ends at the team's first substitution or red card; null = whole match
  passes: number;
}

/**
 * Completed open passes between players, from kick-off until the team's first
 * substitution or sending-off (so the eleven stay comparable). Node position is
 * the average of where each player passed from and received.
 */
export function passNetwork(events: SbEvent[], teamId: number, players: Map<number, PlayerInfo>, minEdge = 3): PassNetwork {
  const stop = events.find(
    (e) =>
      e.team.id === teamId &&
      (e.type.name === "Substitution" ||
        /Red|Second Yellow/.test(e.foul_committed?.card?.name ?? "") ||
        /Red|Second Yellow/.test(e.bad_behaviour?.card?.name ?? "")),
  );
  const limit = stop ? stop.index : Infinity;
  const acc = new Map<number, { sx: number; sy: number; n: number; touches: number; fallback: string }>();
  const pairs = new Map<string, number>();
  let passes = 0;
  const add = (id: number, p: Pt | null, fallback: string) => {
    const cur = acc.get(id) ?? { sx: 0, sy: 0, n: 0, touches: 0, fallback };
    if (p) {
      cur.sx += p.x;
      cur.sy += p.y;
      cur.n += 1;
    }
    cur.touches += 1;
    acc.set(id, cur);
  };
  for (const e of events) {
    if (e.index >= limit) break;
    if (e.team.id !== teamId || e.type.name !== "Pass" || e.period >= SHOOTOUT) continue;
    const r = e.pass?.recipient;
    if (!e.player || !r || e.pass?.outcome) continue;
    const kind = e.pass?.type?.name;
    if (kind === "Throw-in" || kind === "Corner" || kind === "Kick Off") continue;
    passes += 1;
    add(e.player.id, toMetres(e.location), e.player.name);
    add(r.id, toMetres(e.pass?.end_location), r.name);
    const key = e.player.id < r.id ? `${e.player.id}-${r.id}` : `${r.id}-${e.player.id}`;
    pairs.set(key, (pairs.get(key) ?? 0) + 1);
  }
  const nodes: NetNode[] = [];
  for (const [id, v] of acc) {
    if (!v.n) continue;
    const info = players.get(id);
    nodes.push({ id, name: info?.short ?? v.fallback, number: info?.number ?? null, p: { x: Math.round((v.sx / v.n) * 10) / 10, y: Math.round((v.sy / v.n) * 10) / 10 }, touches: v.touches });
  }
  const ids = new Set(nodes.map((n) => n.id));
  const edges: NetEdge[] = [];
  for (const [k, count] of pairs) {
    const [a, b] = k.split("-").map(Number);
    if (count >= minEdge && ids.has(a) && ids.has(b)) edges.push({ a, b, count });
  }
  return { nodes, edges: edges.sort((x, y) => x.count - y.count), untilMinute: stop ? stop.minute : null, passes };
}

// ---------- defensive actions ----------

export const DEFENSIVE_TYPES = ["Pressure", "Interception", "Ball Recovery", "Block", "Clearance", "Foul Committed", "Duel"] as const;

/** Locations of a team's defensive actions, in that team's frame (own goal on the left). */
export function defensiveActions(events: SbEvent[], teamId: number, types: readonly string[] = DEFENSIVE_TYPES): { p: Pt; type: string }[] {
  const out: { p: Pt; type: string }[] = [];
  for (const e of events) {
    if (e.team.id !== teamId || e.period >= SHOOTOUT || !types.includes(e.type.name)) continue;
    if (e.type.name === "Duel" && e.duel?.type?.name !== "Tackle") continue;
    const p = toMetres(e.location);
    if (p) out.push({ p, type: e.type.name });
  }
  return out;
}

export function densityGrid(points: Pt[], cols = 12, rows = 8): number[][] {
  const g = Array.from({ length: rows }, () => new Array<number>(cols).fill(0));
  for (const p of points) {
    const c = Math.min(cols - 1, Math.floor((p.x / L) * cols));
    const r = Math.min(rows - 1, Math.floor((p.y / W) * rows));
    g[r][c] += 1;
  }
  return g;
}

/** Median x (metres from own goal line) of the points; null when fewer than `min`. */
export function medianX(points: Pt[], min = 10): number | null {
  if (points.length < min) return null;
  const xs = points.map((p) => p.x).sort((a, b) => a - b);
  const m = xs.length >> 1;
  return Math.round((xs.length % 2 ? xs[m] : (xs[m - 1] + xs[m]) / 2) * 10) / 10;
}

// ---------- key moments ----------

export interface KeyEvent {
  minute: number;
  second: number;
  side: Side;
  kind: "goal" | "own_goal" | "penalty_goal" | "yellow" | "second_yellow" | "red" | "sub";
  text: string;
}

export function keyEvents(events: SbEvent[], homeId: number, players: Map<number, PlayerInfo>): KeyEvent[] {
  const out: KeyEvent[] = [];
  for (const e of events) {
    if (e.period >= SHOOTOUT) continue;
    const side = sideOf(e, homeId);
    const who = playerName(players, e.player);
    if (e.type.name === "Shot" && e.shot?.outcome?.name === "Goal") {
      const pen = e.shot.type?.name === "Penalty";
      out.push({ minute: e.minute, second: e.second, side, kind: pen ? "penalty_goal" : "goal", text: pen ? `${who} (pen.)` : who });
    } else if (e.type.name === "Own Goal For") {
      out.push({ minute: e.minute, second: e.second, side, kind: "own_goal", text: "Own goal" });
    } else if (e.type.name === "Substitution") {
      out.push({ minute: e.minute, second: e.second, side, kind: "sub", text: `${playerName(players, e.substitution?.replacement)} on for ${who}` });
    } else {
      const card = e.foul_committed?.card?.name ?? e.bad_behaviour?.card?.name;
      if (card) {
        const kind = card === "Yellow Card" ? "yellow" : card === "Second Yellow" ? "second_yellow" : "red";
        out.push({ minute: e.minute, second: e.second, side, kind, text: who });
      }
    }
  }
  return out;
}

export function fmtMinute(minute: number, second = 0): string {
  return `${minute + (second > 0 ? 1 : 0)}'`;
}
