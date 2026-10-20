import { ArrowRight, BookText, Check, FileText, Gauge, PenLine, Search, Sparkles } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { DivergingBars, LineChart } from "@/components/charts";
import { Tooltip } from "@/components/tooltip";
import { Badge, ButtonLink, Card, SectionHeading, Skeleton, StatTile, cx } from "@/components/ui";
import formats from "@/data/niche-formats.json";
import { getCurrentUser } from "@/lib/dal";
import { listMaterials } from "@/lib/materials";
import { listDraftRuns, usageStats } from "@/lib/runs";

export const metadata: Metadata = { title: "Overview" };

/** Illustrative only: the topic radar needs daily crawls (planned after MS2). */
const SAMPLE_WEEKS = ["Aug 24", "Aug 31", "Sep 7", "Sep 14", "Sep 21", "Sep 28", "Oct 5", "Oct 12"];
const SAMPLE_TOPICS = [
  { name: "Agents", values: [18, 21, 24, 23, 29, 33, 38, 41] },
  { name: "Evals", values: [22, 20, 23, 26, 25, 27, 26, 30] },
  { name: "RL post-training", values: [12, 14, 13, 17, 19, 18, 22, 25] },
];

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
          hint={materials ? `${publishable} publishable` : "Needs the ML API"}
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

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card className="p-5">
          <SectionHeading
            title="What resonates in your niche, by format"
            description={`Median engagement vs each author's usual · ${formats.posts_labeled.toLocaleString()} labeled posts`}
            action={<Badge tone="success">Live data</Badge>}
          />
          <div className="mt-5">
            <DivergingBars rows={formats.rows} />
          </div>
          <p className="mt-4 text-xs text-subtle">
            Snapshot <span className="font-mono">{formats.data_version}</span>. Correlational: authors choose formats,
            so this is a hint, not a rule.
          </p>
        </Card>
        <Card className="p-5">
          <SectionHeading
            title="Topic momentum"
            description="Posts per week in your niche mentioning each topic"
            action={<Badge tone="warning">Sample data</Badge>}
          />
          <div className="mt-5">
            <LineChart labels={SAMPLE_WEEKS} series={SAMPLE_TOPICS} unit="Posts per week" />
          </div>
          <p className="mt-4 text-xs text-subtle">
            Illustrative numbers. The topic radar needs daily crawls and arrives after MS2.
          </p>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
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
          <SectionHeading title="Your niche" />
          <dl className="mt-3 space-y-2.5 text-sm">
            <div className="flex justify-between">
              <dt className="text-muted">Field</dt>
              <dd>AI / ML research</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Peer index</dt>
              <dd className="font-mono text-xs">{formats.data_version}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Labeled peer posts</dt>
              <dd className="tabular-nums">{formats.posts_labeled.toLocaleString()}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-muted">Refresh</dt>
              <dd className="text-subtle">Manual snapshots · daily after MS2</dd>
            </div>
          </dl>
        </Card>
      </div>
    </div>
  );
}
