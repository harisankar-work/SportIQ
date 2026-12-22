// Pure helpers for manual pitch calibration (no React, no DOM), so they can be unit-tested.
// Pitch coordinates are metres on a 105 x 68 m pitch; y = 0 is the far touchline.

export const PITCH_LENGTH_M = 105;
export const PITCH_WIDTH_M = 68;
export const MIN_POINTS = 4;
export const MAX_POINTS = 20;

export interface Landmark {
  key: string;
  label: string;
  x: number;
  y: number;
}

export const LANDMARKS: Landmark[] = [
  { key: "centre_spot", label: "Centre spot", x: 52.5, y: 34 },
  { key: "halfway_far", label: "Halfway line × far touchline", x: 52.5, y: 0 },
  { key: "halfway_near", label: "Halfway line × near touchline", x: 52.5, y: 68 },
  { key: "centre_circle_far", label: "Centre circle × halfway (far)", x: 52.5, y: 24.85 },
  { key: "centre_circle_near", label: "Centre circle × halfway (near)", x: 52.5, y: 43.15 },
  { key: "centre_circle_left", label: "Centre circle, leftmost point", x: 43.35, y: 34 },
  { key: "centre_circle_right", label: "Centre circle, rightmost point", x: 61.65, y: 34 },
  { key: "left_box_far_corner", label: "Left penalty box, far corner", x: 16.5, y: 13.84 },
  { key: "left_box_near_corner", label: "Left penalty box, near corner", x: 16.5, y: 54.16 },
  { key: "right_box_far_corner", label: "Right penalty box, far corner", x: 88.5, y: 13.84 },
  { key: "right_box_near_corner", label: "Right penalty box, near corner", x: 88.5, y: 54.16 },
  { key: "left_six_far_corner", label: "Left six-yard box, far corner", x: 5.5, y: 24.84 },
  { key: "left_six_near_corner", label: "Left six-yard box, near corner", x: 5.5, y: 43.16 },
  { key: "right_six_far_corner", label: "Right six-yard box, far corner", x: 99.5, y: 24.84 },
  { key: "right_six_near_corner", label: "Right six-yard box, near corner", x: 99.5, y: 43.16 },
  { key: "left_penalty_spot", label: "Left penalty spot", x: 11, y: 34 },
  { key: "right_penalty_spot", label: "Right penalty spot", x: 94, y: 34 },
  { key: "corner_far_left", label: "Corner flag, far left", x: 0, y: 0 },
  { key: "corner_far_right", label: "Corner flag, far right", x: 105, y: 0 },
  { key: "corner_near_left", label: "Corner flag, near left", x: 0, y: 68 },
  { key: "corner_near_right", label: "Corner flag, near right", x: 105, y: 68 },
];

export interface MarkedPoint {
  landmark: string;
  image: [number, number]; // source-video pixels
}

export interface TimedCalibration {
  t: number;
  image_points: [number, number][];
  pitch_points: [number, number][];
}

/**
 * Map a click on a displayed video element to source-video pixels, accounting for
 * object-fit: contain letterboxing. Returns null for clicks on the letterbox bars.
 */
export function clientToSource(
  clientX: number,
  clientY: number,
  rect: { left: number; top: number; width: number; height: number },
  videoWidth: number,
  videoHeight: number,
): [number, number] | null {
  if (!videoWidth || !videoHeight || !rect.width || !rect.height) return null;
  const scale = Math.min(rect.width / videoWidth, rect.height / videoHeight);
  const dispW = videoWidth * scale;
  const dispH = videoHeight * scale;
  const offX = (rect.width - dispW) / 2;
  const offY = (rect.height - dispH) / 2;
  const x = (clientX - rect.left - offX) / scale;
  const y = (clientY - rect.top - offY) / scale;
  if (x < 0 || y < 0 || x > videoWidth || y > videoHeight) return null;
  return [Math.round(x * 10) / 10, Math.round(y * 10) / 10];
}

function polygonArea(pts: [number, number][]): number {
  // area of the convex hull (monotone chain) — enough to detect collinear sets
  const p = [...pts].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return 0;
  const cross = (o: number[], a: number[], b: number[]) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: [number, number][] = [];
  for (const q of p) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop();
    lower.push(q);
  }
  const upper: [number, number][] = [];
  for (let i = p.length - 1; i >= 0; i--) {
    const q = p[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop();
    upper.push(q);
  }
  const hull = lower.slice(0, -1).concat(upper.slice(0, -1));
  let a = 0;
  for (let i = 0; i < hull.length; i++) {
    const [x1, y1] = hull[i];
    const [x2, y2] = hull[(i + 1) % hull.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a) / 2;
}

export type Validation = { ok: true } | { ok: false; reason: string };

export function validatePoints(points: MarkedPoint[], videoWidth: number, videoHeight: number): Validation {
  if (points.length < MIN_POINTS) return { ok: false, reason: `Mark at least ${MIN_POINTS} landmarks (${points.length} so far).` };
  if (points.length > MAX_POINTS) return { ok: false, reason: `At most ${MAX_POINTS} landmarks.` };
  const keys = new Set(points.map((p) => p.landmark));
  if (keys.size !== points.length) return { ok: false, reason: "Each landmark can only be marked once." };
  if (points.some((p) => !LANDMARKS.find((l) => l.key === p.landmark))) return { ok: false, reason: "Unknown landmark." };
  const pitch = points.map((p) => {
    const l = LANDMARKS.find((m) => m.key === p.landmark)!;
    return [l.x, l.y] as [number, number];
  });
  if (polygonArea(pitch) < 50) return { ok: false, reason: "These landmarks lie almost on one line on the pitch. Add one off the line." };
  if (polygonArea(points.map((p) => p.image)) < 0.002 * videoWidth * videoHeight) {
    return { ok: false, reason: "The clicked points are too close together or on one line on screen." };
  }
  return { ok: true };
}

export function toCalibration(t: number, points: MarkedPoint[]): TimedCalibration {
  return {
    t: Math.round(t * 1000) / 1000,
    image_points: points.map((p) => p.image),
    pitch_points: points.map((p) => {
      const l = LANDMARKS.find((m) => m.key === p.landmark)!;
      return [l.x, l.y];
    }),
  };
}

/**
 * New analysis config: the previous config plus this calibration. A calibration for the
 * same shot window replaces the old one; demo-generator geometry is dropped once a user
 * calibrates, so the source label stays truthful.
 */
export function withCalibration(
  previous: Record<string, unknown>,
  calib: TimedCalibration,
  shotWindow: { start: number; end: number },
): Record<string, unknown> {
  const prior = (Array.isArray(previous.pitch_calibrations_by_time) ? previous.pitch_calibrations_by_time : []) as TimedCalibration[];
  const fromUser = previous.calibration_source !== "demo_generator";
  const kept = fromUser ? prior.filter((c) => !(c.t >= shotWindow.start && c.t < shotWindow.end)) : [];
  const next: Record<string, unknown> = { ...previous };
  delete next.pitch_calibrations;
  next.enable_pitch_calibration = true;
  next.calibration_source = "user";
  next.pitch_calibrations_by_time = [...kept, calib].sort((a, b) => a.t - b.t);
  return next;
}
