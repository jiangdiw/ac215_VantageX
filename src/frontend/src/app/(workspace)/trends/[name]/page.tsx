import { ArrowDownRight, ArrowLeft, ArrowUpRight, Sparkles } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { LineChart } from "@/components/charts";
import { Badge, ButtonLink, Card, PageHeader, SectionHeading, Skeleton, StatTile, cx } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";
import { getTrendDetail, TrendsError } from "@/lib/trends";
import { dataThroughLabel, draftHref, momentumText, weekRangeLabel } from "@/lib/trend-format";
import { SOURCE_LABELS, TRENDS_UNAVAILABLE } from "@/lib/trends-contract";

export const metadata: Metadata = { title: "Trend" };

type Params = Promise<{ name: string }>;

const label = (s: string) => SOURCE_LABELS[s] ?? s;

/**
 * One trending name: weekly mentions per platform, the model's score and the reasons behind it, and where it was
 * detected. Data from the trend API (server side); the trend model is explained here instead of on the overview.
 */
async function TrendView({ params }: { params: Params }) {
  await getCurrentUser(); // authorization (DAL), redirects without a session
  const { name } = await params;
  let detail;
  try {
    detail = await getTrendDetail(decodeURIComponent(name));
  } catch (err) {
    if (!(err instanceof TrendsError)) throw err;
    console.error("trend page failed:", err.message);
    return <p className="py-16 text-center text-sm text-muted">{TRENDS_UNAVAILABLE}</p>;
  }
  if (!detail) notFound();

  const platforms = Object.keys(detail.series);
  const total = detail.weeks.map((_, i) => platforms.reduce((sum, p) => sum + (detail.series[p][i] ?? 0), 0));
  const last4 = total.slice(-4).reduce((a, b) => a + b, 0);

  return (
    <div className="space-y-6">
      <Link href="/trends" className="inline-flex items-center gap-1 text-[13px] text-muted hover:text-fg">
        <ArrowLeft className="size-3.5" aria-hidden /> Trend radar
      </Link>
      <PageHeader
        eyebrow="Trend"
        title={detail.display}
        badge={detail.mode === "demo" ? <Badge tone="warning">Demo data</Badge> : <Badge>Data through {dataThroughLabel(detail.as_of_week)}</Badge>}
        subtitle={
          detail.detected_week
            ? `First surfaced on ${label(detail.source)} in the week of ${weekRangeLabel(detail.detected_week)}.`
            : `Surfaced on ${label(detail.source)}.`
        }
        action={
          <ButtonLink href={draftHref(detail.display)} variant="ai" size="lg">
            <Sparkles className="size-4 text-accent" /> Draft a post about it
          </ButtonLink>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile label="Trend score" value={detail.score.toFixed(2)} hint="Ranks names; not a probability" />
        <StatTile label="Mentions, last 4 weeks" value={last4.toLocaleString()} hint="All platforms" />
        <StatTile label="Momentum" value={momentumText(total)} hint="Last 4 weeks vs the 4 before" />
        <StatTile
          label="Platforms, last 4 weeks"
          value={detail.sources_last_4_weeks.length}
          hint={detail.sources_last_4_weeks.map(label).join(" · ") || "None"}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card className="p-5">
          <SectionHeading title="Weekly mentions by platform" description="Documents per week that mention the name (counts only)" />
          <div className="mt-5">
            {platforms.length && detail.weeks.length > 1 ? (
              <LineChart
                labels={detail.weeks.map(weekRangeLabel)}
                series={platforms.map((p) => ({ name: label(p), values: detail.series[p] }))}
                unit="Mentions per week"
              />
            ) : (
              <p className="py-10 text-center text-sm text-muted">No weekly counts for this name.</p>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHeading
            title="Why the model ranks it here"
            description="The features that moved this name's score most. Patterns learned from past weeks, not causes."
          />
          {detail.reasons.length ? (
            <ul className="mt-4 space-y-3">
              {detail.reasons.map((r) => {
                const up = r.effect === "raises";
                const Icon = up ? ArrowUpRight : ArrowDownRight;
                return (
                  <li key={r.label} className="flex items-start gap-2.5">
                    <Icon className={cx("mt-0.5 size-4 shrink-0", up ? "text-success" : "text-danger")} aria-hidden />
                    <div className="min-w-0">
                      <p className="text-sm">{r.label}</p>
                      <p className="text-xs text-subtle">{up ? "Raises" : "Lowers"} the score</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="mt-4 text-sm text-muted">The model gave no reasons for this name.</p>
          )}
          {detail.detections.length > 0 && (
            <>
              <h3 className="mt-6 text-[13px] font-medium text-muted">Detections</h3>
              <ul className="mt-2 divide-y divide-line text-sm">
                {detail.detections.map((d) => (
                  <li key={`${d.source}-${d.detected_week}`} className="flex justify-between py-2">
                    <span>
                      {label(d.source)}
                      <span className="text-subtle"> · {d.detected_week ? weekRangeLabel(d.detected_week) : "—"}</span>
                    </span>
                    <span className="tabular-nums text-subtle">{d.score.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

export default function TrendPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 rounded-[20px]" />}>
      <TrendView params={params} />
    </Suspense>
  );
}
