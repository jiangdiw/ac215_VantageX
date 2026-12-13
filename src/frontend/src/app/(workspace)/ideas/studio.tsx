"use client";

import { Check, ChevronRight, History, Search, Sparkles } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Tooltip } from "@/components/tooltip";
import { Badge, Button, Card, Select, Skeleton, Spinner, Textarea, cx } from "@/components/ui";
import type { DraftResponse } from "@/lib/drafts-contract";
import { liveQuery } from "@/lib/live-query";
import type { Material, MaterialList } from "@/lib/materials-contract";
import type { RetrieveResponse, RetrievedPost } from "@/lib/retrieval-contract";
import type { DraftRunDetail, DraftRunSummary } from "@/lib/runs";
import type { TrendSuggestion } from "@/lib/trends-contract";

import { DraftResults, quote } from "./drafts";
import { PostCard } from "./post-card";
import { PublishHistory } from "./publish-history";
import { SourcesPicker } from "./sources-picker";
import { TrendingRow } from "./trending-row";

const N_DRAFTS = 3;

type Busy = "search" | "draft" | "open" | null;
/** Where similar posts come from: our researchers (scored) or a live Bluesky search (keyword, unscored). */
type Source = "researchers" | "bluesky";
type Drafts = { idea: string; res: DraftResponse; savedAt?: string };

async function call<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error ?? `Request failed (${res.status})`);
  return json as T;
}

function ago(iso: string): string {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h ago`;
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

/** Sources → idea → similar posts → drafts → publish: where the user is in the flow. */
function FlowStrip({ steps }: { steps: Array<{ label: string; done: boolean; href?: string }> }) {
  const current = steps.findIndex((s) => !s.done);
  return (
    <ol className="flex flex-wrap items-center gap-1.5 text-[13px]" aria-label="Progress">
      {steps.map((s, i) => {
        const body = (
          <span
            className={cx(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1",
              s.done && "border-success/25 bg-success/5 text-fg",
              i === current && "border-accent/40 bg-accent/10 text-fg",
              !s.done && i !== current && "border-line text-subtle",
            )}
          >
            {s.done ? (
              <Check className="size-3.5 text-success" strokeWidth={2.5} />
            ) : (
              <span className="text-[11px] tabular-nums">{i + 1}</span>
            )}
            {s.label}
          </span>
        );
        return (
          <li key={s.label} className="flex items-center gap-1.5" aria-current={i === current ? "step" : undefined}>
            {s.href ? <Link href={s.href}>{body}</Link> : body}
            {i < steps.length - 1 && <ChevronRight className="size-3.5 text-subtle/60" aria-hidden />}
          </li>
        );
      })}
    </ol>
  );
}

export type StudioLink = { source: string | null; run: string | null; idea: string | null };

export function Studio({ initial }: { initial: StudioLink }) {
  const [query, setQuery] = useState(initial.idea ?? "");
  const [k, setK] = useState(5);
  const [data, setData] = useState<RetrieveResponse | null>(null);
  const [dataSource, setDataSource] = useState<Source>("researchers");
  /** The source of the search in flight, so only that button shows a spinner. */
  const [searchSource, setSearchSource] = useState<Source | null>(null);
  const [drafts, setDrafts] = useState<Drafts | null>(null);
  const [materials, setMaterials] = useState<Material[] | null>(null);
  const [sources, setSources] = useState<string[]>(initial.source ? [initial.source] : []);
  const [history, setHistory] = useState<DraftRunSummary[] | null>(null);
  /** Posts the user has published to Bluesky from this workspace (drives the Publish step). */
  const [published, setPublished] = useState(0);
  /** Bumped when saved drafts or published posts change, so the history card reloads. */
  const [historyVersion, setHistoryVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<Busy>(initial.run ? "open" : null);
  const input = useRef<HTMLTextAreaElement>(null);
  const text = query.trim();

  const loadHistory = useCallback(() => {
    call<{ runs: DraftRunSummary[] }>("/api/drafts")
      .then((r) => setHistory(r.runs))
      .catch(() => setHistory([]));
  }, []);

  /** Reopen a stored draft run. State changes only in promise callbacks, so the mount effect may call it. */
  const restoreRun = useCallback((id: string) => {
    call<DraftRunDetail>(`/api/drafts/${id}`)
      // The similar posts are not stored with the run: fetch them again so format references resolve.
      .then(
        async (run) =>
          [
            run,
            await call<RetrieveResponse>("/api/retrieve", { query: run.idea, k: run.contextK }),
            // Titles of the sources the drafts cite; a source deleted since then simply shows no chip.
            await call<MaterialList>("/api/materials").catch(() => ({ read_only: false, materials: [] as Material[] })),
          ] as const,
      )
      .then(([run, similar, lib]) => {
        setQuery(run.idea);
        setK(run.contextK);
        setData(similar);
        setDataSource("researchers");
        setDrafts({
          idea: run.idea,
          savedAt: run.createdAt,
          res: {
            mode: run.mode === "demo" ? "demo" : "live",
            model: run.model,
            data_version: run.dataVersion ?? "unknown",
            drafts: run.items,
            evidence: {
              posts: [],
              sources: lib.materials.map((m) => ({ material_id: m.material_id, title: m.title, chars: m.chars })),
            },
            sources_cut: [],
          },
        });
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(null));
  }, []);

  function openRun(id: string) {
    setBusy("open");
    setError(null);
    restoreRun(id);
  }

  useEffect(() => {
    call<MaterialList>("/api/materials")
      .then((r) => setMaterials(r.materials))
      .catch(() => setMaterials([]));
    loadHistory();
    call<{ published: number }>("/api/bluesky")
      .then((r) => setPublished(r.published))
      .catch(() => setPublished(0));
    if (initial.run) restoreRun(initial.run);
  }, [loadHistory, restoreRun, initial.run]);

  /** Similar posts (and the resonance estimate) for the current text. Drafts for other text are cleared. */
  async function search(q: string = text, count: number = k, source: Source = "researchers") {
    setBusy("search");
    setSearchSource(source);
    setError(null);
    try {
      const route = source === "bluesky" ? "/api/search/live" : "/api/retrieve";
      const query = source === "bluesky" ? liveQuery(q) : q;
      setData(await call<RetrieveResponse>(route, { query, k: count }));
      setDataSource(source);
      if (drafts && drafts.idea !== q) setDrafts(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSearchSource(null);
      setBusy(null);
    }
  }

  /**
   * A trending name was clicked: start a post about it. The box gets a starter sentence (the user adds their own
   * angle; drafts still state only facts from the idea and the user's sources), and the 3 live Bluesky posts load.
   */
  function pickTrend(t: TrendSuggestion) {
    const starter = `Write a post about ${t.display}`;
    setQuery(starter);
    setK(3);
    input.current?.focus();
    void search(starter, 3, "bluesky");
  }

  /** A post went out: update the Publish step and the history card. */
  function publishedOne() {
    setPublished((n) => n + 1);
    setHistoryVersion((v) => v + 1);
  }

  /** New candidate posts for the current text, plus its similar posts if they are not on screen yet. */
  async function draft() {
    setBusy("draft");
    setError(null);
    try {
      // Drafts always use researcher posts as context, even when the live Bluesky results are on screen.
      const peersOnScreen = dataSource === "researchers" && data?.query === text && data.k === k;
      const [res, similar] = await Promise.all([
        call<DraftResponse>("/api/drafts", { idea: text, n: N_DRAFTS, context_k: k, material_ids: sources }),
        peersOnScreen ? Promise.resolve(data) : call<RetrieveResponse>("/api/retrieve", { query: text, k }),
      ]);
      setDrafts({ idea: text, res });
      if (dataSource === "researchers") setData(similar);
      loadHistory();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const posts = useMemo(() => {
    const m = new Map<string, RetrievedPost>();
    for (const p of [...(drafts?.res.evidence.posts ?? []), ...(data?.results ?? [])]) m.set(p.post_id, p);
    return m;
  }, [drafts, data]);

  const publishable = materials?.filter((m) => m.permission === "publishable").length ?? 0;
  const steps = [
    { label: publishable ? `Sources · ${publishable}` : "Add sources", done: publishable > 0, href: "/library" },
    { label: "Idea", done: text.length >= 10 },
    { label: "Similar posts", done: Boolean(data && (data.query === text || data.query === liveQuery(text))) },
    { label: "Drafts", done: Boolean(drafts && drafts.idea === text) },
    { label: published > 0 ? `Published · ${published}` : "Publish", done: published > 0 },
  ];

  return (
    <div className="space-y-6">
      <FlowStrip steps={steps} />
      <TrendingRow onPick={pickTrend} disabled={busy !== null} />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              search();
            }}
          >
            <div className="vx-composer rounded-[20px] border border-line bg-surface shadow-card transition-shadow">
              <label htmlFor="idea" className="sr-only">
                Your idea or draft
              </label>
              <Textarea
                id="idea"
                ref={input}
                rows={4}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && text.length >= 10 && busy === null) draft();
                }}
                placeholder="What do you want to post about? Describe an idea or paste a rough draft, e.g. We found LLM judges disagree with human raters on 3 of 8 tasks…"
                className="resize-none border-0 bg-transparent px-5 pb-3 pt-4 text-[15px] focus:border-0"
              />
              <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2.5">
                <SourcesPicker materials={materials} selected={sources} onChange={setSources} />
                <label htmlFor="k" className="sr-only">
                  Number of similar posts
                </label>
                <div>
                  <Select
                    id="k"
                    value={k}
                    onChange={(e) => setK(Number(e.target.value))}
                    className="h-9 border-transparent bg-transparent pr-8 text-[13px] text-muted hover:text-fg"
                  >
                    {[3, 5, 10].map((n) => (
                      <option key={n} value={n}>
                        Top {n} posts
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={busy !== null || text.length < 3}
                    onClick={() => void search(text, k, "researchers")}
                  >
                    {busy === "search" && searchSource === "researchers" ? <Spinner /> : <Search className="size-4" />}
                    Search among researchers
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={busy !== null || text.length < 3}
                    onClick={() => void search(text, k, "bluesky")}
                  >
                    {busy === "search" && searchSource === "bluesky" ? <Spinner /> : <Search className="size-4" />}
                    Search live on Bluesky
                  </Button>
                  <Button
                    type="button"
                    variant="ai"
                    disabled={busy !== null || text.length < 10}
                    title={text.length < 10 ? "Describe the idea in at least a sentence" : "⌘ + Enter"}
                    onClick={draft}
                  >
                    {busy === "draft" ? <Spinner /> : <Sparkles className="size-4 text-accent" />}
                    Draft {N_DRAFTS} posts
                  </Button>
                </div>
              </div>
            </div>
          </form>
          <dl className="-mt-2 grid gap-3 px-1 text-xs leading-relaxed text-subtle sm:grid-cols-2">
            <div>
              <dt className="font-medium text-muted">Search among researchers / Search live on Bluesky</dt>
              <dd>
                Researchers: the closest posts in your niche and how each did. Bluesky: recent posts on the topic, with
                no score. Nothing is written.
              </dd>
            </div>
            <div>
              <dt className="font-medium text-muted">Draft {N_DRAFTS} posts</dt>
              <dd>
                {N_DRAFTS} new candidates from your idea, citing your sources. It treats your text as the idea; it
                doesn&apos;t edit your draft in place. Similar posts guide the format only.
              </dd>
            </div>
          </dl>

          {error && (
            <Card role="alert" className="border-danger/40 p-4 text-sm text-danger">
              {error}
            </Card>
          )}
          {busy === "draft" && (
            <section className="space-y-3" aria-live="polite">
              <p className="flex items-center gap-2 text-sm text-muted">
                <Spinner /> Writing {N_DRAFTS} candidates from your idea{publishable ? " and sources" : ""}… up to a
                minute.
              </p>
              {Array.from({ length: N_DRAFTS }, (_, i) => (
                <Card key={i} className="space-y-2.5 p-5">
                  <Skeleton className="h-3.5 w-11/12" />
                  <Skeleton className="h-3.5 w-9/12" />
                  <Skeleton className="h-3 w-5/12" />
                </Card>
              ))}
            </section>
          )}
          {drafts && busy !== "draft" && (
            <div className={cx(busy !== null && "opacity-60")}>
              <DraftResults
                idea={drafts.idea}
                res={drafts.res}
                posts={posts}
                savedAt={drafts.savedAt}
                onPublished={publishedOne}
                onSaved={() => setHistoryVersion((v) => v + 1)}
              />
            </div>
          )}
          {!data && !drafts && !error && busy === null && (
            <Card className="p-5 text-sm text-muted">
              <p className="font-medium text-fg">How it works</p>
              <ol className="mt-2 space-y-1.5">
                <li>1. Add papers or notes to your Source library. Drafts may only state facts from them or your idea.</li>
                <li>2. Describe an idea. Similar posts show what resonated with researchers in your niche.</li>
                <li>3. Draft posts, compare the candidates, copy the one you like. Every run is kept in your history.</li>
              </ol>
            </Card>
          )}
          {data && (
            <section className={cx("space-y-3", busy !== null && "opacity-60")}>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <h2 className="text-[15px] font-medium">
                  {dataSource === "bluesky" ? "Live posts on Bluesky" : "Similar posts from your researchers"}
                </h2>
                <span className="min-w-0 truncate text-sm text-subtle">for {quote(data.query)}</span>
                <div className="ml-auto">
                  {dataSource === "bluesky" ? (
                    <Badge tone="success">Bluesky search</Badge>
                  ) : data.mode === "demo" ? (
                    <Badge>Demo data</Badge>
                  ) : (
                    <Badge tone="success">Live index</Badge>
                  )}
                </div>
              </div>
              {data.results.length === 0 && (
                <p className="px-1 text-sm text-muted">
                  {dataSource === "bluesky" ? "No posts on Bluesky match this search." : "No similar posts found."}
                </p>
              )}
              {data.results.map((p, i) => (
                <PostCard key={p.post_id} post={p} rank={i + 1} variant={dataSource === "bluesky" ? "live" : "peer"} />
              ))}
            </section>
          )}
        </div>

        <aside className="space-y-4">
          <Card className="overflow-hidden p-5">
            <h2 className="text-sm font-medium">
              <Tooltip
                align="end"
                content="A weighted average of “× author's usual” over the most similar labeled posts from the last 30 days; closer matches count more. Above 1× means posts like your idea tend to beat their authors' usual. It is a baseline from peers, not a prediction for your account."
              >
                Resonance estimate
              </Tooltip>
            </h2>
            {data ? (
              <>
                <p className="mt-3 flex items-baseline gap-2">
                  <span className="text-4xl font-semibold tracking-tight tabular-nums">
                    {data.knn.value === null ? "—" : `${Math.exp(data.knn.value).toFixed(2)}×`}
                  </span>
                  {data.knn.value !== null && (
                    <Badge tone={data.knn.value > 0 ? "success" : "neutral"}>
                      {data.knn.value > 0 ? "above usual" : "below usual"}
                    </Badge>
                  )}
                </p>
                <p className="mt-2 text-sm text-muted">
                  {data.knn.value === null
                    ? "Not enough labeled similar posts yet."
                    : `How ${data.knn.n_used} similar recent posts did vs their authors' usual.`}
                </p>
                <p className="mt-2 truncate text-xs text-subtle">For {quote(data.query, 40)}</p>
              </>
            ) : (
              <p className="mt-2 text-sm text-muted">Search among researchers to see how posts like your idea performed.</p>
            )}
            <p className="mt-4 border-t border-line pt-3 text-xs text-subtle">
              Ranker scores per draft arrive in MS3.
            </p>
          </Card>

          <PublishHistory version={historyVersion} onPublished={publishedOne} />

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-medium">
                <History className="size-4 text-subtle" /> Recent drafts
              </h2>
              {history && history.length > 0 && <span className="text-xs text-subtle">{history.length}</span>}
            </div>
            {!history ? (
              <div className="mt-3 space-y-2">
                <Skeleton className="h-9" />
                <Skeleton className="h-9" />
              </div>
            ) : history.length === 0 ? (
              <p className="mt-2 text-sm text-muted">Draft runs you create are saved here.</p>
            ) : (
              <ul className="mt-2 -mx-2">
                {history.map((r) => (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => openRun(r.id)}
                      disabled={busy !== null}
                      className="w-full rounded-lg px-2 py-2 text-left hover:bg-surface-2 disabled:opacity-50"
                    >
                      <span className="line-clamp-1 text-sm">{r.idea}</span>
                      <span className="text-xs text-subtle">
                        {r.drafts} drafts · {ago(r.createdAt)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="space-y-2 p-5 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-muted">Peer index</span>
              {data ? data.mode === "demo" ? <Badge>Demo data</Badge> : <Badge tone="success">Live</Badge> : <Badge>—</Badge>}
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted">Data version</span>
              <span className="truncate font-mono text-xs">{data?.data_version ?? "—"}</span>
            </div>
            {data?.mode === "demo" && (
              <p className="pt-2 text-xs leading-relaxed text-subtle">
                Synthetic posts and keyword matching. The live index uses embeddings over the crawled peer posts.
              </p>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}
