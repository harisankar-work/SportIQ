"use client";

import { useState } from "react";
import { fetchLineups, type LineupTeam } from "@/lib/statsbomb";
import {
  KITS, formatSquad, hasAnySquad, parseMatchRef, parseSquad, playersFromLineup, type KitKey, type Squads,
} from "@/lib/squad";
import { Card, ErrorNote, InfoTip, SectionTitle, Spinner } from "../ui";

const LETTER: Record<KitKey, string> = { team_a: "A", team_b: "B" };

export function SquadPanel({ squads, onChange, kitsResolved, palette, readNumbers }: {
  squads: Squads;
  onChange: (s: Squads) => void;
  kitsResolved: boolean;
  palette: Record<string, string> | null;
  readNumbers: Record<KitKey, number[]>; // shirt numbers read for each kit group
}) {
  const [drafts, setDrafts] = useState<Record<KitKey, string>>({ team_a: formatSquad(squads.team_a.players), team_b: formatSquad(squads.team_b.players) });
  const [errors, setErrors] = useState<Record<KitKey, string[]>>({ team_a: [], team_b: [] });
  const [matchRef, setMatchRef] = useState("");
  const [lineups, setLineups] = useState<LineupTeam[] | null>(null);
  const [sbBusy, setSbBusy] = useState(false);
  const [sbError, setSbError] = useState<string | null>(null);

  function setTeam(kit: KitKey, team: string) {
    onChange({ ...squads, [kit]: { ...squads[kit], team: team.slice(0, 60) } });
  }

  function applyText(kit: KitKey) {
    const r = parseSquad(drafts[kit]);
    setErrors((e) => ({ ...e, [kit]: r.errors }));
    onChange({ ...squads, [kit]: { ...squads[kit], players: r.players, source: "manual" } });
    // Keep the user's text when a line was rejected, so they can fix it; tidy it otherwise.
    if (r.errors.length === 0) setDrafts((d) => ({ ...d, [kit]: formatSquad(r.players) }));
  }

  async function loadLineups() {
    const id = parseMatchRef(matchRef);
    setSbError(null);
    setLineups(null);
    if (id == null) {
      setSbError("Paste a link to a match page on this site (/matches/…/…/…) or a StatsBomb match ID.");
      return;
    }
    setSbBusy(true);
    try {
      const l = await fetchLineups(id);
      if (!Array.isArray(l) || l.length !== 2) throw new Error("That match has no lineups in StatsBomb's open data.");
      setLineups(l);
    } catch (e) {
      setSbError(e instanceof Error ? e.message : "Could not load lineups.");
    } finally {
      setSbBusy(false);
    }
  }

  function applyLineups(teamForKitA: 0 | 1) {
    if (!lineups) return;
    const pick = (t: LineupTeam) => ({ team: t.team_name, players: playersFromLineup(t.lineup), source: "statsbomb" as const });
    const a = pick(lineups[teamForKitA]);
    const b = pick(lineups[1 - teamForKitA]);
    onChange({ ...squads, team_a: a, team_b: b });
    setDrafts({ team_a: formatSquad(a.players), team_b: formatSquad(b.players) });
    setErrors({ team_a: [], team_b: [] });
    setLineups(null);
  }

  function clearAll() {
    if (!confirm("Remove both squad lists for this analysis?")) return;
    onChange({ version: 1, team_a: { team: "", players: {}, source: "manual" }, team_b: { team: "", players: {}, source: "manual" } });
    setDrafts({ team_a: "", team_b: "" });
    setErrors({ team_a: [], team_b: [] });
  }

  const fromStatsBomb = KITS.some((k) => squads[k].source === "statsbomb" && Object.keys(squads[k].players).length > 0);

  return (
    <Card className="no-print">
      <SectionTitle
        aside={
          <InfoTip text="You name the teams and list each squad's shirt numbers. SportIQ never guesses names: a name appears only when the kit groups were resolved, a shirt number was read for that kit, and your list has that number. Squad lists are saved only in this browser." />
        }
      >
        Team names and squad lists
      </SectionTitle>
      <p className="mb-4 text-sm text-muted">
        Type the club or country behind each kit, and the page uses it for runs, insights and markers. To see player names too, paste each squad, one player per line (e.g. <span className="font-mono text-text">9 Karim Benzema</span>).
        A squad list is for one match: highlight compilations mix matches, so names there can be wrong.
      </p>
      {!kitsResolved && (
        <p className="mb-4 rounded-lg border border-limited/40 bg-limited/5 p-3 text-sm text-limited">
          Kit groups are unresolved for this clip, so a shirt number can&apos;t be matched to either team&apos;s squad. Names will not be shown.
        </p>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {KITS.map((kit) => {
          const players = squads[kit].players;
          const read = readNumbers[kit];
          const matched = read.filter((n) => players[String(n)]);
          return (
            <div key={kit} className="rounded-xl border border-line p-4">
              <label className="mb-1 flex items-center gap-2 text-xs font-medium text-muted" htmlFor={`team-${kit}`}>
                <span className="h-3 w-3 rounded-sm border border-line" style={{ background: palette?.[kit] ?? "#94a3b8" }} />
                Kit group {LETTER[kit]}: team name
              </label>
              <input
                id={`team-${kit}`}
                value={squads[kit].team}
                onChange={(e) => setTeam(kit, e.target.value)}
                placeholder={kit === "team_a" ? "e.g. Real Madrid" : "e.g. Juventus"}
                maxLength={60}
                className="mb-3 w-full rounded-lg border border-line bg-ink px-3 py-2 text-sm"
              />
              <label className="mb-1 block text-xs font-medium text-muted" htmlFor={`squad-${kit}`}>Squad: number and name, one per line</label>
              <textarea
                id={`squad-${kit}`}
                value={drafts[kit]}
                onChange={(e) => setDrafts((d) => ({ ...d, [kit]: e.target.value }))}
                onBlur={() => applyText(kit)}
                rows={6}
                spellCheck={false}
                placeholder={"1 Goalkeeper Name\n9 Striker Name"}
                className="w-full rounded-lg border border-line bg-ink px-3 py-2 font-mono text-sm"
              />
              {errors[kit].length > 0 && (
                <ul className="mt-2 space-y-1 text-xs text-danger">
                  {errors[kit].slice(0, 5).map((e) => <li key={e}>{e}</li>)}
                  {errors[kit].length > 5 && <li>…and {errors[kit].length - 5} more</li>}
                </ul>
              )}
              <p className="mt-2 text-xs text-muted">
                {Object.keys(players).length} players listed
                {read.length > 0 && kitsResolved ? ` · ${matched.length} of ${read.length} read numbers matched` : ""}
              </p>
            </div>
          );
        })}
      </div>

      <div className="mt-4 rounded-xl border border-line p-4">
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="sb-match">Or fill both from a StatsBomb match (open data)</label>
        <div className="flex flex-wrap gap-2">
          <input
            id="sb-match"
            value={matchRef}
            onChange={(e) => setMatchRef(e.target.value)}
            placeholder="Link to a match page on this site, or a match ID"
            className="min-w-0 flex-1 rounded-lg border border-line bg-ink px-3 py-2 text-sm"
          />
          <button type="button" onClick={loadLineups} disabled={sbBusy} className="inline-flex items-center gap-2 rounded-lg border border-line bg-panel-2 px-3 py-2 text-sm hover:border-lime disabled:opacity-60">
            {sbBusy && <Spinner />} Load lineups
          </button>
        </div>
        {sbError && <div className="mt-2"><ErrorNote>{sbError}</ErrorNote></div>}
        {lineups && (
          <div className="mt-3 text-sm">
            <p className="mb-2 text-muted">Which team wears kit group A in this clip? Check the colours in the video first.</p>
            <div className="flex flex-wrap gap-2">
              {lineups.map((t, i) => (
                <button key={t.team_id} type="button" onClick={() => applyLineups(i as 0 | 1)} className="rounded-lg border border-line px-3 py-2 hover:border-lime">
                  Kit A = {t.team_name}
                </button>
              ))}
            </div>
          </div>
        )}
        {fromStatsBomb && <p className="mt-2 text-xs text-muted">Lineups: StatsBomb open data, loaded in your browser and kept only here.</p>}
      </div>

      {hasAnySquad(squads) && (
        <button type="button" onClick={clearAll} className="mt-3 text-xs text-muted underline hover:text-text">Clear squad lists</button>
      )}
    </Card>
  );
}
