// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Material, MaterialList } from "@/lib/materials-contract";

import { LibraryPanel } from "./library-panel";
import LibraryPage from "./page";

vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

const PAPER: Material = {
  material_id: "m1",
  title: "Judge agreement paper",
  permission: "publishable",
  source: "judge.pdf",
  chars: 12345,
  kind: "pdf",
  pages: 12,
  url: null,
  truncated: false,
  added_at: "2026-10-05T12:00:00Z",
};
const NOTE: Material = {
  material_id: "m2",
  title: "Lab notes",
  permission: "internal",
  source: "note.md",
  chars: 100000,
  kind: "text",
  pages: null,
  url: null,
  truncated: true,
  added_at: null,
};
const ONE_PAGE: Material = { ...PAPER, material_id: "m3", title: "Short abstract", pages: 1, source: "abs.pdf" };

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response>;

/** A JSON response with the given status, as the Next.js route handlers return it. */
function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** Installs a fake fetch: GET /api/materials returns `list`; other requests go to `handler`. Returns the mock. */
function mockFetch(list: MaterialList | Response, handler?: Handler) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/materials" && !init?.method) return list instanceof Response ? list : json(list);
    if (!handler) throw new Error(`unexpected request ${init?.method} ${url}`);
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

/** A promise with its resolve function exposed, to hold a request open while the busy state is checked. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

/** The file input inside the drop zone (visually hidden, so it has no accessible role). */
function fileInput(): HTMLInputElement {
  return document.querySelector<HTMLInputElement>('input[type="file"]')!;
}

/** The aside's "Sources" and "Publishable" counters, as numbers. */
function counts() {
  const value = (label: string) => Number(screen.getByText(label, { selector: "p" }).nextElementSibling!.textContent);
  return { sources: value("Sources"), publishable: value("Publishable") };
}

beforeEach(() => vi.unstubAllGlobals());
afterEach(cleanup);

// Isolation tests of the source library (LibraryPanel driven through its UI; fetch to /api/materials is faked).
describe("LibraryPanel: list", () => {
  // Isolation test: shows loading skeletons, then each source with its file name, page count, characters,
  // truncation, date, a "Draft from this" link for publishable sources, and the counters.
  // Why: users decide which sources drafts may cite from this list; wrong metadata or links mislead them.
  it("loads and lists sources with their details", async () => {
    mockFetch({ read_only: false, materials: [PAPER, NOTE, ONE_PAGE] });
    const { container } = render(<LibraryPanel />);
    expect(container.querySelectorAll(".vx-skeleton")).toHaveLength(3);

    expect(await screen.findByText("Judge agreement paper")).toBeTruthy();
    expect(container.querySelectorAll(".vx-skeleton")).toHaveLength(0);
    expect(screen.getByText(/judge\.pdf · 12 pages · 12,345 characters · added Oct 5/)).toBeTruthy();
    expect(screen.getByText(/Note · 100,000 characters \(cut at 100,000\) · added Earlier/)).toBeTruthy();
    expect(screen.getByText(/abs\.pdf · 1 page · /)).toBeTruthy();
    const drafts = screen.getAllByRole("link", { name: /Draft from this/ });
    expect(drafts.map((a) => a.getAttribute("href"))).toEqual(["/ideas?source=m1", "/ideas?source=m3"]);
    expect(counts()).toEqual({ sources: 3, publishable: 2 });
    expect(screen.queryByText(/demo workspace is shared/)).toBeNull();
  });

  // Isolation test: in the read-only demo workspace, a notice is shown, permissions are plain badges and there are
  // no add or delete controls.
  // Why: the shared demo account must not let visitors change or delete its sources.
  it("is read-only in the demo workspace", async () => {
    mockFetch({ read_only: true, materials: [PAPER, NOTE] });
    render(<LibraryPanel />);
    expect(await screen.findByText(/The demo workspace is shared and read-only/)).toBeTruthy();
    expect(screen.getByText("Publishable", { selector: "span" }).className).toContain("text-success");
    expect(screen.getByText("Internal", { selector: "span" })).toBeTruthy();
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("button", { name: /Add source|Delete/ })).toBeNull();
  });

  // Isolation test: an empty personal library shows the empty state, whose button opens the add form.
  // Why: first-time users need a clear way to add their first source.
  it("shows an empty state that opens the add form", async () => {
    mockFetch({ read_only: false, materials: [] });
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /Add your first source/ }));
    expect(screen.getByRole("heading", { name: "Add a source" })).toBeTruthy();
    expect(screen.queryByText("No sources yet")).toBeNull();
    expect(counts()).toEqual({ sources: 0, publishable: 0 });
  });

  // Isolation test: an empty demo library shows the empty state without an add button.
  // Why: the demo account cannot add sources, so offering the button would only produce an error.
  it("hides the add button in an empty demo library", async () => {
    mockFetch({ read_only: true, materials: [] });
    render(<LibraryPanel />);
    expect(await screen.findByText("No sources yet")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  // Isolation test: a failed load shows the API's error message, a status fallback when the body has none, and
  // the network error message when fetch rejects.
  // Why: users must see why their library did not load instead of an endless skeleton.
  it.each([
    ["API message", () => json({ error: "Database unavailable" }, 500), "Database unavailable"],
    ["status fallback", () => new Response("oops", { status: 503 }), "Request failed (503)"],
  ])("shows load errors (%s)", async (_name, res, message) => {
    mockFetch(res());
    render(<LibraryPanel />);
    expect((await screen.findByRole("alert")).textContent).toBe(message);
    expect(document.querySelectorAll(".vx-skeleton")).toHaveLength(0);
  });

  // Isolation test: when fetch itself rejects (offline), the error message is shown.
  // Why: network failures must not leave the page loading forever.
  it("shows network errors", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("Failed to fetch"))));
    render(<LibraryPanel />);
    expect((await screen.findByRole("alert")).textContent).toBe("Failed to fetch");
  });

  // Isolation test: the side panel explains the character limit and the PDF limits are shown in the drop zone.
  // Why: limits (100,000 characters, PDF up to 20 MB) are product rules users must know before uploading.
  it("states the limits", async () => {
    mockFetch({ read_only: false, materials: [] });
    render(<LibraryPanel />);
    expect(screen.getByText(/up to 100,000 characters in total/)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /Add your first source/ }));
    expect(screen.getByText("PDF only · up to 20 MB · PDFs need a text layer")).toBeTruthy();
    expect(screen.getByText("Only you can see your sources.")).toBeTruthy();
  });
});

// Isolation tests of the "Add a source" form (PDF upload, paste a link, write a note; fetch is faked).
describe("LibraryPanel: add a source", () => {
  // Isolation test: picks a PDF, keeps the file name as default title, chooses "Internal", submits a multipart POST,
  // shows the busy text, then puts the new source at the top and closes the form.
  // Why: uploading a paper is the main way evidence enters the app, and its permission decides what Claude may see.
  it("uploads a PDF with the chosen permission", async () => {
    const user = userEvent.setup();
    const done = deferred<Response>();
    const fetchMock = mockFetch({ read_only: false, materials: [PAPER] }, () => done.promise);
    render(<LibraryPanel />);
    await user.click(await screen.findByRole("button", { name: /Add source/ }));
    const add = screen.getByRole("button", { name: /Add to library/ }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);

    await user.upload(fileInput(), new File(["%PDF-1.7"], "Scaling laws.pdf", { type: "application/pdf" }));
    expect(screen.getByText("Scaling laws.pdf")).toBeTruthy();
    expect(screen.getByText(/1 KB · click to choose another file/)).toBeTruthy();
    expect((screen.getByLabelText("Title") as HTMLInputElement).value).toBe("Scaling laws");
    await user.click(within(screen.getByRole("group", { name: "Use in drafts" })).getByRole("radio", { name: /^Internal/ }));
    await user.click(add);

    expect(screen.getByText(/Reading the PDF's text/)).toBeTruthy();
    expect(add.disabled).toBe(true);
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/api/materials");
    expect(init?.method).toBe("POST");
    const form = init?.body as FormData;
    expect((form.get("file") as File).name).toBe("Scaling laws.pdf");
    expect(form.get("title")).toBe("Scaling laws");
    expect(form.get("permission")).toBe("internal");
    expect(form.get("url")).toBeNull();

    const created: Material = { ...PAPER, material_id: "m9", title: "Scaling laws", permission: "internal" };
    done.resolve(json(created, 201));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Add a source" })).toBeNull());
    const titles = screen.getAllByText(/^(Scaling laws|Judge agreement paper)$/, { selector: "p" });
    expect(titles.map((t) => t.textContent)).toEqual(["Scaling laws", "Judge agreement paper"]);
    expect(counts()).toEqual({ sources: 2, publishable: 1 });
  });

  // Isolation test: non-PDF files and files over 20 MB are rejected with a message; a valid file shows its size in MB.
  // Why: the server only reads PDFs up to 20 MB; catching this early saves a slow failed upload.
  it("validates the file type and size", async () => {
    mockFetch({ read_only: false, materials: [] });
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /Add your first source/ }));

    fireEvent.change(fileInput(), { target: { files: [new File(["x"], "notes.docx")] } });
    expect(screen.getByRole("alert").textContent).toBe("Only PDF files are supported.");
    const huge = new File(["x"], "big.pdf");
    Object.defineProperty(huge, "size", { value: 21 * 1024 * 1024 });
    fireEvent.change(fileInput(), { target: { files: [huge] } });
    expect(screen.getByRole("alert").textContent).toBe("Files can be up to 20 MB.");
    fireEvent.change(fileInput(), { target: { files: [] } });
    expect(screen.queryByRole("alert")).toBeNull();

    const ok = new File(["x"], "ok.pdf");
    Object.defineProperty(ok, "size", { value: 2.5 * 1024 * 1024 });
    fireEvent.change(fileInput(), { target: { files: [ok] } });
    expect(screen.getByText(/2\.5 MB/)).toBeTruthy();
  });

  // Isolation test: dragging over the drop zone highlights it, leaving removes the highlight, and dropping a PDF
  // selects it without overwriting a title the user already typed.
  // Why: drag and drop is the advertised way to add a paper ("Drop a paper here").
  it("accepts a dropped PDF", async () => {
    mockFetch({ read_only: false, materials: [] });
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /Add your first source/ }));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "My title" } });
    const zone = fileInput().closest("label")!;
    fireEvent.dragOver(zone);
    expect(zone.className).toContain("border-accent/60");
    fireEvent.dragLeave(zone);
    expect(zone.className).not.toContain("border-accent/60");
    fireEvent.drop(zone, { dataTransfer: { files: [new File(["x"], "dropped.pdf")] } });
    expect(screen.getByText("dropped.pdf")).toBeTruthy();
    expect((screen.getByLabelText("Title") as HTMLInputElement).value).toBe("My title");
  });

  // Isolation test: in link mode the submit button needs an https link; submitting sends the trimmed URL, shows the
  // download busy text, and a server error is shown while the form stays open.
  // Why: fetching a paper by link can fail (login walls, non-PDF pages); the user must see why and keep their input.
  it("adds a paper by link and shows server errors", async () => {
    const user = userEvent.setup();
    const done = deferred<Response>();
    const fetchMock = mockFetch({ read_only: false, materials: [] }, () => done.promise);
    render(<LibraryPanel />);
    await user.click(await screen.findByRole("button", { name: /Add your first source/ }));
    await user.click(screen.getByRole("radio", { name: "Paste a link" }));
    const add = screen.getByRole("button", { name: /Add to library/ }) as HTMLButtonElement;
    const link = screen.getByLabelText("Paper link");

    await user.type(link, "http://arxiv.org/abs/1");
    expect(add.disabled).toBe(true);
    await user.clear(link);
    await user.type(link, "  https://arxiv.org/abs/2401.01234 ");
    expect(add.disabled).toBe(false);
    await user.click(add);
    expect(screen.getByText(/Downloading the PDF and reading its text/)).toBeTruthy();
    const form = fetchMock.mock.calls[1][1]?.body as FormData;
    expect(form.get("url")).toBe("https://arxiv.org/abs/2401.01234");
    expect(form.get("file")).toBeNull();
    expect(form.get("permission")).toBe("publishable");

    done.resolve(json({ error: "That page needs a login. Upload the PDF instead." }, 422));
    expect((await screen.findByRole("alert")).textContent).toBe("That page needs a login. Upload the PDF instead.");
    expect(screen.getByRole("heading", { name: "Add a source" })).toBeTruthy();
    expect(add.disabled).toBe(false);
  });

  // Isolation test: a note needs text and a title, counts characters, blocks notes over 100,000 characters, and
  // submits the note text with "Saving…" as busy text.
  // Why: notes are stored as text up to the per-source limit; over-long notes would be cut silently otherwise.
  it("adds a note within the character limit", async () => {
    const done = deferred<Response>();
    const fetchMock = mockFetch({ read_only: false, materials: [] }, () => done.promise);
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /Add your first source/ }));
    fireEvent.click(screen.getByRole("radio", { name: "Write a note" }));
    const add = screen.getByRole("button", { name: /Add to library/ }) as HTMLButtonElement;
    const note = screen.getByLabelText("Note");

    fireEvent.change(note, { target: { value: "Judge agreed on 5 of 8 task families." } });
    expect(add.disabled).toBe(true); // no title yet
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Judge results" } });
    expect(add.disabled).toBe(false);
    expect(screen.getByText("37 / 100,000 characters")).toBeTruthy();

    fireEvent.change(note, { target: { value: "x".repeat(100_001) } });
    expect(add.disabled).toBe(true);
    expect(screen.getByText("100,001 / 100,000 characters").className).toContain("text-danger");

    fireEvent.change(note, { target: { value: "Judge agreed on 5 of 8 task families." } });
    fireEvent.click(add);
    expect(await screen.findByText("Saving…")).toBeTruthy();
    const form = fetchMock.mock.calls[1][1]?.body as FormData;
    expect(form.get("note")).toBe("Judge agreed on 5 of 8 task families.");
    expect(form.get("title")).toBe("Judge results");
    done.resolve(json({ ...NOTE, material_id: "m7", title: "Judge results", truncated: false, chars: 37 }));
    expect(await screen.findByText(/Note · 37 characters · added Earlier/)).toBeTruthy();
  });

  // Isolation test: the Close (X) and Cancel buttons both close the form without any request.
  // Why: users must be able to back out of adding a source.
  it("closes the form with Close or Cancel", async () => {
    const fetchMock = mockFetch({ read_only: false, materials: [PAPER] });
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /Add source/ }));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("heading", { name: "Add a source" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Add source/ }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("heading", { name: "Add a source" })).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

// Isolation tests of each source row's actions (change permission, delete; fetch is faked).
describe("LibraryPanel: source actions", () => {
  // Isolation test: switching a publishable source to Internal sends PATCH /api/materials/:id, then removes its
  // "Draft from this" link and lowers the publishable count.
  // Why: the permission decides whether drafts may cite a source; the UI must reflect the saved value.
  it("changes a source's permission", async () => {
    const fetchMock = mockFetch({ read_only: false, materials: [PAPER] }, () => json({ ...PAPER, permission: "internal" }));
    render(<LibraryPanel />);
    const group = await screen.findByRole("radiogroup", { name: "Use of Judge agreement paper" });
    expect(within(group).getByRole("radio", { name: "Publishable" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(within(group).getByRole("radio", { name: "Internal" }));

    await waitFor(() => expect(screen.queryByRole("link", { name: /Draft from this/ })).toBeNull());
    expect(within(group).getByRole("radio", { name: "Internal" }).getAttribute("aria-checked")).toBe("true");
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/api/materials/m1");
    expect(init?.method).toBe("PATCH");
    expect(JSON.parse(String(init?.body))).toEqual({ permission: "internal" });
    expect(counts()).toEqual({ sources: 1, publishable: 0 });
  });

  // Isolation test: a failed permission change shows the API error in the row and keeps the old value.
  // Why: silently keeping a source "Publishable" after a failed change could leak it into drafts unexpectedly.
  it("shows permission change errors", async () => {
    mockFetch({ read_only: false, materials: [NOTE] }, () => json({ error: "Source not found" }, 404));
    render(<LibraryPanel />);
    const group = await screen.findByRole("radiogroup", { name: "Use of Lab notes" });
    fireEvent.click(within(group).getByRole("radio", { name: "Publishable" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Source not found");
    expect(within(group).getByRole("radio", { name: "Internal" }).getAttribute("aria-checked")).toBe("true");
  });

  // Isolation test: delete asks for confirmation; "Keep" cancels, "Delete" sends DELETE and removes the row.
  // Why: deleting a source is irreversible, so it needs a confirmation step.
  it("deletes a source after confirmation", async () => {
    const fetchMock = mockFetch({ read_only: false, materials: [PAPER, NOTE] }, () => new Response(null, { status: 204 }));
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete Lab notes" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Delete Lab notes" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByText("Lab notes")).toBeNull());
    expect(fetchMock.mock.calls[1]).toEqual(["/api/materials/m2", { method: "DELETE" }]);
    expect(counts()).toEqual({ sources: 1, publishable: 1 });
  });

  // Isolation test: a failed delete keeps the row and shows the error.
  // Why: users must know the source still exists when the server refused to delete it.
  it("shows delete errors", async () => {
    mockFetch({ read_only: false, materials: [PAPER] }, () => json({ error: "Try again later" }, 500));
    render(<LibraryPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete Judge agreement paper" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Try again later");
    expect(screen.getByText("Judge agreement paper")).toBeTruthy();
  });
});

// Isolation test of the library page wrapper (fetch is faked).
describe("LibraryPage", () => {
  // Isolation test: the page shows its header with the step eyebrow and mounts the library panel.
  // Why: the route must render the panel under the expected title.
  it("renders the header and the panel", async () => {
    mockFetch({ read_only: false, materials: [PAPER] });
    render(<LibraryPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Source library" })).toBeTruthy();
    expect(screen.getByText("Step 1 · Your evidence")).toBeTruthy();
    expect(await screen.findByText("Judge agreement paper")).toBeTruthy();
  });
});
