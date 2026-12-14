"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { LineChart, SERIES } from "@/components/charts";
import { DRAFT_LINK_WIDTH, SCORE_HELP, ScoreHeader } from "@/components/score-header";
import { Tooltip } from "@/components/tooltip";
import { Badge, SectionHeading, Skeleton, cx } from "@/components/ui";
import { dataThroughLabel, draftHref, momentumText, trendHref, weekLabel, weekRangeLabel } from "@/lib/trend-format";
import {
  RADAR_SOURCES,
  SOURCE_LABELS,
  TrendRadar as Radar,
  type RadarItem,
  type RadarSource,
} from "@/lib/trends-contract";

type State = { status: "loading" } | { status: "ready"; data: Radar } | { status: "error" };

/** Short facts under a radar name: when it surfaced and how its mentions moved; the model's reasons are on its page. */
export function facts(it: RadarItem): string {
  const parts = [];
  if (it.since) parts.push(`Since ${weekLabel(it.since)}`);
  const m = it.values ? momentumText(it.values) : "—";
  if (m === "New") parts.push("New in the last 4 weeks");
  else if (m !== "—") parts.push(`${m} mentions vs the 4 weeks before`);
  return parts.join(" · ") || "Open for details";
}

/**
 * Trend radar on the overview: the trend model's top names on one platform (or all), how often they were mentioned
 * per week, and why the model ranks them high. Data comes from GET /api/trends/radar; if the trend service fails the
 * card says so and the rest of the dashboard is unaffected.
 */
export function TrendRadar() {
  const [source, setSource] = useState<RadarSource>("all");
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let active = true;
    fetch(`/api/trends/radar?source=${source}`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then((json) => Radar.parse(json))
      .then((data) => active && setState({ status: "ready", data }))
      .catch(() => active && setState({ status: "error" }));
    return () => {
      active = false;
    };
  }, [source]);

  const data = state.status === "ready" ? state.data : null;
  const lines = data?.items.filter((it) => it.values) ?? [];

  return (
    <div>
      <SectionHeading
        title={
          <Tooltip content="Names that recently surfaced in AI papers, code, models and discussions, ranked by our trend model on how likely they are to keep getting attention. A ranking, not a guarantee.">
            Trend radar
          </Tooltip>
        }
        description="Weekly mentions of the trend model's top names"
        action={
          data?.mode === "demo" ? (
            <Badge tone="warning">Demo data</Badge>
          ) : data ? (
            <Badge tone="success">Data through {dataThroughLabel(data.as_of_week)}</Badge>
          ) : null
        }
      />

      <div role="tablist" aria-label="Platform" className="mt-4 flex flex-wrap gap-1">
        {RADAR_SOURCES.map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            aria-selected={source === s}
            onClick={() => {
              if (s === source) return;
              setState({ status: "loading" });
              setSource(s);
            }}
            className={cx(
              "rounded-full px-3 py-1 text-xs transition-colors",
              source === s ? "bg-surface-3 text-fg" : "text-muted hover:text-fg",
            )}
          >
            {SOURCE_LABELS[s]}
          </button>
        ))}
      </div>

      <div className="mt-4" role="tabpanel" aria-busy={state.status === "loading"}>
        {state.status === "loading" && <Skeleton className="h-[260px] rounded-xl" />}
        {state.status === "error" && (
          <p className="py-10 text-center text-sm text-muted">Trend data is unavailable right now. Try again later.</p>
        )}
        {data && data.items.length === 0 && (
          <p className="py-10 text-center text-sm text-muted">
            No ranked names surfaced on {SOURCE_LABELS[data.source]} recently.
          </p>
        )}
        {data && data.items.length > 0 && (
          <>
            {lines.length > 0 && data.weeks.length > 1 && (
              <LineChart
                labels={data.weeks.map(weekRangeLabel)}
                series={lines.map((it) => ({
                  name: it.display,
                  values: it.values ?? [],
                }))}
                unit={data.source === "all" ? "Mentions per week" : `${SOURCE_LABELS[data.source]} mentions per week`}
              />
            )}
            <ScoreHeader indent="pl-12" withDraft />
            <ol className="divide-y divide-line">
              {data.items.map((it, i) => (
                <li key={it.name} className="flex items-center gap-3 py-2.5">
                  <span className="w-4 text-xs text-subtle tabular-nums">{i + 1}</span>
                  <span
                    className="size-2 shrink-0 rounded-full"
                    style={{
                      background: it.values && i < SERIES.length ? SERIES[i] : "var(--vx-border-strong)",
                    }}
                    aria-hidden
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <Link href={trendHref(it.name)} className="text-sm font-medium hover:underline">
                        {it.display}
                      </Link>
                      <span className="text-xs text-subtle">
                        {it.sources.map((s) => SOURCE_LABELS[s] ?? s).join(" · ")}
                      </span>
                    </div>
                    <p className="truncate text-xs text-muted">{facts(it)}</p>
                  </div>
                  <span className="text-xs text-subtle tabular-nums" title={SCORE_HELP}>
                    {it.score.toFixed(2)}
                  </span>
                  <Link
                    href={draftHref(it.display)}
                    aria-label={`Draft a post about ${it.display}`}
                    className={`inline-flex ${DRAFT_LINK_WIDTH} shrink-0 items-center justify-center gap-1 rounded-full border border-line py-1 text-xs text-fg hover:border-line-strong hover:bg-surface-2`}
                  >
                    Draft <ArrowRight className="size-3" aria-hidden />
                  </Link>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
    </div>
  );
}
