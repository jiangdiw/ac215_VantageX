"use client";

/**
 * Hand-written charts for the dashboard (no chart library). Palette validated for the dark card
 * surface (#0f0f12) with the dataviz validator: diverging blue / red, categorical blue, orange, aqua.
 */
import { useEffect, useRef, useState } from "react";

import { cx } from "./ui";

const UP = "#3987e5"; // above usual (diverging pole)
const DOWN = "#e66767"; // below usual (diverging pole)
// Categorical slots, fixed order: 1-3 as validated; 4-5 (yellow, violet) for the trend page's one-line-per-platform chart.
export const SERIES = ["#3987e5", "#d95926", "#199e70", "#c9a227", "#9b6dd6"];
const GRID = "rgba(255,255,255,0.07)";
const AXIS = "rgba(255,255,255,0.16)";

function fmtRatio(r: number) {
  return `${r.toFixed(2)}×`;
}

export type FormatRow = { format: string; posts: number; median_ratio: number; share_above: number };

/** Diverging bars around 1× (the author's usual), on a log scale so 0.5× and 2× are equally far. */
export function DivergingBars({ rows }: { rows: FormatRow[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.log(2); // domain 0.5x .. 2x
  const pos = (r: number) => 50 + (Math.max(-max, Math.min(max, Math.log(r))) / max) * 50; // % from the left
  return (
    <div>
      <div className="mb-3 flex items-center gap-4 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: UP }} /> Above usual
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: DOWN }} /> Below usual
        </span>
      </div>
      <div className="relative" aria-hidden>
        {/* axis ticks */}
        <div className="mr-12 ml-[calc(120px+3rem)] flex justify-between pb-1 text-[11px] text-subtle tabular-nums">
          <span>0.5×</span>
          <span>1× usual</span>
          <span>2×</span>
        </div>
        <div className="space-y-1">
          {rows.map((row, i) => {
            const x = pos(row.median_ratio);
            const above = row.median_ratio >= 1;
            const left = above ? 50 : x;
            const width = Math.abs(x - 50);
            return (
              <div
                key={row.format}
                className={cx("relative flex h-8 items-center rounded-md", hover === i && "bg-white/[0.03]")}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
              >
                <span className="w-[120px] shrink-0 truncate pr-3 text-[13px] text-muted">{row.format}</span>
                <div className="relative mx-12 h-full flex-1">
                  <span className="absolute inset-y-0 left-1/2 w-px" style={{ background: AXIS }} />
                  <span className="absolute inset-y-0 left-1/4 w-px" style={{ background: GRID }} />
                  <span className="absolute inset-y-0 left-3/4 w-px" style={{ background: GRID }} />
                  <span
                    className="absolute top-1/2 h-3.5 -translate-y-1/2"
                    style={{
                      left: `${left}%`,
                      width: `${width}%`,
                      background: above ? UP : DOWN,
                      borderRadius: above ? "0 4px 4px 0" : "4px 0 0 4px",
                    }}
                  />
                  <span
                    className="absolute top-1/2 -translate-y-1/2 text-xs font-medium text-fg tabular-nums"
                    style={above ? { left: `calc(${x}% + 6px)` } : { right: `calc(${100 - x}% + 6px)` }}
                  >
                    {fmtRatio(row.median_ratio)}
                  </span>
                </div>
                {hover === i && (
                  <div className="pointer-events-none absolute top-full left-[calc(120px+3rem)] z-20 mt-1 w-64 rounded-lg border border-line-strong bg-surface-3 px-3 py-2 text-xs shadow-pop">
                    <p className="font-medium text-fg">{row.format}</p>
                    <p className="mt-1 text-muted">
                      Median {fmtRatio(row.median_ratio)} the author&apos;s usual · {row.posts.toLocaleString()} posts ·{" "}
                      {Math.round(row.share_above * 100)}% above usual
                    </p>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
      <div className="sr-only">
        <table>
        <caption>Median engagement vs the author&apos;s usual, by post format</caption>
        <thead>
          <tr>
            <th>Format</th>
            <th>Median × usual</th>
            <th>Posts</th>
            <th>Share above usual</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.format}>
              <td>{r.format}</td>
              <td>{fmtRatio(r.median_ratio)}</td>
              <td>{r.posts}</td>
              <td>{Math.round(r.share_above * 100)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
        </div>
    </div>
  );
}

export type Series = { name: string; values: number[] };

/** Multi-line chart (≤ 3 series) with a crosshair tooltip, legend and end labels. */
/** Smallest vertical distance between two line-end labels (px, 11px text). */
const LABEL_GAP = 12;

/**
 * Vertical positions for line-end labels so none overlap: labels keep their top-to-bottom order, each is at least
 * `gap` below the one above, and the stack is pushed back up if it runs past `max`. Returns positions in input order.
 */
export function spreadLabels(ys: number[], gap: number, min: number, max: number): number[] {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y || a.i - b.i);
  for (let k = 0; k < order.length; k++) {
    order[k].y = Math.max(order[k].y, min, k ? order[k - 1].y + gap : min);
  }
  for (let k = order.length - 1; k >= 0; k--) {
    order[k].y = Math.min(order[k].y, k < order.length - 1 ? order[k + 1].y - gap : max);
  }
  const out = new Array<number>(ys.length);
  for (const o of order) out[o.i] = o.y;
  return out;
}

export function LineChart({ labels, series, unit }: { labels: string[]; series: Series[]; unit: string }) {
  const [hover, setHover] = useState<number | null>(null);
  // Draw at the container's real width so text keeps its size on phones (no viewBox scaling).
  const [W, setW] = useState(640);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const H = 210;
  const pad = { l: 32, r: 96, t: 10, b: 24 };
  const all = series.flatMap((s) => s.values);
  const top = Math.max(10, Math.ceil(Math.max(0, ...all) / 10) * 10); // at least 10, so all-zero series still draw
  const x = (i: number) => pad.l + (i / (labels.length - 1)) * (W - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - v / top) * (H - pad.t - pad.b);
  const ticks = [0, top / 2, top];
  // Label every `tickStep`-th week so labels never touch: the widest label (about 6.5 px per character at 11 px,
  // plus a gap) divided by the space between two weeks at the current width. At least every second week.
  const widest = Math.max(...labels.map((l) => l.length)) * 6.5 + 12;
  const tickStep = Math.max(2, Math.ceil(widest / ((W - pad.l - pad.r) / Math.max(1, labels.length - 1))));
  const labelY = spreadLabels(
    series.map((s) => y(s.values[s.values.length - 1] ?? 0) + 4),
    LABEL_GAP,
    pad.t + 4,
    H - pad.b + 4,
  );

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-4 text-xs text-muted">
        {series.map((s, i) => (
          <span key={s.name} className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 rounded-full" style={{ background: SERIES[i] }} /> {s.name}
          </span>
        ))}
      </div>
      <div ref={box} className="relative">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          className="block max-w-full"
          role="img"
          aria-label={`${series.map((s) => s.name).join(", ")}: ${unit} by week`}
          onMouseLeave={() => setHover(null)}
          onMouseMove={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            const px = ((e.clientX - box.left) / box.width) * W;
            const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (labels.length - 1));
            setHover(i >= 0 && i < labels.length ? i : null);
          }}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke={t === 0 ? AXIS : GRID} />
              <text x={pad.l - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--vx-text-subtle)">
                {t}
              </text>
            </g>
          ))}
          {labels.map((l, i) =>
            // Counted back from the newest week, so the newest week is always labeled.
            (labels.length - 1 - i) % tickStep === 0 ? (
              <text key={l} x={x(i)} y={H - 6} textAnchor="middle" fontSize="11" fill="var(--vx-text-subtle)">
                {l}
              </text>
            ) : null,
          )}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke={AXIS} />}
          {series.map((s, si) => (
            <g key={s.name}>
              <polyline
                points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")}
                fill="none"
                stroke={SERIES[si]}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              <text x={x(s.values.length - 1) + 8} y={labelY[si]} fontSize="11" fill={SERIES[si]}>
                {s.name}
              </text>
              {hover !== null && (
                <circle cx={x(hover)} cy={y(s.values[hover])} r="4" fill={SERIES[si]} stroke="var(--vx-surface)" strokeWidth="2" />
              )}
            </g>
          ))}
        </svg>
        {hover !== null && (
          <div
            className="pointer-events-none absolute top-2 z-20 w-44 rounded-lg border border-line-strong bg-surface-3 px-3 py-2 text-xs shadow-pop"
            style={{ left: `clamp(0px, calc(${(x(hover) / W) * 100}% + 12px), calc(100% - 11rem))` }}
          >
            <p className="font-medium text-fg">{labels[hover]}</p>
            {series.map((s, si) => (
              <p key={s.name} className="mt-1 flex items-center justify-between gap-3 text-muted">
                <span className="inline-flex items-center gap-1.5">
                  <span className="size-2 rounded-full" style={{ background: SERIES[si] }} />
                  {s.name}
                </span>
                <span className="text-fg tabular-nums">{s.values[hover]}</span>
              </p>
            ))}
          </div>
        )}
      </div>
      <div className="sr-only">
        <table>
        <caption>{unit} by week</caption>
        <thead>
          <tr>
            <th>Week</th>
            {series.map((s) => (
              <th key={s.name}>{s.name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {labels.map((l, i) => (
            <tr key={l}>
              <td>{l}</td>
              {series.map((s) => (
                <td key={s.name}>{s.values[i]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
        </div>
    </div>
  );
}
