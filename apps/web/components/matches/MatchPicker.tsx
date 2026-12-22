"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { fetchCompetitions, fetchMatches, type Competition, type Match } from "@/lib/statsbomb";
import { Card, ErrorNote } from "../ui";
import { Attribution } from "./Attribution";

const DEFAULT = { c: 43, s: 106 }; // FIFA World Cup 2022

function seasonKey(c: Competition) {
  return `${c.competition_id}:${c.season_id}`;
}

export function MatchPicker() {
  const [comps, setComps] = useState<Competition[] | null>(null);
  const [sel, setSel] = useState(`${DEFAULT.c}:${DEFAULT.s}`);
  const [loaded, setLoaded] = useState<{ key: string; list: Match[] } | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchCompetitions().then(setComps).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    const [c, s] = sel.split(":").map(Number);
    fetchMatches(c, s)
      .then((m) => setLoaded({ key: sel, list: [...m].sort((a, b) => b.match_date.localeCompare(a.match_date) || (b.kick_off ?? "").localeCompare(a.kick_off ?? "")) }))
      .catch((e: Error) => setError(e.message));
  }, [sel]);

  const groups = useMemo(() => {
    const g = new Map<string, Competition[]>();
    for (const c of comps ?? []) {
      const k = `${c.competition_name}${c.competition_gender === "female" && !/wom|frauen|liga f|nwsl/i.test(c.competition_name) ? " (women)" : ""}`;
      g.set(k, [...(g.get(k) ?? []), c]);
    }
    return [...g.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [comps]);

  const matches = loaded?.key === sel ? loaded.list : null;
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!matches) return null;
    return t ? matches.filter((m) => `${m.home_team.home_team_name} ${m.away_team.away_team_name} ${m.competition_stage?.name ?? ""}`.toLowerCase().includes(t)) : matches;
  }, [matches, q]);

  const [c, s] = sel.split(":");

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="flex-1 text-sm">
            <span className="text-muted">Competition and season</span>
            <select value={sel} onChange={(e) => setSel(e.target.value)} disabled={!comps} className="mt-1 w-full rounded-lg border border-line bg-ink px-3 py-2">
              {!comps && <option>Loading…</option>}
              {groups.map(([name, list]) => (
                <optgroup key={name} label={name}>
                  {list.map((x) => (
                    <option key={seasonKey(x)} value={seasonKey(x)}>
                      {x.competition_name} {x.season_name}{x.match_available_360 ? " · 360 freeze frames" : ""}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <label className="text-sm sm:w-64">
            <span className="text-muted">Find a team</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Argentina" className="mt-1 w-full rounded-lg border border-line bg-ink px-3 py-2" />
          </label>
        </div>
      </Card>

      {error && <ErrorNote>{error}</ErrorNote>}

      {!shown ? (
        <p className="text-sm text-muted">Loading matches from StatsBomb…</p>
      ) : shown.length === 0 ? (
        <p className="text-sm text-muted">No matches found.</p>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {shown.map((m) => (
            <li key={m.match_id}>
              <Link href={`/matches/${c}/${s}/${m.match_id}`} className="flex items-center gap-3 rounded-xl border border-line bg-panel/70 px-4 py-3 hover:border-lime">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">
                    {m.home_team.home_team_name} <span className="tabular font-mono text-lime">{m.home_score}–{m.away_score}</span> {m.away_team.away_team_name}
                  </p>
                  <p className="truncate text-xs text-muted">{m.match_date}{m.competition_stage?.name ? ` · ${m.competition_stage.name}` : ""}</p>
                </div>
                <span aria-hidden className="text-muted">→</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Attribution />
    </div>
  );
}
