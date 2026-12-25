// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  emptySquads, formatSquad, kitLabel, kitNames, lookupName, normaliseSquads, parseMatchRef, parseSquad, playersFromLineup,
} from "../lib/squad.ts";

test("parses common squad-list formats", () => {
  const r = parseSquad("9 Karim Benzema\n#7 Cristiano Ronaldo\n4. Sergio Ramos\nLuka Modrić 19\n  \n1) Iker Casillas\nBale, 11");
  assert.deepEqual(r.errors, []);
  assert.deepEqual(r.players, {
    "9": "Karim Benzema", "7": "Cristiano Ronaldo", "4": "Sergio Ramos", "19": "Luka Modrić", "1": "Iker Casillas", "11": "Bale",
  });
});

test("rejects lines without a valid number or name, and clashing numbers", () => {
  const r = parseSquad("Benzema\n0 Nobody\n100 Too Big\n9 Benzema\n9 Morata\n9 Benzema");
  assert.deepEqual(r.players, { "9": "Benzema" });
  assert.equal(r.errors.length, 4);
  assert.match(r.errors[3], /number 9 is already Benzema/);
});

test("names are plain, trimmed and capped", () => {
  const r = parseSquad(`10   Luka \u0007  Modrić   \n11 ${"x".repeat(200)}`);
  assert.equal(r.players["10"], "Luka Modrić");
  assert.equal(r.players["11"].length, 60);
});

test("format round-trips sorted by number", () => {
  const players = parseSquad("11 Bale\n9 Benzema\n1 Casillas").players;
  assert.equal(formatSquad(players), "1 Casillas\n9 Benzema\n11 Bale");
  assert.deepEqual(parseSquad(formatSquad(players)).players, players);
});

test("untrusted stored data is validated", () => {
  const s = normaliseSquads({ team_a: { team: " Real  Madrid ", players: { "9": "Benzema", "0": "bad", x: "bad", "12": 5 }, source: "statsbomb" }, team_b: "junk" });
  assert.deepEqual(s.team_a, { team: "Real Madrid", players: { "9": "Benzema" }, source: "statsbomb" });
  assert.deepEqual(s.team_b, emptySquads().team_b);
  assert.deepEqual(normaliseSquads(null), emptySquads());
});

test("a name is shown only for a resolved kit with that number in its squad", () => {
  const s = normaliseSquads({ team_a: { team: "Real Madrid", players: { "9": "Benzema" } }, team_b: { team: "Juventus", players: { "9": "Llorente" } } });
  assert.deepEqual(lookupName("team_a", 9, true, s), { status: "named", name: "Benzema", team: "Real Madrid" });
  assert.deepEqual(lookupName("team_b", 9, true, s), { status: "named", name: "Llorente", team: "Juventus" });
  // Kits unresolved: number 9 could be either team's, so no name.
  assert.deepEqual(lookupName("team_a", 9, false, s), { status: "kits_unresolved" });
  assert.deepEqual(lookupName("unresolved", 9, true, s), { status: "kits_unresolved" });
  assert.deepEqual(lookupName("team_a", 10, true, s), { status: "not_in_squad" });
  assert.deepEqual(lookupName("team_a", 9, true, emptySquads()), { status: "no_squad" });
});

test("kit labels use the team name when given", () => {
  const s = normaliseSquads({ team_a: { team: "Real Madrid", players: {} } });
  assert.equal(kitLabel("team_a", s), "Real Madrid (kit A)");
  assert.equal(kitLabel("team_b", s), "Kit group B");
  assert.equal(kitLabel("unresolved", s), "Unresolved");
});

test("match references from SportIQ links or IDs", () => {
  assert.equal(parseMatchRef("3869685"), 3869685);
  assert.equal(parseMatchRef("http://localhost:3000/matches/43/106/3869685"), 3869685);
  assert.equal(parseMatchRef("/matches/43/106/3869685?tab=shots"), 3869685);
  assert.equal(parseMatchRef("https://example.com/whatever"), null);
  assert.equal(parseMatchRef(""), null);
});

test("StatsBomb lineups become squad players, nickname first", () => {
  const p = playersFromLineup([
    { player_name: "Lionel Andrés Messi Cuccittini", player_nickname: "Lionel Messi", jersey_number: 10 },
    { player_name: "Ángel Fabián Di María Hernández", player_nickname: null, jersey_number: 11 },
    { player_name: "Bad Number", player_nickname: null, jersey_number: 0 },
  ]);
  assert.deepEqual(p, { "10": "Lionel Messi", "11": "Ángel Fabián Di María Hernández" });
});

test("kits are called by the user's team name, or by their letter until there is one", () => {
  const s = emptySquads();
  assert.deepEqual(kitNames(null), { team_a: "Kit A", team_b: "Kit B" });
  s.team_b.team = "Ecuador ";
  assert.deepEqual(kitNames(s), { team_a: "Kit A", team_b: "Ecuador" });
  s.team_a.team = "ecuador";
  assert.deepEqual(kitNames(s), { team_a: "ecuador (kit A)", team_b: "Ecuador (kit B)" });
});
