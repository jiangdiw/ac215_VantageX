"use client";

import { useEffect, useState } from "react";

import { Card, Skeleton } from "@/components/ui";
import type { SavedDraft } from "@/lib/saved-drafts-contract";

import { PublishDialog } from "./publish-dialog";

type Post = { id: string; text: string; url: string; createdAt: string };

/** Shown on the Ideas page: the drafts the user saved (publish or delete them) and the posts already published. */
export function PublishHistory({ version, onPublished }: { version: number; onPublished: () => void }) {
  const [drafts, setDrafts] = useState<SavedDraft[] | null>(null);
  const [posts, setPosts] = useState<Post[] | null>(null);
  const [publishing, setPublishing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/saved-drafts").then((r) => r.json()).catch(() => ({ drafts: [] })),
      fetch("/api/bluesky/posts").then((r) => r.json()).catch(() => ({ posts: [] })),
    ]).then(([d, p]) => {
      if (!active) return;
      setDrafts(d.drafts ?? []);
      setPosts(p.posts ?? []);
    });
    return () => {
      active = false;
    };
  }, [version]);

  async function remove(id: string) {
    setError(null);
    const res = await fetch(`/api/saved-drafts/${id}`, { method: "DELETE" });
    if (!res.ok) {
      setError("Could not delete that draft. Please try again.");
      return;
    }
    setDrafts((list) => list?.filter((d) => d.id !== id) ?? null);
  }

  return (
    <>
      <Card className="p-5">
        <h2 className="text-sm font-medium">Saved drafts</h2>
        {drafts === null ? (
          <Skeleton className="mt-3 h-9" />
        ) : drafts.length === 0 ? (
          <p className="mt-2 text-sm text-muted">Save a draft to keep it here and publish it later.</p>
        ) : (
          <ul className="-mx-2 mt-2 space-y-1">
            {drafts.slice(0, 5).map((d) => (
              <li key={d.id} className="rounded-lg px-2 py-2 hover:bg-surface-2">
                <p className="line-clamp-2 text-sm">{d.text}</p>
                <div className="mt-1 flex items-center gap-3 text-xs text-subtle">
                  <button type="button" className="underline" onClick={() => setPublishing(d.text)}>
                    Publish
                  </button>
                  <button type="button" className="underline" onClick={() => remove(d.id)}>
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {error && (
          <p role="alert" className="mt-2 text-xs text-danger">
            {error}
          </p>
        )}
      </Card>

      <Card className="p-5">
        <h2 className="text-sm font-medium">Published</h2>
        {posts === null ? (
          <Skeleton className="mt-3 h-9" />
        ) : posts.length === 0 ? (
          <p className="mt-2 text-sm text-muted">Posts you publish from here are listed here.</p>
        ) : (
          <ul className="-mx-2 mt-2 space-y-1">
            {posts.slice(0, 5).map((p) => (
              <li key={p.id} className="rounded-lg px-2 py-2 hover:bg-surface-2">
                <p className="line-clamp-2 text-sm">{p.text}</p>
                <div className="mt-1 flex items-center gap-3 text-xs text-subtle">
                  <span>{new Date(p.createdAt).toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span>
                  <a href={p.url} target="_blank" rel="noopener noreferrer" className="underline">
                    Open on Bluesky
                  </a>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {publishing !== null && (
        <PublishDialog
          text={publishing}
          onClose={() => setPublishing(null)}
          onPublished={onPublished}
        />
      )}
    </>
  );
}
