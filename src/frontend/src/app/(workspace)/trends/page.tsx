import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { SCORE_HELP, ScoreHeader } from "@/components/score-header";
import { Badge, Card, PageHeader, SectionHeading, Skeleton } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";
import { dataThroughLabel, trendHref, weekLabel } from "@/lib/trend-format";
import { getTrendList, TrendsError, type TrendList } from "@/lib/trends";
import { SOURCE_LABELS, TRENDS_UNAVAILABLE } from "@/lib/trends-contract";

import { TrendRadar } from "../overview/trend-radar";

import { ForYouCard } from "./for-you-card";

export const metadata: Metadata = { title: "Trend radar" };

/** How many names the full ranking lists. */
const RANKED_LIMIT = 30;

/** A ranked list from the trend API, or null when the trend service fails (logged on the server). */
async function load(view: "lasting" | "new", limit: number): Promise<TrendList | null> {
  await getCurrentUser(); // authorization (DAL)
  try {
    return await getTrendList(view, limit);
  } catch (err) {
    if (!(err instanceof TrendsError)) throw err;
    console.error("trend list failed:", err.message);
    return null;
  }
}

/** Ranked names as rows: rank, name (links to its trend page), platforms, first week, score. */
function NameRows({ list, empty }: { list: TrendList | null; empty: string }) {
  if (!list) return <p className="py-8 text-center text-sm text-muted">{TRENDS_UNAVAILABLE}</p>;
  if (!list.items.length) return <p className="py-8 text-center text-sm text-muted">{empty}</p>;
  return (
    <>
      <ScoreHeader indent="pl-8" />
      <ol className="divide-y divide-line">
        {list.items.map((it, i) => (
          <li key={it.name} className="flex items-center gap-3 py-2.5">
            <span className="w-5 text-xs text-subtle tabular-nums">{i + 1}</span>
            <div className="min-w-0 flex-1">
              <Link href={trendHref(it.name)} className="text-sm font-medium hover:underline">
                {it.display}
              </Link>
              <p className="truncate text-xs text-subtle">
                {[it.since && `Since ${weekLabel(it.since)}`, it.sources.map((s) => SOURCE_LABELS[s] ?? s).join(" · ")]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
            <span className="text-xs text-subtle tabular-nums" title={SCORE_HELP}>
              {it.score.toFixed(2)}
            </span>
          </li>
        ))}
      </ol>
    </>
  );
}

/** The model's full ranking (one entry per name, best first). */
async function Ranked() {
  const list = await load("lasting", RANKED_LIMIT);
  return (
    <>
      <SectionHeading
        title="All ranked names"
        description="Every name the trend model scored recently, most likely to keep getting attention first"
        action={
          list &&
          (list.mode === "demo" ? (
            <Badge tone="warning">Demo data</Badge>
          ) : (
            <Badge>Data through {dataThroughLabel(list.as_of_week)}</Badge>
          ))
        }
      />
      <NameRows list={list} empty="No ranked names yet." />
    </>
  );
}

/** Names whose burst was detected in the as-of week. */
async function NewThisWeek() {
  const list = await load("new", 10);
  return (
    <>
      <SectionHeading title="New this week" description="Names that first surfaced in the latest week of data" />
      <NameRows list={list} empty="No new names this week." />
    </>
  );
}

/**
 * Trend radar: the trend model's output in one place. The chart and platform picker (shared with the overview), the
 * full ranking, and the names that are new this week; every name links to its own trend page.
 */
export default function TrendsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Trend radar"
        title="What is rising in AI"
        subtitle="Names that recently surfaced in arXiv papers, Hacker News, GitHub and Hugging Face, ranked by our trend model on how likely they are to keep getting attention. Open a name for its weekly mentions and why the model ranks it there."
      />
      <Card className="p-5">
        <Suspense fallback={<Skeleton className="h-32" />}>
          <ForYouCard limit={8} />
        </Suspense>
      </Card>
      <Card className="p-5">
        <TrendRadar />
      </Card>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card className="p-5">
          <Suspense fallback={<Skeleton className="h-96" />}>
            <Ranked />
          </Suspense>
        </Card>
        <Card className="p-5">
          <Suspense fallback={<Skeleton className="h-64" />}>
            <NewThisWeek />
          </Suspense>
        </Card>
      </div>
    </div>
  );
}
