// Squad lists: team names and shirt-number -> player-name labels that the USER supplies for one analysis
// (PRODUCT_SPEC Amendment 7). SportIQ never guesses names: a name is shown only when the kit groups were
// resolved, a shirt number was read for that kit group, and the user's squad for that kit lists the number.
// Stored only in this browser (localStorage), like YouTube tags. Pure functions are tested in tests/squad.test.ts.

export type KitKey = "team_a" | "team_b";
export const KITS: readonly KitKey[] = ["team_a", "team_b"];

export interface KitSquad {
  team: string; // display name, e.g. "Real Madrid"; "" when not named
  players: Record<string, string>; // "9" -> "Karim Benzema"
  source: "manual" | "statsbomb";
}

export interface Squads {
  version: 1;
  team_a: KitSquad;
  team_b: KitSquad;
}

export const MAX_NAME = 60;
const NUMBER_FIRST = /^#?\s*(\d{1,2})\s*[.):\-–]?\s+(.+)$/;
const NUMBER_LAST = /^(.+?)\s*[,(\-–]?\s*#?(\d{1,2})\)?$/;

export function emptySquads(): Squads {
  return { version: 1, team_a: { team: "", players: {}, source: "manual" }, team_b: { team: "", players: {}, source: "manual" } };
}

export function storageKey(analysisId: string): string {
  return `sportiq.squads.v1.${analysisId}`;
}

function cleanName(s: string): string {
  // Plain text only: collapse whitespace, drop control characters, cap the length.
  return s.replace(/[\u0000-\u001f\u007f]/g, "").replace(/\s+/g, " ").trim().slice(0, MAX_NAME);
}

export interface ParseResult {
  players: Record<string, string>;
  errors: string[]; // one message per rejected line, with its line number
}

/** Parse pasted squad text: one player per line, "9 Karim Benzema", "#9 Benzema", "9. Benzema" or "Benzema 9". */
export function parseSquad(text: string): ParseResult {
  const players: Record<string, string> = {};
  const errors: string[] = [];
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (!line) return;
    let num: string | undefined;
    let name: string | undefined;
    const a = NUMBER_FIRST.exec(line);
    const b = a ? null : NUMBER_LAST.exec(line);
    if (a) [num, name] = [a[1], a[2]];
    else if (b) [name, num] = [b[1], b[2]];
    const n = num === undefined ? NaN : Number(num);
    const clean = name === undefined ? "" : cleanName(name);
    if (!Number.isInteger(n) || n < 1 || n > 99 || !clean) {
      errors.push(`Line ${i + 1}: "${line.slice(0, 40)}" needs a shirt number (1-99) and a name.`);
      return;
    }
    const key = String(n);
    if (players[key] && players[key] !== clean) {
      errors.push(`Line ${i + 1}: number ${n} is already ${players[key]}.`);
      return;
    }
    players[key] = clean;
  });
  return { players, errors };
}

/** The squad back as editable text, sorted by number. */
export function formatSquad(players: Record<string, string>): string {
  return Object.entries(players)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([n, name]) => `${n} ${name}`)
    .join("\n");
}

/** Validate untrusted JSON (from localStorage) into Squads; anything malformed is dropped. */
export function normaliseSquads(raw: unknown): Squads {
  const out = emptySquads();
  if (!raw || typeof raw !== "object") return out;
  for (const k of KITS) {
    const s = (raw as Record<string, unknown>)[k];
    if (!s || typeof s !== "object") continue;
    const team = typeof (s as KitSquad).team === "string" ? cleanName((s as KitSquad).team) : "";
    const players: Record<string, string> = {};
    const p = (s as KitSquad).players;
    if (p && typeof p === "object") {
      for (const [num, name] of Object.entries(p)) {
        const n = Number(num);
        if (Number.isInteger(n) && n >= 1 && n <= 99 && typeof name === "string" && cleanName(name)) players[String(n)] = cleanName(name);
      }
    }
    out[k] = { team, players, source: (s as KitSquad).source === "statsbomb" ? "statsbomb" : "manual" };
  }
  return out;
}

export function hasAnySquad(s: Squads): boolean {
  return KITS.some((k) => s[k].team !== "" || Object.keys(s[k].players).length > 0);
}

export function kitLabel(kit: string, squads: Squads | null): string {
  const letter = kit === "team_a" ? "A" : kit === "team_b" ? "B" : null;
  if (!letter) return kit === "unresolved" ? "Unresolved" : kit;
  const team = squads?.[kit as KitKey]?.team;
  return team ? `${team} (kit ${letter})` : `Kit group ${letter}`;
}

/** What to call each kit in a sentence: the user's team name, or "Kit A" and "Kit B" until there is one. */
export function kitNames(squads: Squads | null): Record<KitKey, string> {
  const [a, b] = [squads?.team_a.team.trim() || "Kit A", squads?.team_b.team.trim() || "Kit B"];
  return a.toLowerCase() === b.toLowerCase() ? { team_a: `${a} (kit A)`, team_b: `${b} (kit B)` } : { team_a: a, team_b: b };
}

export type NameLookup =
  | { status: "named"; name: string; team: string }
  | { status: "kits_unresolved" } // the number's team is unknown, so any name would be a guess
  | { status: "not_in_squad" }
  | { status: "no_squad" };

/** The user's name for a read shirt number, only when its kit group is known. */
export function lookupName(kit: string | null | undefined, number: number | null | undefined, kitsResolved: boolean, squads: Squads | null): NameLookup {
  if (!squads || !hasAnySquad(squads)) return { status: "no_squad" };
  if (!kitsResolved || (kit !== "team_a" && kit !== "team_b")) return { status: "kits_unresolved" };
  if (number == null) return { status: "not_in_squad" };
  const s = squads[kit];
  if (Object.keys(s.players).length === 0) return { status: "no_squad" };
  const name = s.players[String(number)];
  return name ? { status: "named", name, team: s.team } : { status: "not_in_squad" };
}

/** Match ID from a SportIQ match link (/matches/{competition}/{season}/{match}) or a bare number. */
export function parseMatchRef(input: string): number | null {
  const s = input.trim();
  if (/^\d{1,9}$/.test(s)) return Number(s);
  const m = /\/matches\/\d{1,9}\/\d{1,9}\/(\d{1,9})(?:[/?#]|$)/.exec(s);
  return m ? Number(m[1]) : null;
}

/** A StatsBomb lineup as squad players (number -> name). Nicknames are preferred when StatsBomb has one. */
export function playersFromLineup(lineup: { player_name: string; player_nickname: string | null; jersey_number: number }[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of lineup) {
    const n = p.jersey_number;
    const name = cleanName(p.player_nickname || p.player_name || "");
    if (Number.isInteger(n) && n >= 1 && n <= 99 && name && !out[String(n)]) out[String(n)] = name;
  }
  return out;
}

/** The squad lists this browser holds for an analysis; empty when there are none or storage is unavailable. */
export function loadSquads(analysisId: string): Squads {
  try {
    return normaliseSquads(JSON.parse(localStorage.getItem(storageKey(analysisId)) ?? "null"));
  } catch {
    return emptySquads();
  }
}
