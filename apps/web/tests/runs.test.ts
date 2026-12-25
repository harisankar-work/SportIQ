// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { afterMarker, insightsFrom, noRunsText, runDetails, runLabel, runMore, runsFrom, teamMoments, type Run } from "../lib/runs.ts";

const run = (over: Partial<Run> = {}): Run => ({
  track_id: "shot_001_track_07", shot_id: "shot_001", team_cluster: "team_b", start_seconds: 1, end_seconds: 2.6, speed_kmh: 21, scatter_m: 0.1, ...over,
});

test("runs come from the metric, and older results have none", () => {
  assert.deepEqual(runsFrom({ value: [run()] }), [run()]);
  assert.deepEqual(runsFrom({ value: null, status: "no_clear_run" }), []);
  assert.deepEqual(runsFrom(undefined), []);
});

test("a missing speed says why and never shows a zero", () => {
  assert.match(noRunsText("requires_pitch_calibration"), /Mark the pitch/);
  assert.match(noRunsText("requires_checked_calibration"), /five or more/);
  assert.match(noRunsText(undefined), /not available/);
  for (const s of ["requires_pitch_calibration", "requires_checked_calibration", "requires_closer_calibration", "requires_5_pictures_a_second", "no_clear_run", "x"]) assert.doesNotMatch(noRunsText(s), /\b0\b/);
});

test("runs are named by kit and segment, not as players", () => {
  assert.equal(runLabel(run()), "Kit B, segment 7");
  assert.equal(runLabel(run({ track_id: "shot_001_track_14b", team_cluster: "unresolved" })), "Kit not known, segment 14b");
  assert.doesNotMatch(runLabel(run()), /player/i);
});

test("run details read as a sentence, and older results have none", () => {
  const more = { moved_m: 11, start_area: "middle", end_area: "wing", opponent_within_m: 6 };
  assert.equal(runDetails(run(more)), "11 m, from the middle to the wing. An opponent was within 6 m at the start.");
  assert.equal(runDetails(run({ ...more, end_area: "middle", opponent_within_m: null })), "11 m, in the middle.");
  assert.equal(runDetails(run({ ...more, start_area: "wing", opponent_within_m: null })), "11 m, on the wing.");
  assert.equal(runDetails(run()), "");
});

test("how long a run lasted and how near the goal it came, and older results have none", () => {
  assert.equal(runMore(run({ kept_up_seconds: 2.6, goal_from_m: 43, goal_to_m: 33 })), "Kept running for at least 2.6 s. From 43 m to 33 m from the goal.");
  assert.equal(runMore(run({ kept_up_seconds: 1.6, goal_from_m: 10, goal_to_m: 10 })), "10 m from the goal.");
  assert.equal(runMore(run({ kept_up_seconds: 3, goal_from_m: null, goal_to_m: null })), "Kept running for at least 3.0 s.");
  assert.equal(runMore(run({ goal_from_m: 2, goal_to_m: 0 })), "From 2 m to 0 m from the goal.");
  assert.equal(runMore(run()), "");
});

test("the end third is worded as at least", () => {
  const value = { team_a: { in_end_third: { at_least: 8, timestamp_seconds: 14.6 } } };
  assert.deepEqual(teamMoments({ value }).map((m) => m.text), ["At least 8 in the third nearest one goal"]);
});

test("insights say who was counted, and never speak for the whole team", () => {
  const value = [
    { kind: "more_running", team_cluster: "team_b", running: 5, measured: 7, other_running: 0, other_measured: 6, timestamp_seconds: 14.8 },
    { kind: "ran_together", team_cluster: "team_b", seconds: 2.2, within_m: 7, timestamp_seconds: 14.8 },
    { kind: "towards_goal", runs: 6, of: 7, timestamp_seconds: 11.2 },
    { kind: "ended_in_box", runs: 4, of: 7, timestamp_seconds: 11.2 },
    { kind: "something_newer", timestamp_seconds: 1 },
  ];
  const list = insightsFrom({ value });
  assert.deepEqual(list.map((i) => i.text), [
    "5 of 7 from Kit B were running. None of the 6 from Kit A were.",
    "Two from Kit B ran together for at least 2.2 s.",
    "6 of 7 measured runs went towards the goal.",
    "4 of 7 measured runs ended in the penalty area.",
  ]);
  assert.match(list[0].detail, /could be measured/);
  assert.equal(insightsFrom({ value: [{ ...value[0], other_running: 1 }] })[0].text, "5 of 7 from Kit B were running. 1 of 6 from Kit A were.");
  assert.deepEqual(insightsFrom({ value: null, status: "requires_pitch_calibration" }), []);
  assert.deepEqual(insightsFrom(undefined), []);
});

test("a long run is worded at least, and doesn't claim to be the longest of everybody", () => {
  const [i] = insightsFrom({ value: [{ kind: "long_run", team_cluster: "team_b", track_id: "shot_001_track_33", seconds: 4.6, timestamp_seconds: 17, shot_id: "shot_001" }] });
  assert.equal(i.text, "One from Kit B kept running for at least 4.6 s.");
  assert.match(i.detail, /Others may have run for longer/);
  assert.equal(i.timestamp_seconds, 17);
});

test("after a marker: the most seen in the next three seconds of the same shot", () => {
  const shots = [{ shot_id: "shot_001", start_seconds: 0, end_seconds: 12 }, { shot_id: "shot_002", start_seconds: 12, end_seconds: 30 }];
  const metric = {
    value: null,
    over_time: [
      { shot_id: "shot_001", team_cluster: "team_b", timestamps: [4, 6, 8, 9.5, 11], running_together: [6, 0, 3, 7, 0], in_penalty_area: [9, 2, 5, 8, 0] },
      { shot_id: "shot_001", team_cluster: "team_a", timestamps: [6, 8], running_together: [0, 1], in_penalty_area: [4, 3] },
    ],
  };
  // The 9 before the mark and the 8 after the three seconds don't count.
  assert.deepEqual(afterMarker(metric, shots, 5.5), {
    seconds: 3,
    kits: [{ kit: "Kit A", text: "at least 4 in one penalty area" }, { kit: "Kit B", text: "at least 5 in one penalty area, at least 3 running at once" }],
  });
  assert.equal(afterMarker(metric, shots, 9.2)?.seconds, 2.8); // the shot ends first
  assert.equal(afterMarker(metric, shots, 11.2), null); // too little of the shot is left
  assert.equal(afterMarker(metric, shots, 10.5), null); // nobody counted is not "at least 0"
  assert.equal(afterMarker(metric, shots, 13), null); // another shot, without numbers
  assert.equal(afterMarker({ value: null, status: "requires_pitch_calibration" }, shots, 5.5), null);
  assert.equal(afterMarker(undefined, shots, 5.5), null);
});

test("the user's team names replace Kit A and Kit B", () => {
  const names = { team_a: "Qatar", team_b: "Ecuador" };
  assert.equal(runLabel(run(), names), "Ecuador, segment 7");
  assert.equal(runLabel(run({ team_cluster: null }), names), "Kit not known, segment 7");
  const value = [{ kind: "more_running", team_cluster: "team_b", running: 5, measured: 7, other_running: 0, other_measured: 6, timestamp_seconds: 14.8, shot_id: "shot_001" }];
  assert.equal(insightsFrom({ value }, names)[0].text, "5 of 7 from Ecuador were running. None of the 6 from Qatar were.");
  assert.equal(teamMoments({ value: { team_a: { in_penalty_area: { at_least: 4, timestamp_seconds: 13 } } } }, names)[0].kit, "Qatar");
  const metric = { value: null, over_time: [{ shot_id: "s", team_cluster: "team_b", timestamps: [1], running_together: [0], in_penalty_area: [5] }] };
  assert.equal(afterMarker(metric, [{ shot_id: "s", start_seconds: 0, end_seconds: 9 }], 0, names)?.kits[0].kit, "Ecuador");
});

test("team moments say at least, and leave out what is missing", () => {
  const value = { team_a: { running_together: null, in_penalty_area: { at_least: 4, timestamp_seconds: 13.2 } }, team_b: { running_together: { at_least: 4, timestamp_seconds: 14.6 }, in_penalty_area: null } };
  const list = teamMoments({ value });
  assert.deepEqual(list.map((m) => `${m.kit}: ${m.text}`), ["Kit A: At least 4 in one penalty area", "Kit B: At least 4 running at once"]);
  assert.deepEqual(teamMoments({ value: null, status: "requires_pitch_calibration" }), []);
  assert.deepEqual(teamMoments(undefined), []);
});
