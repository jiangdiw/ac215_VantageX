// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftResponse } from "@/lib/drafts-contract";
import type { Material } from "@/lib/materials-contract";
import type { RetrieveResponse, RetrievedPost } from "@/lib/retrieval-contract";

import { Studio, type StudioLink } from "./studio";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

/** What a faked route answers: a status, a JSON body, or a body that is not JSON. */
type Reply = { status?: number; body?: unknown; notJson?: boolean };
/** A faked route: a fixed reply or a function of the parsed request body. */
type Route = Reply | ((body: Record<string, unknown>) => Reply | Promise<Reply>);

let routes: Record<string, Route> = {};
let calls: Array<{ key: string; body: Record<string, unknown> }> = [];

/** Install a fake global fetch that answers "METHOD /path" keys from `routes` and records every request. */
function fakeApi(over: Record<string, Route> = {}) {
  routes = { ...DEFAULT_ROUTES, ...over };
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${url}`;
      const body = init?.body ? (JSON.parse(init.body as string) as Record<string, unknown>) : {};
      calls.push({ key, body });
      const route = routes[key] ?? { status: 404, body: { error: `not faked: ${key}` } };
      const reply = typeof route === "function" ? await route(body) : route;
      const status = reply.status ?? 200;
      return {
        ok: status < 400,
        status,
        json: async () => {
          if (reply.notJson) throw new SyntaxError("not json");
          return reply.body;
        },
      };
    }),
  );
}

/** Request bodies sent to one "METHOD /path" key, in order. */
function bodies(key: string) {
  return calls.filter((c) => c.key === key).map((c) => c.body);
}

/** A promise with its resolve function exposed, to hold a request open while the loading state is checked. */
function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((r) => (resolve = r));
  return { promise, resolve };
}

/** A library entry with the given id, title and permission. */
function material(id: string, title: string, permission: Material["permission"] = "publishable"): Material {
  return { material_id: id, title, permission, source: "x.pdf", chars: 500, kind: "pdf", pages: 2, url: null, truncated: false, added_at: null };
}

const MATERIALS = [material("m1", "Judges paper"), material("m2", "Eval notes"), material("m3", "Lab secrets", "internal")];

const PEER: RetrievedPost = {
  post_id: "p1",
  author: "alice",
  author_followers: 100,
  created_at: "2026-11-20T00:00:00Z",
  text: "Synthetic peer post about evaluation.",
  similarity: 0.8,
  y: Math.log(2),
  likes: 3,
  reposts: 1,
  replies: 0,
  quotes: 0,
  url: null,
  media: [],
  quoted: null,
};

/** A /api/retrieve (or /api/search/live) reply echoing the query, with one peer post and a resonance of 1.5×. */
function retrieved(body: Record<string, unknown>, over: Partial<RetrieveResponse> = {}): Reply {
  return {
    body: {
      mode: "live",
      query: body.query as string,
      k: body.k as number,
      data_version: "v7",
      results: [PEER],
      knn: { value: Math.log(1.5), n_used: 4 },
      ...over,
    } satisfies Partial<RetrieveResponse>,
  };
}

/** A /api/drafts POST reply with one draft citing source m2 and peer post p1. */
function drafted(): DraftResponse {
  return {
    mode: "live",
    model: "claude-test",
    data_version: "v7",
    drafts: [
      {
        id: "d1",
        text: "Candidate post about judges.",
        rationale: "Leads with the number.",
        evidence_post_ids: ["p1"],
        evidence_source_ids: ["m2"],
        score: null,
      },
    ],
    evidence: { posts: [PEER], sources: [{ material_id: "m2", title: "Eval notes", chars: 500 }] },
    sources_cut: [],
  };
}

/** A stored draft run as GET /api/drafts/<id> returns it. */
const RUN = {
  id: "r1",
  idea: "Stored idea about benchmark leakage",
  createdAt: "2026-11-30T09:00:00Z",
  model: null,
  mode: "demo",
  drafts: 1,
  dataVersion: null,
  contextK: 3,
  items: [{ id: "x1", text: "Reopened candidate.", rationale: "From history.", evidence_post_ids: [], evidence_source_ids: ["m1"], score: null }],
};

const DEFAULT_ROUTES: Record<string, Route> = {
  "GET /api/materials": { body: { read_only: false, materials: MATERIALS } },
  "GET /api/drafts": { body: { runs: [] } },
  "GET /api/trends": { status: 503, body: { error: "down" } },
  "POST /api/retrieve": (b) => retrieved(b),
  "POST /api/search/live": (b) => retrieved(b),
  "POST /api/drafts": { body: drafted() },
  "GET /api/drafts/r1": { body: RUN },
};

const NO_LINK: StudioLink = { source: null, run: null, idea: null };
const IDEA = "LLM judges disagree with human raters on 3 of 8 tasks";

/** The idea textarea. */
const box = () => screen.getByLabelText("Your idea or draft") as HTMLTextAreaElement;

/** Render the studio and wait until the sources picker has its materials. */
async function renderStudio(initial: StudioLink = NO_LINK) {
  render(<Studio initial={initial} />);
  await screen.findByRole("button", { name: /All sources|of 2 sources/ });
}

beforeEach(() => fakeApi());

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Isolation tests of the Ideas studio driven through its UI, with every /api route faked through global fetch.
describe("Studio", () => {
  // Isolation test: on first load the studio shows the how-it-works card, the source count, empty history and disabled actions.
  // Why: the empty state tells a new user what to do first and must not allow drafting from an empty idea.
  it("shows the empty state", async () => {
    await renderStudio();
    expect(screen.getByText("How it works")).toBeTruthy();
    expect(screen.getByRole("button", { name: /All sources · 2/ })).toBeTruthy();
    expect(screen.getAllByText(/Sources · 2$/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Draft runs you create are saved here.")).toBeTruthy();
    expect(screen.getByText(/Search among researchers to see how posts/)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Draft 3 posts/ }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: /Search among researchers/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("region", { name: "Trending in AI" })).toBeNull();
    fireEvent.change(box(), { target: { value: "short" } });
    expect((screen.getByRole("button", { name: /Search among researchers/ }) as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByRole("button", { name: /Draft 3 posts/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  // Isolation test: drafting sends the idea with the selected material_ids, shows a loading state, then the drafts with "Facts from <source>", the similar posts and the resonance estimate.
  // Why: this is the page's main flow; the request must cite only the sources the user picked.
  it("drafts with the selected sources", async () => {
    const gate = deferred();
    routes["POST /api/drafts"] = async () => {
      await gate.promise;
      return { body: drafted() };
    };
    await renderStudio();
    fireEvent.change(box(), { target: { value: IDEA } });
    fireEvent.click(screen.getByRole("button", { name: /All sources/ }));
    fireEvent.click(screen.getByRole("button", { name: /Eval notes/ }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("button", { name: /1 of 2 sources/ })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Draft 3 posts/ }));
    expect(await screen.findByText(/Writing 3 candidates from your idea and sources/)).toBeTruthy();
    gate.resolve();

    expect(await screen.findByText("Facts from")).toBeTruthy();
    expect(bodies("POST /api/drafts")).toEqual([{ idea: IDEA, n: 3, context_k: 5, material_ids: ["m2"] }]);
    expect(bodies("POST /api/retrieve")).toEqual([{ query: IDEA, k: 5 }]);
    expect(screen.getByText("Candidate post about judges.")).toBeTruthy();
    expect(screen.getByText("Eval notes")).toBeTruthy();
    expect(screen.getByText("Saved to your history.")).toBeTruthy();
    expect(screen.getByText("Similar posts from your researchers")).toBeTruthy();
    expect(screen.getByText("Synthetic peer post about evaluation.")).toBeTruthy();
    expect(screen.getByText("1.50×")).toBeTruthy();
    expect(screen.getByText("above usual")).toBeTruthy();
    expect(screen.getByText("How 4 similar recent posts did vs their authors' usual.")).toBeTruthy();
    expect(screen.getByText("v7")).toBeTruthy();
    expect(screen.getAllByText("Live index").length).toBeGreaterThan(0);
    await waitFor(() => expect(bodies("GET /api/drafts")).toHaveLength(2));
  });

  // Isolation test: an API error message from /api/drafts is shown in an alert and no drafts appear.
  // Why: users must see why drafting failed instead of an endless spinner or a silent empty page.
  it("shows the error from a failed draft", async () => {
    routes["POST /api/drafts"] = { status: 502, body: { error: "Drafting service unavailable" } };
    await renderStudio();
    fireEvent.change(box(), { target: { value: IDEA } });
    fireEvent.click(screen.getByRole("button", { name: /Draft 3 posts/ }));
    expect((await screen.findByRole("alert")).textContent).toBe("Drafting service unavailable");
    expect(screen.queryByText("Draft candidates")).toBeNull();
    expect(screen.queryByText("How it works")).toBeNull();
  });

  // Isolation test: a researcher search shows demo posts with no resonance value, drafting then reuses the posts on screen, and a new search for other text clears the drafts.
  // Why: re-fetching peers already shown wastes a backend call, and drafts for an old idea must not sit under a new search.
  it("searches researchers and reuses the posts on screen", async () => {
    routes["POST /api/retrieve"] = (b) => retrieved(b, { mode: "demo", knn: { value: null, n_used: 0 } });
    await renderStudio();
    fireEvent.change(box(), { target: { value: IDEA } });
    fireEvent.change(screen.getByLabelText("Number of similar posts"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /Search among researchers/ }));
    expect(await screen.findByText("Similar posts from your researchers")).toBeTruthy();
    expect(bodies("POST /api/retrieve")).toEqual([{ query: IDEA, k: 10 }]);
    expect(screen.getByText("—", { selector: "span.text-4xl" })).toBeTruthy();
    expect(screen.getByText("Not enough labeled similar posts yet.")).toBeTruthy();
    expect(screen.getAllByText("Demo data").length).toBeGreaterThan(0);
    expect(screen.getByText(/Synthetic posts and keyword matching/)).toBeTruthy();
    expect(screen.getByText("80% match")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Draft 3 posts/ }));
    expect(await screen.findByText("Draft candidates")).toBeTruthy();
    expect(bodies("POST /api/retrieve")).toHaveLength(1);
    expect(bodies("POST /api/drafts")[0]).toMatchObject({ context_k: 10, material_ids: [] });

    fireEvent.change(box(), { target: { value: "A different idea entirely" } });
    fireEvent.click(screen.getByRole("button", { name: /Search among researchers/ }));
    await waitFor(() => expect(bodies("POST /api/retrieve")).toHaveLength(2));
    await waitFor(() => expect(screen.queryByText("Draft candidates")).toBeNull());
  });

  // Isolation test: a Bluesky search sends only the topic, shows "Live posts on Bluesky" without scores, and drafting afterwards keeps those posts on screen.
  // Why: Bluesky search takes keywords, not instructions, and drafts always use researcher posts as context behind the scenes.
  it("searches live on Bluesky", async () => {
    routes["POST /api/search/live"] = (b) => retrieved(b, { results: [] });
    await renderStudio();
    fireEvent.change(box(), { target: { value: "Write a post about Qwen3.8 reasoning." } });
    fireEvent.click(screen.getByRole("button", { name: /Search live on Bluesky/ }));
    expect(await screen.findByText("Live posts on Bluesky")).toBeTruthy();
    expect(bodies("POST /api/search/live")).toEqual([{ query: "Qwen3.8 reasoning", k: 5 }]);
    expect(screen.getByText("Bluesky search")).toBeTruthy();
    expect(screen.getByText("No posts on Bluesky match this search.")).toBeTruthy();
    expect(screen.getByRole("listitem", { current: "step" }).textContent).toContain("Drafts");

    fireEvent.click(screen.getByRole("button", { name: /Draft 3 posts/ }));
    expect(await screen.findByText("Draft candidates")).toBeTruthy();
    expect(bodies("POST /api/retrieve")).toHaveLength(1);
    expect(screen.getByText("Live posts on Bluesky")).toBeTruthy();
  });

  // Isolation test: submitting the form searches researchers, a non-JSON error shows "Request failed (500)", and an empty result says no similar posts.
  // Why: Enter-to-search must work, and a backend crash without a JSON body still needs a readable message.
  it("handles form submit, empty results and non-JSON errors", async () => {
    routes["POST /api/retrieve"] = { status: 500, notJson: true };
    await renderStudio();
    fireEvent.change(box(), { target: { value: IDEA } });
    fireEvent.submit(box().closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toBe("Request failed (500)");

    routes["POST /api/retrieve"] = (b) => retrieved(b, { results: [] });
    fireEvent.submit(box().closest("form")!);
    expect(await screen.findByText("No similar posts found.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  // Isolation test: clicking a trending name fills the idea box with a starter sentence and loads 3 live Bluesky posts on the topic.
  // Why: the trending row is a one-click start, so it must set the idea, the post count and the search together.
  it("starts a post from a trending name", async () => {
    routes["GET /api/trends"] = {
      body: {
        mode: "live",
        as_of_week: "2026-11-23",
        items: [
          { name: "qwen3.8", display: "Qwen3.8", score: 2, sources: [], reason: null },
          { name: "dspy", display: "DSPy", score: 1, sources: [], reason: null },
          { name: "mamba", display: "Mamba", score: 0.5, sources: [], reason: null },
        ],
      },
    };
    await renderStudio();
    const row = await screen.findByRole("region", { name: "Trending in AI" });
    expect(within(row).getAllByRole("button")).toHaveLength(3);
    fireEvent.click(within(row).getByRole("button", { name: "DSPy" }));
    expect(box().value).toBe("Write a post about DSPy");
    expect((screen.getByLabelText("Number of similar posts") as HTMLSelectElement).value).toBe("3");
    expect(await screen.findByText("Live posts on Bluesky")).toBeTruthy();
    expect(bodies("POST /api/search/live")).toEqual([{ query: "DSPy", k: 3 }]);
  });

  // Isolation test: the history lists runs with relative times, and opening one restores its idea, drafts and similar posts.
  // Why: every run is kept so users can come back to it; reopening must show the same drafts with their sources.
  it("lists and reopens past runs", async () => {
    const now = Date.now();
    const iso = (minsAgo: number) => new Date(now - minsAgo * 60000).toISOString();
    routes["GET /api/drafts"] = {
      body: {
        runs: [
          { id: "r1", idea: "Stored idea about benchmark leakage", createdAt: iso(0), model: null, mode: "demo", drafts: 1 },
          { id: "r2", idea: "Half an hour ago", createdAt: iso(30), model: null, mode: "live", drafts: 3 },
          { id: "r3", idea: "Earlier today", createdAt: iso(180), model: null, mode: "live", drafts: 3 },
          { id: "r4", idea: "Last week", createdAt: iso(60 * 24 * 3), model: null, mode: "live", drafts: 2 },
        ],
      },
    };
    await renderStudio();
    expect(await screen.findByText("1 drafts · just now")).toBeTruthy();
    expect(screen.getByText("3 drafts · 30m ago")).toBeTruthy();
    expect(screen.getByText("3 drafts · 3h ago")).toBeTruthy();
    expect(screen.getByText(/^2 drafts · [A-Z][a-z]{2} \d{1,2}$/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Stored idea about benchmark leakage/ }));
    expect(await screen.findByText("Reopened candidate.")).toBeTruthy();
    expect(box().value).toBe("Stored idea about benchmark leakage");
    expect(screen.getByText(/Reopened from your history/)).toBeTruthy();
    expect(screen.getByText("Mock generator")).toBeTruthy();
    expect(screen.getByText("Judges paper")).toBeTruthy();
    expect(bodies("POST /api/retrieve")).toEqual([{ query: RUN.idea, k: 3 }]);
    expect(screen.getByText("Similar posts from your researchers")).toBeTruthy();
  });

  // Isolation test: a deep link with ?source and ?run preselects the source and reopens the run; Ctrl+Enter then drafts again.
  // Why: the library and history link here, and the keyboard shortcut is advertised on the draft button.
  it("follows deep links and drafts on Ctrl+Enter", async () => {
    await renderStudio({ source: "m1", run: "r1", idea: null });
    expect(screen.getByRole("button", { name: /1 of 2 sources/ })).toBeTruthy();
    expect(await screen.findByText("Reopened candidate.")).toBeTruthy();
    fireEvent.keyDown(box(), { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("Candidate post about judges.")).toBeTruthy();
    expect(bodies("POST /api/drafts")).toEqual([{ idea: RUN.idea, n: 3, context_k: 3, material_ids: ["m1"] }]);
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(bodies("POST /api/drafts")).toHaveLength(1);
  });

  // Isolation test: a deep link to a missing run shows the API's error, and the ?idea link fills the box.
  // Why: a stale history link must explain itself instead of leaving the page stuck in its loading state.
  it("shows an error for a missing run", async () => {
    routes["GET /api/drafts/gone"] = { status: 404, body: { error: "Run not found" } };
    await renderStudio({ source: null, run: "gone", idea: "Prefilled idea" });
    expect((await screen.findByRole("alert")).textContent).toBe("Run not found");
    expect(box().value).toBe("Prefilled idea");
    expect((screen.getByRole("button", { name: /Search among researchers/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  // Isolation test: when materials and history fail to load, the picker becomes "Add sources to cite", history is empty, and a reopened run shows no source chips.
  // Why: the library and history are secondary; their outage must leave drafting usable.
  it("degrades when materials and history fail", async () => {
    routes["GET /api/materials"] = { status: 500, body: { error: "db down" } };
    routes["GET /api/drafts"] = { status: 500, body: { error: "db down" } };
    render(<Studio initial={{ source: null, run: "r1", idea: null }} />);
    expect(await screen.findByRole("link", { name: /Add sources to cite/ })).toBeTruthy();
    expect(screen.getAllByText(/^\d?Add sources$/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Draft runs you create are saved here.")).toBeTruthy();
    expect(await screen.findByText("Reopened candidate.")).toBeTruthy();
    expect(screen.queryByText("Facts from")).toBeNull();
  });
});
