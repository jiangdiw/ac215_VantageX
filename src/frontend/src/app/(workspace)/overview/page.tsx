import { ArrowRight, BookText, Check, FileText, Gauge, PenLine, Search, Sparkles } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { DivergingBars } from "@/components/charts";
import { Tooltip } from "@/components/tooltip";
import { Badge, ButtonLink, Card, SectionHeading, Skeleton, StatTile, cx } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";
import { getFormatStats } from "@/lib/format-stats";
import { listMaterials } from "@/lib/materials";
import { NICHE_LABELS } from "@/lib/niches";
import { listDraftRuns, usageStats } from "@/lib/runs";

import { ForYouCard } from "../trends/for-you-card";

import { TrendRadar } from "./trend-radar";

export const metadata: Metadata = { title: "Overview" };

/** "20261128" -> "Nov 28, 2026"; anything else is returned unchanged. */
function shortDate(yyyymmdd: string) {
  const m = /^(\d{4})(\d{2})(\d{2})$/.exec(yyyymmdd);
  if (!m) return yyyymmdd;
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

/**
 * "Your niche": the field and topics from the user's profile (Account page), and the peer snapshot the format card
 * and retrieval use (format stats the ML API serves for the snapshot its index holds; "—" when it is unreachable).
 */
async function NicheFacts() {
  const [{ profile }, formats] = await Promise.all([getCurrentUser(), getFormatStats()]);
  const facts: Array<[string, ReactNode]> = [
    ["Field", NICHE_LABELS[profile.niche] ?? profile.niche],
    ["Topics", profile.topics.trim() || <Link href="/account" className="text-muted hover:text-fg">Add topics</Link>],
    ["Peer accounts", formats?.authors ?? "—"],
    ["Labeled peer posts", formats?.posts_labeled.toLocaleString() ?? "—"],
    ["Peer snapshot", <span key="v" className="font-mono text-xs">{formats?.data_version ?? "—"}</span>],
    ["Refresh", <span key="r" className="text-subtle">{formats?.mode === "demo" ? "Demo data" : "With each peer snapshot"}</span>],
  ];
  return (
    <dl className="mt-3 space-y-2.5 text-sm">
      {facts.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4">
          <dt className="shrink-0 text-muted">{k}</dt>
          <dd className="min-w-0 truncate text-right">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The format card's body: median engagement vs the author's usual per post format, for the loaded peer snapshot. */
async function FormatCard() {
  const formats = await getFormatStats();
  const title = "What resonates in your niche, by format";
  if (!formats) {
    return (
      <>
        <SectionHeading title={title} description="Typical post vs its author's usual" />
        <p className="mt-5 text-sm text-muted">
          Format stats are not available right now: the peer index service is offline or has no stats for its snapshot.
        </p>
      </>
    );
  }
  return (
    <>
      <SectionHeading
        title={title}
        description={`Typical post vs its author's usual · ${formats.posts_labeled.toLocaleString()} peer posts`}
        action={
          <Badge>{formats.mode === "demo" ? "Demo data" : `Snapshot ${shortDate(formats.data_version.slice(0, 8))}`}</Badge>
        }
      />
      <div className="mt-5">
        <DivergingBars rows={formats.rows} />
      </div>
      <p className="mt-4 text-xs text-subtle">
        Hover a bar for its post count; small formats are noisy. A hint, not a rule: authors choose formats.
      </p>
    </>
  );
}

function hello() {
  const h = Number(new Date().toLocaleString("en-US", { hour: "numeric", hour12: false, timeZone: "America/New_York" }));
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

async function Greeting() {
  const user = await getCurrentUser();
  return (
    <>
      {hello()}, {(user.profile.displayName || user.name).split(" ")[0]}
    </>
  );
}

async function Workspace() {
  const user = await getCurrentUser();
  const [stats, materials] = await Promise.all([usageStats(user.userId), listMaterials(user.userId).catch(() => null)]);
  const publishable = materials?.filter((m) => m.permission === "publishable").length ?? 0;
  const steps = [
    { label: "Set your X handle and topics", done: Boolean(user.profile.xHandle), href: "/account" },
    { label: "Add a paper or notes", done: (materials?.length ?? 0) > 0, href: "/library" },
    { label: "Check an idea against your niche", done: stats.ideasChecked > 0, href: "/ideas" },
    { label: "Draft posts from an idea", done: stats.draftRuns > 0, href: "/ideas" },
  ];
  const done = steps.filter((s) => s.done).length;
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="grid grid-cols-2 content-start gap-4 lg:grid-cols-4">
        <StatTile
          label="Sources"
          icon={<BookText className="size-4" />}
          value={materials ? materials.length : "—"}
          hint={materials ? `${publishable} publishable` : "Unavailable"}
        />
        <StatTile label="Ideas checked" icon={<Search className="size-4" />} value={stats.ideasChecked} hint="Similar-post searches" />
        <StatTile
          label="Drafts written"
          icon={<PenLine className="size-4" />}
          value={stats.draftsWritten}
          hint={`${stats.draftRuns} draft run${stats.draftRuns === 1 ? "" : "s"}`}
        />
        <StatTile
          label={
            <Tooltip align="end" content="The typical resonance estimate of the ideas you checked: how similar recent peer posts did vs their authors' usual. Above 1× = your topics tend to land.">
              Idea resonance
            </Tooltip>
          }
          icon={<Gauge className="size-4" />}
          value={stats.avgKnn === null ? "—" : `${Math.exp(stats.avgKnn).toFixed(2)}×`}
          hint="Across your checked ideas"
        />
      </div>
      <Card className="p-5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-medium">Get started</h2>
          <span className="text-xs text-subtle tabular-nums">
            {done}/{steps.length}
          </span>
        </div>
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-surface-3">
          <div className="h-full rounded-full bg-accent" style={{ width: `${(done / steps.length) * 100}%` }} />
        </div>
        <ul className="mt-3 -mx-2">
          {steps.map((s) => (
            <li key={s.label}>
              <Link href={s.href} className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm hover:bg-surface-2">
                <span
                  className={cx(
                    "flex size-4 shrink-0 items-center justify-center rounded-full border",
                    s.done ? "border-success bg-success text-bg" : "border-line-strong",
                  )}
                >
                  {s.done && <Check className="size-3" strokeWidth={3} />}
                </span>
                <span className={cx(s.done ? "text-subtle line-through" : "text-fg")}>{s.label}</span>
              </Link>
            </li>
          ))}
          <li className="flex items-center gap-2.5 px-2 py-1.5 text-sm text-subtle">
            <span className="size-4 shrink-0 rounded-full border border-dashed border-line-strong" />
            Publish and review results <Badge className="ml-auto">Soon</Badge>
          </li>
        </ul>
      </Card>
    </div>
  );
}

function WorkspaceSkeleton() {
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-[108px] rounded-card" />
        ))}
      </div>
      <Skeleton className="h-[220px] rounded-card" />
    </div>
  );
}

async function RecentDrafts() {
  const user = await getCurrentUser();
  const runs = await listDraftRuns(user.userId, 5);
  if (runs.length === 0) {
    return (
      <p className="py-6 text-center text-sm text-muted">
        No drafts yet. <Link href="/ideas" className="text-fg underline underline-offset-4">Draft your first post</Link>.
      </p>
    );
  }
  return (
    <ul className="-mx-2 divide-y divide-line">
      {runs.map((r) => (
        <li key={r.id}>
          <Link href={`/ideas?run=${r.id}`} className="group flex items-center gap-3 rounded-lg px-2 py-2.5 hover:bg-surface-2">
            <FileText className="size-4 shrink-0 text-subtle" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm">{r.idea}</span>
              <span className="text-xs text-subtle">
                {r.drafts} drafts · {new Date(r.createdAt).toLocaleDateString("en-US", { month: "short", day: "numeric" })}
                {r.model ? ` · ${r.model}` : ""}
              </span>
            </span>
            <ArrowRight className="size-4 text-subtle opacity-0 transition-opacity group-hover:opacity-100" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function OverviewPage() {
  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-2 text-[11px] font-medium tracking-[0.12em] text-subtle uppercase">Overview</p>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight">
            <Suspense fallback="Welcome back">
              <Greeting />
            </Suspense>
          </h1>
          <p className="mt-1.5 text-[15px] text-muted">Your evidence, your ideas, and what is landing in your niche.</p>
        </div>
        <ButtonLink href="/ideas" variant="ai" size="lg">
          <Sparkles className="size-4 text-accent" /> New draft
        </ButtonLink>
      </header>

      <Suspense fallback={<WorkspaceSkeleton />}>
        <Workspace />
      </Suspense>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card className="p-5">
          <TrendRadar />
        </Card>
        <div className="space-y-6">
          <Card className="p-5">
            <Suspense fallback={<Skeleton className="h-40" />}>
              <ForYouCard limit={4} seeAll />
            </Suspense>
          </Card>
          <Card className="p-5">
            <SectionHeading title="Your niche" />
            <Suspense fallback={<Skeleton className="mt-3 h-28" />}>
              <NicheFacts />
            </Suspense>
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card className="p-5">
          <SectionHeading
            title="Recent drafts"
            description="Every draft run is saved. Reopen one to continue."
            action={
              <Link href="/ideas" className="text-[13px] text-muted hover:text-fg">
                Open studio
              </Link>
            }
          />
          <div className="mt-3">
            <Suspense fallback={<Skeleton className="h-32" />}>
              <RecentDrafts />
            </Suspense>
          </div>
        </Card>
        <Card className="p-5">
          <Suspense fallback={<Skeleton className="h-48" />}>
            <FormatCard />
          </Suspense>
        </Card>
      </div>
    </div>
  );
}
