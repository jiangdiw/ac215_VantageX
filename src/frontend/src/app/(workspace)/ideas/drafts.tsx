"use client";

import { Check, Copy, FileText, History } from "lucide-react";
import { useState } from "react";

import { Tooltip } from "@/components/tooltip";
import { Badge, Button, Card, Chip } from "@/components/ui";
import type { DraftResponse } from "@/lib/drafts-contract";
import type { RetrievedPost } from "@/lib/retrieval-contract";

import { formatRelative } from "./post-card";
import { PublishDialog } from "./publish-dialog";

export function quote(text: string, max = 60): string {
  const t = text.trim().replace(/\s+/g, " ");
  return `“${t.length > max ? `${t.slice(0, max - 1)}…` : t}”`;
}

function SaveButton({ text, idea, onSaved }: { text: string; idea: string; onSaved?: () => void }) {
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  async function save() {
    setState("saving");
    try {
      const res = await fetch("/api/saved-drafts", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ text, idea }),
      });
      if (!res.ok) throw new Error(`save failed ${res.status}`);
      setState("saved");
      onSaved?.();
    } catch {
      setState("error");
    }
  }
  return (
    <Button size="sm" variant="ghost" disabled={state === "saving" || state === "saved"} onClick={save}>
      {state === "saved" ? "Saved" : state === "error" ? "Try again" : "Save"}
    </Button>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      variant="ghost"
      aria-label="Copy draft"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          // Clipboard blocked (permissions or insecure context): the text stays selectable.
        }
      }}
    >
      {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      {copied ? "Copied" : "Copy"}
    </Button>
  );
}

export function DraftResults({
  idea,
  res,
  posts,
  savedAt,
  onPublished,
  onSaved,
}: {
  idea: string;
  res: DraftResponse;
  /** Peer posts the drafts may reference: the draft's evidence plus the similar posts on screen. */
  posts: Map<string, RetrievedPost>;
  /** Set when reopened from history. */
  savedAt?: string;
  /** Called after a draft is published to Bluesky. */
  onPublished?: () => void;
  /** Called after a draft is saved. */
  onSaved?: () => void;
}) {
  const [publishing, setPublishing] = useState<string | null>(null);
  const sourceById = new Map(res.evidence.sources.map((s) => [s.material_id, s]));
  const usedSources = res.evidence.sources.length;
  return (
    <section id="drafts" className="scroll-mt-6 space-y-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h2 className="text-[15px] font-medium">Draft candidates</h2>
        <span className="min-w-0 truncate text-sm text-subtle">for {quote(idea)}</span>
        <div className="ml-auto flex items-center gap-2">
          <Badge tone="accent">{res.model ?? "Mock generator"}</Badge>
          {res.mode === "demo" && <Badge>Demo data</Badge>}
        </div>
      </div>
      <p className="flex flex-wrap items-center gap-x-2 text-[13px] text-muted">
        {savedAt ? (
          <span className="inline-flex items-center gap-1.5">
            <History className="size-3.5" /> Reopened from your history ({new Date(savedAt).toLocaleString()}).
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-success">
            <Check className="size-3.5" /> Saved to your history.
          </span>
        )}
        <span>
          {res.drafts.length} new posts in different angles. Facts come only from your idea
          {usedSources > 0 && ` and ${usedSources} source${usedSources === 1 ? "" : "s"} you added`}; similar posts shaped
          the format, not the content. Nothing is posted until you press Publish.
        </span>
      </p>
      {res.sources_cut.length > 0 && (
        <p className="text-[13px] text-warning">
          Too much source text for one request, so {res.sources_cut.map((t) => quote(t, 40)).join(", ")}{" "}
          {res.sources_cut.length === 1 ? "was" : "were"} shortened. Pick fewer sources to give each one whole.
        </p>
      )}
      {res.drafts.map((d, i) => (
        <Card key={d.id} className="vx-rise p-5" style={{ animationDelay: `${i * 60}ms` }}>
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full border border-accent/30 bg-accent/10 text-[11px] font-medium text-accent">
              {String.fromCharCode(65 + i)}
            </span>
            <p className="min-w-0 flex-1 whitespace-pre-line text-[15px] leading-relaxed">{d.text}</p>
            <div className="flex shrink-0 items-center gap-1">
              <CopyButton text={d.text} />
              <SaveButton text={d.text} idea={idea} onSaved={onSaved} />
              <Button size="sm" variant="secondary" onClick={() => setPublishing(d.text)}>
                Publish
              </Button>
            </div>
          </div>
          <div className="mt-3 space-y-2 pl-9 text-[13px]">
            <p className="text-muted">{d.rationale}</p>
            {d.evidence_source_ids.some((id) => sourceById.has(id)) && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-subtle">Facts from</span>
                {d.evidence_source_ids.map((id) => {
                  const s = sourceById.get(id);
                  return s ? (
                    <Chip key={id} icon={<FileText className="size-3.5" />}>
                      {s.title}
                    </Chip>
                  ) : null;
                })}
              </div>
            )}
            {d.evidence_post_ids.some((id) => posts.has(id)) && (
              <div className="flex flex-wrap items-center gap-2">
                <Tooltip
                  content="Similar posts from researchers in your niche that the model looked at for format and angle. Their wording and claims are not copied into the draft, and nobody is mentioned."
                  className="text-subtle"
                >
                  Format modeled on
                </Tooltip>
                {d.evidence_post_ids.map((id) => {
                  const p = posts.get(id);
                  return p ? (
                    <a key={id} href={`#post-${id}`} className="rounded-lg hover:opacity-80">
                      <Chip>
                        @{p.author} · {formatRelative(p.y)}
                      </Chip>
                    </a>
                  ) : null;
                })}
              </div>
            )}
          </div>
        </Card>
      ))}
      {publishing !== null && <PublishDialog text={publishing} onClose={() => setPublishing(null)} onPublished={onPublished} />}
    </section>
  );
}
