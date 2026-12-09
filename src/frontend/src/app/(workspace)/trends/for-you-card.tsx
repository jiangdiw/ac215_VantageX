import { ArrowRight, FileText } from "lucide-react";
import Link from "next/link";

import { DRAFT_LINK_WIDTH, SCORE_HELP, ScoreHeader } from "@/components/score-header";
import { Badge, SectionHeading } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";
import { getTrendsForUser } from "@/lib/for-you";
import { draftHref, trendHref } from "@/lib/trend-format";
import { matchSummary } from "@/lib/trend-match";
import { TrendsError } from "@/lib/trends";
import { TRENDS_UNAVAILABLE } from "@/lib/trends-contract";

/**
 * "For you": ranked names that appear in the user's sources or profile topics, with where each was found. Keyword
 * matching on the server; the source text never leaves it. Shows the first `limit` names; with `seeAll`, a link to the
 * Trend radar page when there are more (used on the overview).
 */
export async function ForYouCard({ limit, seeAll = false }: { limit: number; seeAll?: boolean }) {
  const user = await getCurrentUser();
  let fy;
  try {
    fy = await getTrendsForUser(user.userId, user.profile.topics);
  } catch (err) {
    if (!(err instanceof TrendsError)) throw err;
    console.error("for-you trends failed:", err.message);
    return <p className="py-6 text-center text-sm text-muted">{TRENDS_UNAVAILABLE}</p>;
  }
  const items = fy.items.slice(0, limit);
  return (
    <>
      <SectionHeading
        title="For you"
        description={`Ranked names that appear in your sources or topics · checked ${fy.sources_checked} source${fy.sources_checked === 1 ? "" : "s"} against the top ${fy.names_checked} names`}
        action={
          fy.mode === "demo" ? (
            <Badge tone="warning">Demo data</Badge>
          ) : (
            <Badge tone="accent">{fy.items.length} matched</Badge>
          )
        }
      />
      {items.length === 0 ? (
        <p className="mt-4 text-sm text-muted">
          None of the ranked names appear in your sources yet.{" "}
          <Link href="/library" className="text-fg underline-offset-2 hover:underline">
            Add a paper or notes
          </Link>{" "}
          or{" "}
          <Link href="/account" className="text-fg underline-offset-2 hover:underline">
            your topics
          </Link>
          , and trends that touch your work show up here.
        </p>
      ) : (
        <>
          <ScoreHeader withDraft />
          <ul className="divide-y divide-line">
            {items.map((it) => (
              <li key={it.name} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <Link href={trendHref(it.name)} className="text-sm font-medium hover:underline">
                    {it.display}
                  </Link>
                  <p className="flex items-center gap-1.5 truncate text-xs text-muted">
                    <FileText className="size-3 shrink-0" aria-hidden />
                    <span className="truncate">In {matchSummary(it.matches)}</span>
                  </p>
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
          </ul>
        </>
      )}
      {seeAll && fy.items.length > items.length && (
        <Link href="/trends" className="mt-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-fg">
          See all {fy.items.length} on Trend radar <ArrowRight className="size-3" aria-hidden />
        </Link>
      )}
    </>
  );
}
