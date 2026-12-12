import { Card } from "@/components/ui";

export type PublishedPost = { id: string; text: string; url: string; createdAt: string };

/** Every post the user published from the workspace, in full, newest first. */
export function PublishedPosts({ posts }: { posts: PublishedPost[] }) {
  if (posts.length === 0) {
    return (
      <Card className="p-6 text-sm text-muted">
        Nothing published yet. Publish a draft from Ideas and drafts and it will appear here.
      </Card>
    );
  }
  return (
    <ul className="space-y-4">
      {posts.map((p) => (
        <li key={p.id}>
          <Card className="space-y-3 p-5">
            <p className="whitespace-pre-line text-[15px] leading-relaxed">{p.text}</p>
            <div className="flex flex-wrap items-center gap-3 text-xs text-subtle">
              <time dateTime={p.createdAt}>
                {new Date(p.createdAt).toLocaleString("en-US", {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                  hour: "numeric",
                  minute: "2-digit",
                })}
              </time>
              <a href={p.url} target="_blank" rel="noopener noreferrer" className="underline">
                Open on Bluesky
              </a>
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}
