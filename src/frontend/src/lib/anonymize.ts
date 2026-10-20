/**
 * Peer posts are shown without identifying their authors: handles are masked, display names and
 * links to the original posts on X are dropped. Post text and media are shown as is.
 * Applied server-side, so the real handle never reaches the browser or the stored runs.
 */
import type { Draft, DraftResponse } from "./drafts-contract";
import type { QuotedPost, RetrieveResponse, RetrievedPost } from "./retrieval-contract";

/** Keep the first and last character, replace the rest with a fixed "***" so the length is not revealed. */
export function maskHandle(handle: string): string {
  const h = handle.replace(/^@/, "");
  if (h.length <= 2) return `${h.charAt(0)}*`;
  return `${h.charAt(0)}***${h.charAt(h.length - 1)}`;
}

function anonymizeQuoted(quoted: QuotedPost): QuotedPost {
  return { ...quoted, author: quoted.author && maskHandle(quoted.author), author_name: null, url: null };
}

export function anonymizePost(post: RetrievedPost): RetrievedPost {
  return {
    ...post,
    author: maskHandle(post.author),
    url: null,
    quoted: post.quoted && anonymizeQuoted(post.quoted),
  };
}

export function anonymizeRetrieval(res: RetrieveResponse): RetrieveResponse {
  return { ...res, results: res.results.map(anonymizePost) };
}

const MENTION = /@([A-Za-z0-9_]+)/g;

/** Rationales only talk about peer posts, so every @mention in them is masked. */
export function maskMentions(text: string): string {
  return text.replace(MENTION, (_, h: string) => `@${maskHandle(h)}`);
}

/** Draft text may mention people the user chose to name; only the evidence authors are masked there. */
function maskHandles(text: string, handles: Set<string>): string {
  return text.replace(MENTION, (m, h: string) => (handles.has(h.toLowerCase()) ? `@${maskHandle(h)}` : m));
}

export function anonymizeDraft(draft: Draft, handles: Set<string> = new Set()): Draft {
  return { ...draft, text: maskHandles(draft.text, handles), rationale: maskMentions(draft.rationale) };
}

export function anonymizeDrafts(res: DraftResponse): DraftResponse {
  const handles = new Set(
    res.evidence.posts.flatMap((p) => [p.author, p.quoted?.author ?? ""]).filter(Boolean).map((h) => h.replace(/^@/, "").toLowerCase()),
  );
  return {
    ...res,
    drafts: res.drafts.map((d) => anonymizeDraft(d, handles)),
    evidence: { ...res.evidence, posts: res.evidence.posts.map(anonymizePost) },
  };
}
