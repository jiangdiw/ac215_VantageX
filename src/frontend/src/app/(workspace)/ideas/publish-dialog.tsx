"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { Button, Spinner, Textarea } from "@/components/ui";
import { graphemeCount, MEDIA_ACCEPT, MAX_IMAGES, POST_MAX_GRAPHEMES, postProblem } from "@/lib/bluesky-rules";

type Status = { connected: boolean; handle: string | null };

/**
 * Preview and confirm before a draft goes to the user's Bluesky account. The text box is the preview and can be
 * edited; publishing is a second, explicit click (the server also requires confirm=yes). Attached media is sent
 * with the request and is not stored by us.
 */
export function PublishDialog({ text, onClose, onPublished }: { text: string; onClose: () => void; onPublished?: () => void }) {
  const [body, setBody] = useState(text);
  const [files, setFiles] = useState<File[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [posted, setPosted] = useState<{ url: string; handle: string } | null>(null);
  const titleId = useId();
  const bodyId = useId();
  const fileId = useId();
  const first = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/bluesky")
      .then((r) => r.json())
      .then((s: Status) => active && setStatus(s))
      .catch(() => active && setStatus({ connected: false, handle: null }));
    first.current?.focus();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !pending) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, pending]);

  const problem = postProblem(body, files);
  const length = graphemeCount(body);
  const over = length > POST_MAX_GRAPHEMES;
  const canPublish = !pending && status?.connected === true && problem === null;

  async function publish() {
    setPending(true);
    setError(null);
    const form = new FormData();
    form.set("text", body.trim());
    form.set("confirm", "yes");
    for (const file of files) form.append("media", file);
    try {
      const res = await fetch("/api/bluesky/publish", { method: "POST", body: form });
      const json = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(json.error ?? "Could not publish. Please try again.");
      setPosted({ url: json.url, handle: json.handle });
      onPublished?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setPending(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !pending) onClose();
      }}
    >
      <div role="dialog" aria-modal="true" aria-labelledby={titleId} className="w-full max-w-lg space-y-5 rounded-2xl border border-line bg-surface p-6 shadow-card">
        {posted ? (
          <div className="space-y-4">
            <h2 id={titleId} className="text-lg font-semibold">Posted to Bluesky</h2>
            <p className="text-sm text-muted">It is live on @{posted.handle}.</p>
            <div className="flex flex-wrap justify-end gap-2">
              <a href={posted.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center rounded-control px-3 py-2 text-sm underline">
                View post
              </a>
              <Button type="button" variant="primary" onClick={onClose}>
                Done
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div className="space-y-1">
              <h2 id={titleId} className="text-lg font-semibold">Publish to Bluesky</h2>
              <p className="text-sm text-muted">
                {status === null
                  ? "Checking your Bluesky connection…"
                  : status.connected
                    ? `This goes out publicly from @${status.handle}.`
                    : "Connect your Bluesky account before publishing."}
              </p>
            </div>

            {status?.connected === false && (
              <p className="text-sm">
                <Link href="/account" className="underline">
                  Connect Bluesky on the Account page
                </Link>{" "}
                with an app password.
              </p>
            )}

            <div className="space-y-1.5">
              <label htmlFor={bodyId} className="text-sm font-medium">
                Post text
              </label>
              <Textarea
                id={bodyId}
                ref={first}
                rows={6}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                disabled={pending}
                aria-describedby={`${bodyId}-count`}
              />
              <p id={`${bodyId}-count`} className={over ? "text-xs text-danger" : "text-xs text-subtle"}>
                {length} / {POST_MAX_GRAPHEMES} characters
              </p>
            </div>

            <div className="space-y-2">
              <label htmlFor={fileId} className="text-sm font-medium">
                Attach media (optional)
              </label>
              <input
                id={fileId}
                type="file"
                multiple
                accept={MEDIA_ACCEPT}
                disabled={pending}
                onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
                className="block w-full text-sm text-muted file:mr-3 file:rounded-control file:border file:border-line file:bg-surface-2 file:px-3 file:py-1.5 file:text-fg"
              />
              <p className="text-xs text-subtle">
                Up to {MAX_IMAGES} images (1 MB each), or one MP4 video (30 MB). Images and video cannot be mixed. Text
                only is fine too.
              </p>
              {files.length > 0 && (
                <ul className="space-y-1 text-sm">
                  {files.map((f, i) => (
                    <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-3">
                      <span className="truncate">{f.name}</span>
                      <button
                        type="button"
                        className="text-xs text-subtle underline"
                        aria-label={`Remove ${f.name}`}
                        disabled={pending}
                        onClick={() => setFiles((list) => list.filter((_, j) => j !== i))}
                      >
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {problem && body.trim().length > 0 && <p className="text-sm text-warning">{problem}</p>}
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              <Button type="button" variant="secondary" onClick={onClose} disabled={pending}>
                Cancel
              </Button>
              <Button type="button" variant="primary" onClick={publish} disabled={!canPublish}>
                {pending && <Spinner />} Publish to Bluesky
              </Button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
