// Hand-made events only: StatsBomb data must not be copied into the repo.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  defensiveActions, densityGrid, keyEvents, medianX, mirror, parseId, passNetwork, playerMap, shootout, shortName, shots, teamSummary, toMetres, xgRace,
  type LineupTeam, type SbEvent,
} from "../lib/statsbomb.ts";

const HOME = 1, AWAY = 2;
const T = (id: number) => ({ id, name: id === HOME ? "Home FC" : "Away FC" });
const P = (id: number) => ({ id, name: `Player ${id}` });
let idx = 0;
function ev(e: Partial<SbEvent> & { type: string; team: number }): SbEvent {
  idx += 1;
  return { id: `e${idx}`, index: idx, period: 1, minute: 0, second: 0, ...e, type: { id: 0, name: e.type }, team: T(e.team) } as SbEvent;
}

const lineups: LineupTeam[] = [
  { team_id: HOME, team_name: "Home FC", lineup: [
    { player_id: 10, player_name: "Lionel Andrés Messi Cuccittini", player_nickname: "Lionel Messi", jersey_number: 10 },
    { player_id: 11, player_name: "Ángel Fabián Di María Hernández", player_nickname: "Ángel Di María", jersey_number: 11 },
    { player_id: 12, player_name: "Rodrigo De Paul", player_nickname: null, jersey_number: 7 },
  ] },
  { team_id: AWAY, team_name: "Away FC", lineup: [{ player_id: 20, player_name: "Kylian Mbappé Lottin", player_nickname: "Kylian Mbappé", jersey_number: 10 }] },
];
const players = playerMap(lineups);

function match(): SbEvent[] {
  idx = 0;
  const pass = (from: number, to: number, minute: number, loc = [60, 40], end = [70, 40]) =>
    ev({ type: "Pass", team: HOME, minute, player: P(from), location: loc, pass: { recipient: P(to), end_location: end } });
  return [
    pass(10, 11, 1), pass(11, 10, 2), pass(10, 11, 3, [50, 20], [60, 20]), pass(12, 10, 4),
    ev({ type: "Pass", team: HOME, minute: 5, player: P(10), location: [60, 40], pass: { recipient: P(12), end_location: [80, 40], outcome: { id: 9, name: "Incomplete" } } }),
    ev({ type: "Shot", team: HOME, minute: 22, second: 30, player: P(10), location: [108, 40], shot: { statsbomb_xg: 0.78, outcome: { id: 97, name: "Goal" }, type: { id: 88, name: "Penalty" }, end_location: [120, 38, 1], freeze_frame: [{ location: [119, 40], player: P(30), position: { id: 1, name: "Goalkeeper" }, teammate: false }] } }),
    ev({ type: "Shot", team: AWAY, minute: 30, player: P(20), location: [100, 30], shot: { statsbomb_xg: 0.1, outcome: { id: 100, name: "Saved" } } }),
    ev({ type: "Shot", team: AWAY, minute: 31, player: P(20), location: [90, 50], shot: { statsbomb_xg: 0.05, outcome: { id: 101, name: "Off T" } } }),
    ev({ type: "Pressure", team: AWAY, minute: 32, location: [30, 40] }),
    ev({ type: "Duel", team: AWAY, minute: 33, location: [20, 40], duel: { type: { id: 11, name: "Tackle" } } }),
    ev({ type: "Duel", team: AWAY, minute: 34, location: [25, 40], duel: { type: { id: 10, name: "Aerial Lost" } } }),
    ev({ type: "Foul Committed", team: AWAY, minute: 40, player: P(20), location: [50, 10], foul_committed: { card: { id: 7, name: "Yellow Card" } } }),
    ev({ type: "Substitution", team: HOME, minute: 60, player: P(11), substitution: { replacement: P(12) } }),
    pass(10, 11, 61), pass(10, 11, 62), pass(10, 11, 63), // after the sub: outside the network window
    ev({ type: "Own Goal For", team: AWAY, minute: 70 }),
    ev({ type: "Shot", team: HOME, period: 5, minute: 120, player: P(10), location: [108, 40], shot: { outcome: { id: 97, name: "Goal" } } }),
    ev({ type: "Shot", team: AWAY, period: 5, minute: 120, player: P(20), location: [108, 40], shot: { outcome: { id: 100, name: "Saved" } } }),
  ];
}

test("coordinates convert to metres and mirror", () => {
  assert.deepEqual(toMetres([120, 80]), { x: 105, y: 68 });
  assert.deepEqual(toMetres([60, 40]), { x: 52.5, y: 34 });
  assert.equal(toMetres(undefined), null);
  assert.deepEqual(mirror({ x: 100, y: 10 }), { x: 5, y: 58 });
  assert.equal(parseId("3869685"), 3869685);
  assert.equal(parseId("12a"), null);
  assert.equal(parseId("../x"), null);
});

test("player names use nicknames", () => {
  assert.equal(players.get(10)?.name, "Lionel Messi");
  assert.equal(players.get(10)?.short, "Messi");
  assert.equal(players.get(12)?.name, "Rodrigo De Paul");
  assert.equal(players.get(12)?.short, "De Paul");
  assert.equal(players.get(11)?.short, "Di María");
  assert.equal(shortName("Virgil van Dijk"), "van Dijk");
  assert.equal(shortName("Pedri"), "Pedri");
});

test("shots exclude the shoot-out, which is reported separately", () => {
  const e = match();
  const s = shots(e, HOME, players);
  assert.equal(s.length, 3);
  const pen = s[0];
  assert.equal(pen.goal, true);
  assert.equal(pen.player, "Lionel Messi");
  assert.equal(pen.kind, "Penalty");
  assert.deepEqual(pen.p, { x: 94.5, y: 34 });
  assert.equal(pen.freeze[0].keeper, true);
  assert.deepEqual(shootout(e, HOME), { home: 1, away: 0, kicks: 2 });
  const race = xgRace(s);
  assert.deepEqual(race.at(-1), { minute: 31, home: 0.78, away: 0.15, goal: null });
  assert.equal(race[1].goal, "home");
});

test("team summary", () => {
  const e = match();
  const s = shots(e, HOME, players);
  const h = teamSummary(e, s, "home", HOME);
  assert.equal(h.goals, 1);
  assert.equal(h.xg, 0.78);
  assert.equal(h.passes, 8);
  assert.equal(h.passesCompleted, 7);
  assert.equal(h.completionPct, 87.5);
  const a = teamSummary(e, s, "away", HOME);
  assert.equal(a.goals, 1); // own goal for
  assert.equal(a.onTarget, 1);
  assert.equal(a.pressures, 1);
  const noXg = teamSummary(e, s.map((x) => ({ ...x, xg: null })), "home", HOME);
  assert.equal(noXg.xg, null);
});

test("passing network stops at the first substitution", () => {
  const net = passNetwork(match(), HOME, players, 2);
  assert.equal(net.untilMinute, 60);
  assert.equal(net.passes, 4);
  const pair = net.edges.find((x) => (x.a === 10 && x.b === 11) || (x.a === 11 && x.b === 10));
  assert.equal(pair?.count, 3);
  assert.equal(net.edges.length, 1); // De Paul -> Messi happened once
  const messi = net.nodes.find((n) => n.id === 10)!;
  assert.equal(messi.name, "Messi");
  assert.equal(messi.touches, 4);
});

test("defensive actions keep tackles only among duels", () => {
  const d = defensiveActions(match(), AWAY);
  assert.deepEqual(d.map((x) => x.type), ["Pressure", "Duel", "Foul Committed"]);
  assert.equal(densityGrid(d.map((x) => x.p)).flat().reduce((a, b) => a + b, 0), 3);
  assert.equal(medianX(d.map((x) => x.p)), null); // too few
  assert.equal(medianX(d.map((x) => x.p), 3), 26.3);
});

test("key events", () => {
  const k = keyEvents(match(), HOME, players);
  assert.deepEqual(k.map((x) => x.kind), ["penalty_goal", "yellow", "sub", "own_goal"]);
  assert.equal(k[0].text, "Lionel Messi (pen.)");
  assert.equal(k[2].text, "Rodrigo De Paul on for Ángel Di María");
});
