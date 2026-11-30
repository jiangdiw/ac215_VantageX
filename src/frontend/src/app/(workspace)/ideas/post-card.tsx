"use client";

import { ExternalLink, Play, Quote } from "lucide-react";

import { Tooltip } from "@/components/tooltip";
import { Card, cx } from "@/components/ui";
import type { PostMedia, QuotedPost, RetrievedPost } from "@/lib/retrieval-contract";

function ratio(y: number): string {
  const r = Math.exp(y);
  return r >= 10 ? r.toFixed(0) : r.toFixed(1);
}

/** y is a log ratio vs the author's usual engagement; show it as a multiplier. */
export function formatRelative(y: number | null): string {
  return y === null ? "No baseline yet" : `${ratio(y)}× author's usual`;
}

function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

function duration(ms: number): string {
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function RelativeEngagement({ post }: { post: RetrievedPost }) {
  const tip =
    post.y === null ? (
      <>
        @{post.author} posted fewer than 3 times in the 30 days before this post, so there is no usual level to compare
        it with.
      </>
    ) : (
      <>
        This post got <strong>{ratio(post.y)}×</strong> the engagement of a typical @{post.author} post. Engagement =
        likes + reposts + replies + quotes; typical = the median of their posts in the 30 days before this one. 1× is
        an ordinary post for them, so big accounts don&apos;t score higher just for having more followers.
      </>
    );
  return (
    <Tooltip content={tip}>
      <span className={cx("font-medium", post.y === null ? "text-subtle" : post.y > 0 ? "text-success" : "text-muted")}>
        {formatRelative(post.y)}
      </span>
    </Tooltip>
  );
}

/** Photos and video / GIF previews, hotlinked from X. Videos play on X. */
function MediaGrid({ media, href, compact = false }: { media: PostMedia[]; href: string | null; compact?: boolean }) {
  if (!media.length) return null;
  const shown = media.slice(0, 4);
  const single = shown.length === 1;
  return (
    <div className={cx("grid gap-1.5", !single && "grid-cols-2", compact ? "mt-2.5 max-w-sm" : "mt-3 max-w-xl")}>
      {shown.map((m) => {
        // A 2x2 grid of 16:9 tiles takes about the height of one 16:9 image, as on X.
        const aspect = single && m.width && m.height ? `${m.width} / ${m.height}` : "16 / 9";
        const tile = (
          <span className="relative block overflow-hidden rounded-xl border border-line bg-surface-2">
            {/* eslint-disable-next-line @next/next/no-img-element -- hotlinked X media, shown as-is */}
            <img
              src={m.url}
              alt={m.type === "photo" ? "Photo attached to the post" : "Video preview"}
              loading="lazy"
              referrerPolicy="no-referrer"
              className={cx("w-full object-cover", single && (compact ? "max-h-48" : "max-h-96"))}
              style={{ aspectRatio: aspect }}
            />
            {m.type !== "photo" && (
              <span className="absolute inset-0 flex items-center justify-center bg-black/25">
                <span className="flex size-11 items-center justify-center rounded-full bg-black/70 text-white backdrop-blur">
                  <Play className="size-5 translate-x-px fill-current" />
                </span>
              </span>
            )}
            {m.type !== "photo" && (
              <span className="absolute bottom-2 left-2 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white tabular-nums">
                {m.type === "gif" ? "GIF" : m.duration_ms ? duration(m.duration_ms) : "Video"}
              </span>
            )}
          </span>
        );
        return href ? (
          <a
            key={m.url}
            href={href}
            target="_blank"
            rel="noreferrer"
            aria-label={m.type === "photo" ? "Open the post on X" : "Play on X"}
          >
            {tile}
          </a>
        ) : (
          <span key={m.url}>{tile}</span>
        );
      })}
    </div>
  );
}

function QuotedCard({ quoted }: { quoted: QuotedPost }) {
  return (
    <div className="mt-3 rounded-xl border border-line bg-bg/40 p-3.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px]">
        <Quote className="size-3.5 text-subtle" aria-hidden />
        <span className="text-subtle">Quoting</span>
        {quoted.author_name && <span className="font-medium">{quoted.author_name}</span>}
        {quoted.author && <span className="text-subtle">@{quoted.author}</span>}
        {quoted.created_at && <span className="text-subtle">· {quoted.created_at.slice(0, 10)}</span>}
        {quoted.url && (
          <a
            href={quoted.url}
            target="_blank"
            rel="noreferrer"
            className="ml-auto inline-flex items-center gap-1 text-muted hover:text-fg"
          >
            View on Bluesky <ExternalLink className="size-3.5" />
          </a>
        )}
      </div>
      <p className="mt-2 line-clamp-6 whitespace-pre-line text-sm leading-relaxed text-muted">{quoted.text}</p>
      <MediaGrid media={quoted.media} href={quoted.url} compact />
    </div>
  );
}

/** "peer": a researcher post with a similarity score and an engagement baseline. "live": a Bluesky search hit, shown as the post itself. */
export type PostVariant = "peer" | "live";

export function PostCard({ post, rank, variant = "peer" }: { post: RetrievedPost; rank: number; variant?: PostVariant }) {
  return (
    <Card id={`post-${post.post_id}`} className="vx-rise scroll-mt-6 p-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="flex size-6 items-center justify-center rounded-full bg-surface-3 text-[11px] text-muted tabular-nums">
          {rank}
        </span>
        <span className="font-medium">@{post.author}</span>
        {post.author_followers !== null && (
          <span className="text-subtle">{post.author_followers.toLocaleString()} followers</span>
        )}
        <span className="text-subtle">· {post.created_at.slice(0, 10)}</span>
        {variant === "peer" && (
          <span className="ml-auto text-xs text-subtle tabular-nums">{(post.similarity * 100).toFixed(0)}% match</span>
        )}
      </div>
      <p className="mt-3 whitespace-pre-line text-[15px] leading-relaxed">{post.text}</p>
      <MediaGrid media={post.media} href={post.url} />
      {post.quoted && <QuotedCard quoted={post.quoted} />}
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3 text-[13px] text-muted">
        {variant === "peer" && <RelativeEngagement post={post} />}
        <span className="tabular-nums">{count(post.likes, "like")}</span>
        <span className="tabular-nums">{count(post.reposts, "repost")}</span>
        <span className="tabular-nums">{count(post.replies, "reply", "replies")}</span>
        <span className="tabular-nums">{count(post.quotes, "quote")}</span>
        {post.url && (
          <a href={post.url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-1 hover:text-fg">
            View on Bluesky <ExternalLink className="size-3.5" />
          </a>
        )}
      </div>
    </Card>
  );
}
