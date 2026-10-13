"use client";

import { ExternalLink, FileText, PenLine, Search } from "lucide-react";
import { useState, useTransition } from "react";

import { Badge, Button, Card, Chip, Label, Select, Spinner, Textarea, cx } from "@/components/ui";
import type { DraftResponse } from "@/lib/drafts-contract";
import type { RetrieveResponse, RetrievedPost } from "@/lib/retrieval-contract";

const EXAMPLES = ["LLM-as-judge reliability", "retrieval-augmented generation evaluation", "reward hacking in RLHF"];

/** y is a log ratio vs the author's usual engagement; show it as a multiplier. */
export function formatRelative(y: number | null): string {
  if (y === null) return "Too new to label";
  const ratio = Math.exp(y);
  return `${ratio >= 10 ? ratio.toFixed(0) : ratio.toFixed(1)}× author's usual`;
}

function PostResult({ post, rank }: { post: RetrievedPost; rank: number }) {
  const above = post.y !== null && post.y > 0;
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="text-subtle tabular-nums">#{rank}</span>
        <span className="font-medium">@{post.author}</span>
        {post.author_followers !== null && (
          <span className="text-subtle">{post.author_followers.toLocaleString()} followers</span>
        )}
        <span className="text-subtle">· {post.created_at.slice(0, 10)}</span>
        <span className="ml-auto text-subtle tabular-nums">similarity {(post.similarity * 100).toFixed(0)}%</span>
      </div>
      <p className="mt-3 whitespace-pre-line text-[15px] leading-relaxed">{post.text}</p>
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-muted">
        <span className={cx("font-medium", post.y === null ? "text-subtle" : above ? "text-success" : "text-muted")}>
          {formatRelative(post.y)}
        </span>
        <span className="tabular-nums">{post.likes.toLocaleString()} likes</span>
        <span className="tabular-nums">{post.reposts.toLocaleString()} reposts</span>
        <span className="tabular-nums">{post.replies.toLocaleString()} replies</span>
        <span className="tabular-nums">{post.quotes.toLocaleString()} quotes</span>
        {post.url && (
          <a href={post.url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-1 hover:text-fg">
            View on X <ExternalLink className="size-3.5" />
          </a>
        )}
      </div>
    </Card>
  );
}

function DraftResults({ data }: { data: DraftResponse }) {
  const chunkById = new Map(data.evidence.chunks.map((c) => [c.chunk_id, c]));
  const postById = new Map(data.evidence.posts.map((p) => [p.post_id, p]));
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium">Draft candidates</h2>
        <Badge>{data.model ?? "Mock generator"}</Badge>
        <Badge>{data.mode === "live" ? "Live index" : "Demo data"}</Badge>
        <span className="text-xs text-subtle">
          grounded in {data.evidence.chunks.length} excerpt(s) from your material and {data.evidence.posts.length} peer post(s)
        </span>
      </div>
      {data.drafts.map((d) => (
        <Card key={d.id} className="p-5">
          <p className="whitespace-pre-line text-[15px] leading-relaxed">{d.text}</p>
          <p className="mt-3 text-sm text-muted">{d.rationale}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {d.evidence_chunk_ids.map((id) => {
              const c = chunkById.get(id);
              return c ? (
                <Chip key={id} icon={<FileText className="size-3.5" />}>
                  {c.title}, p. {c.page}
                </Chip>
              ) : null;
            })}
            {d.evidence_post_ids.map((id) => {
              const p = postById.get(id);
              return p ? <Chip key={id}>@{p.author}</Chip> : null;
            })}
          </div>
        </Card>
      ))}
    </section>
  );
}

export function RetrievalPanel() {
  const [query, setQuery] = useState("");
  const [k, setK] = useState(5);
  const [data, setData] = useState<RetrieveResponse | null>(null);
  const [drafts, setDrafts] = useState<DraftResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function runDrafts(idea: string) {
    setError(null);
    startTransition(async () => {
      const res = await fetch("/api/drafts", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ idea, n: 3, context_k: k }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setDrafts(null);
        setError(body.error ?? `Request failed (${res.status})`);
        return;
      }
      setDrafts(body as DraftResponse);
    });
  }

  function run(q: string) {
    setError(null);
    startTransition(async () => {
      const res = await fetch("/api/retrieve", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ query: q, k }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setData(null);
        setError(body.error ?? `Request failed (${res.status})`);
        return;
      }
      setData(body as RetrieveResponse);
    });
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="min-w-0 space-y-5">
        <Card className="p-5">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              run(query);
            }}
          >
            <Label htmlFor="idea">Your idea or draft</Label>
            <Textarea
              id="idea"
              rows={4}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. We found LLM judges disagree with humans on 3 of 8 tasks…"
            />
            <div className="flex flex-wrap items-center gap-2">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => {
                    setQuery(ex);
                    run(ex);
                  }}
                  className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:border-line-strong hover:text-fg"
                >
                  {ex}
                </button>
              ))}
              <div className="ml-auto flex items-center gap-2">
                <Label htmlFor="k" className="sr-only">
                  Results
                </Label>
                <Select id="k" value={k} onChange={(e) => setK(Number(e.target.value))} className="h-9 w-auto">
                  {[3, 5, 10].map((n) => (
                    <option key={n} value={n}>
                      Top {n}
                    </option>
                  ))}
                </Select>
                <Button type="submit" variant="secondary" disabled={pending || query.trim().length < 3}>
                  {pending ? <Spinner /> : <Search className="size-4" />}
                  Find similar posts
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  disabled={pending || query.trim().length < 10}
                  title={query.trim().length < 10 ? "Describe the idea in at least a sentence" : undefined}
                  onClick={() => runDrafts(query)}
                >
                  {pending ? <Spinner /> : <PenLine className="size-4" />}
                  Draft posts
                </Button>
              </div>
            </div>
          </form>
        </Card>

        {error && (
          <Card role="alert" className="border-danger/40 p-4 text-sm text-danger">
            {error}
          </Card>
        )}
        {drafts && <DraftResults data={drafts} />}
        {!data && !drafts && !error && !pending && (
          <p className="px-1 text-sm text-subtle">
            Results show posts from researchers in your niche that are closest to your idea, and how each performed
            relative to its author&apos;s usual engagement.
          </p>
        )}
        {data && data.results.length === 0 && <p className="px-1 text-sm text-muted">No similar posts found.</p>}
        {data && (
          <div className={cx("space-y-3", pending && "opacity-60")}>
            {data.results.map((post, i) => (
              <PostResult key={post.post_id} post={post} rank={i + 1} />
            ))}
          </div>
        )}
      </div>

      <aside className="space-y-4">
        <Card className="p-5">
          <h2 className="text-sm font-medium">Resonance estimate</h2>
          {data ? (
            <>
              <p className="mt-3 text-3xl font-semibold tabular-nums">
                {data.knn.value === null ? "—" : `${Math.exp(data.knn.value).toFixed(2)}×`}
              </p>
              <p className="mt-2 text-sm text-muted">
                {data.knn.value === null
                  ? "Not enough labeled similar posts yet."
                  : `Similar posts landed at this multiple of their authors' usual engagement (${data.knn.n_used} posts, weighted by similarity).`}
              </p>
            </>
          ) : (
            <p className="mt-2 text-sm text-muted">Run a search to see how similar posts performed.</p>
          )}
        </Card>
        <Card className="space-y-2 p-5 text-sm">
          <div className="flex items-center justify-between">
            <span className="text-muted">Source</span>
            <Badge>{data ? (data.mode === "demo" ? "Demo data" : "Live index") : "—"}</Badge>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-muted">Data version</span>
            <span className="font-mono text-xs">{data?.data_version ?? "—"}</span>
          </div>
          {data?.mode === "demo" && (
            <p className="pt-2 text-xs leading-relaxed text-subtle">
              Synthetic posts and keyword matching. The live index uses embeddings over the crawled peer posts.
            </p>
          )}
        </Card>
      </aside>
    </div>
  );
}
