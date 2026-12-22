"use client";

import type { MouseEvent, ReactNode } from "react";

export const PITCH_L = 105;
export const PITCH_W = 68;
export interface Point {
  x: number;
  y: number;
}

// Validated pair (dark surface, CVD-safe with shape as second encoding: home circle, away square).
export const HOME_COLOR = "#6fa31f";
export const AWAY_COLOR = "#3b8fe0";
const PAD = 3;

/** Pitch in metres: x 0-105 left to right, y 0-68 from the far touchline (top) to the near one. */
export function PitchSvg({
  children,
  onPick,
  label,
  className = "",
  topLabel,
  board = false,
}: {
  children?: ReactNode;
  onPick?: (p: Point) => void;
  label: string;
  className?: string;
  topLabel?: string;
  /** Neutral tactics-board colours for charts, so team colours read clearly. */
  board?: boolean;
}) {
  function click(e: MouseEvent<SVGSVGElement>) {
    if (!onPick) return;
    const svg = e.currentTarget;
    const m = svg.getScreenCTM();
    if (!m) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    if (pt.x < -1 || pt.x > PITCH_L + 1 || pt.y < -1 || pt.y > PITCH_W + 1) return;
    onPick({ x: Math.min(PITCH_L, Math.max(0, pt.x)), y: Math.min(PITCH_W, Math.max(0, pt.y)) });
  }
  return (
    <svg
      viewBox={`${-PAD} ${-PAD} ${PITCH_L + 2 * PAD} ${PITCH_W + 2 * PAD}`}
      className={`w-full select-none rounded-lg border border-line ${board ? "bg-[#16223b]" : "bg-[#1d4424]"} ${onPick ? "cursor-crosshair" : ""} ${className}`}
      role={onPick ? "button" : "img"}
      aria-label={label}
      onClick={click}
    >
      <g fill="none" stroke={board ? "#93a3c0" : "#d8e6d8"} strokeOpacity={board ? 0.45 : 0.7} strokeWidth={0.35}>
        <rect x={0} y={0} width={PITCH_L} height={PITCH_W} />
        <line x1={52.5} y1={0} x2={52.5} y2={68} />
        <circle cx={52.5} cy={34} r={9.15} />
        <rect x={0} y={13.84} width={16.5} height={40.32} />
        <rect x={88.5} y={13.84} width={16.5} height={40.32} />
        <rect x={0} y={24.84} width={5.5} height={18.32} />
        <rect x={99.5} y={24.84} width={5.5} height={18.32} />
        <rect x={-1.6} y={30.34} width={1.6} height={7.32} />
        <rect x={105} y={30.34} width={1.6} height={7.32} />
        <path d="M 16.5 26.69 A 9.15 9.15 0 0 1 16.5 41.31" />
        <path d="M 88.5 26.69 A 9.15 9.15 0 0 0 88.5 41.31" />
      </g>
      <g fill="#d8e6d8" fillOpacity={0.7}>
        <circle cx={52.5} cy={34} r={0.4} />
        <circle cx={11} cy={34} r={0.4} />
        <circle cx={94} cy={34} r={0.4} />
      </g>
      {topLabel && (
        <text x={52.5} y={-0.9} textAnchor="middle" fontSize={2.2} fill="#cfe0cf">{topLabel}</text>
      )}
      {children}
    </svg>
  );
}
