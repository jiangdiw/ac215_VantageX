import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MaterialError } from "@/lib/material-error";
import { MAX_SOURCE_CHARS, MAX_UPLOAD_BYTES } from "@/lib/materials-contract";
import { PaperLinkError } from "@/lib/paper-link";

const mocks = vi.hoisted(() => ({
  readSession: vi.fn(),
  listMaterials: vi.fn(),
  addMaterial: vi.fn(),
  downloadPaper: vi.fn(),
  pdfToText: vi.fn(),
}));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/materials", async () => ({
  MaterialError: (await import("@/lib/material-error")).MaterialError,
  listMaterials: mocks.listMaterials,
  addMaterial: mocks.addMaterial,
}));
vi.mock("@/lib/paper-link", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/paper-link")>()),
  downloadPaper: mocks.downloadPaper,
}));
vi.mock("@/lib/pdf-text", () => ({ pdfToText: mocks.pdfToText }));

const { GET, POST } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };
const DEMO = { ...USER, userId: "demo", isDemo: true };
const PDF = new TextEncoder().encode("%PDF-1.7\nfake");

/** A POST /api/materials request carrying `fields` as multipart form data. */
function post(fields: Record<string, string | File>): NextRequest {
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  return new NextRequest("http://localhost/api/materials", { method: "POST", body: form });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
  mocks.addMaterial.mockImplementation(async (_user: string, input: { title: string }) => ({ material_id: "m1", title: input.title }));
  mocks.pdfToText.mockResolvedValue({ text: "Extracted.", pages: 2 });
});

// GET /api/materials: the signed-in user's source list. Isolation tests (session and store faked).
describe("GET /api/materials", () => {
  // Isolation test: GET answers 401 without a session and never reads the store.
  // Why: only signed-in users may list sources.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect(mocks.listMaterials).not.toHaveBeenCalled();
  });

  // Isolation test: GET lists the caller's own sources and flags the demo account as read-only.
  // Why: the library page hides the add/delete controls for the shared demo workspace.
  it("lists the caller's sources with the read-only flag", async () => {
    mocks.listMaterials.mockResolvedValue([{ material_id: "m1" }]);
    mocks.readSession.mockResolvedValue(DEMO);
    const res = await GET();
    expect(await res.json()).toEqual({ read_only: true, materials: [{ material_id: "m1" }] });
    expect(mocks.listMaterials).toHaveBeenCalledWith("demo");
  });
});

// POST /api/materials: add a note, a PDF upload or a PDF link. Isolation tests (session, store, PDF parser and download faked).
describe("POST /api/materials", () => {
  // Isolation test: POST answers 401 without a session and 403 for the demo account, storing nothing.
  // Why: only signed-in users may add sources, and the shared demo workspace is read-only.
  it("rejects anonymous and demo callers", async () => {
    mocks.readSession.mockResolvedValueOnce(null);
    expect((await POST(post({ note: "x", title: "t" }))).status).toBe(401);
    mocks.readSession.mockResolvedValueOnce(DEMO);
    expect((await POST(post({ note: "x", title: "t" }))).status).toBe(403);
    expect(mocks.addMaterial).not.toHaveBeenCalled();
  });

  // Isolation test: POST answers 400 for a body that is not multipart and for an unknown permission value.
  // Why: input validation - permission must be exactly publishable or internal.
  it("validates the form", async () => {
    const json = new NextRequest("http://localhost/api/materials", { method: "POST", body: "{}", headers: { "content-type": "application/json" } });
    expect((await POST(json)).status).toBe(400);
    const res = await POST(post({ note: "Hello", title: "t", permission: "public" }));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ error: "Unknown permission" });
  });

  // Isolation test: POST stores a pasted note as a text source owned by the caller and answers 201.
  // Why: notes are a primary input; owner id and permission must come from the session and the form.
  it("stores a note", async () => {
    const res = await POST(post({ note: "  Line one.  \r\nLine two.", title: " My note ", permission: "internal" }));
    expect(res.status).toBe(201);
    expect(mocks.addMaterial).toHaveBeenCalledWith("u1", {
      title: "My note",
      kind: "text",
      source: "note.md",
      permission: "internal",
      text: "Line one.\nLine two.",
    });
  });

  // Isolation test: POST answers 400 for a note without a title and 413 for a note over MAX_SOURCE_CHARS.
  // Why: a note needs a name in the library, and the size cap keeps one source within the drafting budget.
  it("rejects an untitled or overlong note", async () => {
    expect((await POST(post({ note: "Hello" }))).status).toBe(400);
    const res = await POST(post({ note: "a".repeat(MAX_SOURCE_CHARS + 1), title: "Big" }));
    expect(res.status).toBe(413);
    expect((await res.json()).error).toContain("100,001");
    expect(mocks.addMaterial).not.toHaveBeenCalled();
  });

  // Isolation test: POST extracts the text of an uploaded PDF and stores it titled after the file name.
  // Why: PDFs are stored as text only; the default title must come from the file name.
  it("stores an uploaded PDF's text", async () => {
    const res = await POST(post({ file: new File([PDF], "2401.01234.pdf", { type: "application/pdf" }) }));
    expect(res.status).toBe(201);
    expect(mocks.pdfToText).toHaveBeenCalledWith(PDF);
    expect(mocks.addMaterial).toHaveBeenCalledWith("u1", {
      title: "2401.01234",
      kind: "pdf",
      source: "2401.01234.pdf",
      sourceUrl: null,
      permission: "publishable",
      text: "Extracted.",
      pages: 2,
    });
  });

  // Isolation test: POST refuses a non-PDF file with 415 and a file over 20 MB with 413, without parsing either.
  // Why: only PDFs are supported, and oversized uploads must be refused before any work is done on them.
  it("refuses non-PDF and oversized files", async () => {
    expect((await POST(post({ file: new File(["hi"], "notes.docx") }))).status).toBe(415);
    const big = new File([new Uint8Array(MAX_UPLOAD_BYTES + 1)], "big.pdf");
    expect((await POST(post({ file: big }))).status).toBe(413);
    expect(mocks.pdfToText).not.toHaveBeenCalled();
  });

  // Isolation test: POST downloads a pasted link, stores its text with the link as sourceUrl and answers 201.
  // Why: "Paste a link" must keep where the PDF came from so the library can show it.
  it("stores a PDF from a link", async () => {
    mocks.downloadPaper.mockResolvedValue({ bytes: Buffer.from(PDF), fileName: "2401.01234.pdf" });
    const res = await POST(post({ url: " https://arxiv.org/abs/2401.01234 ", title: "Paper" }));
    expect(res.status).toBe(201);
    expect(mocks.downloadPaper).toHaveBeenCalledWith("https://arxiv.org/abs/2401.01234");
    expect(mocks.addMaterial.mock.calls[0][1]).toMatchObject({ title: "Paper", sourceUrl: "https://arxiv.org/abs/2401.01234" });
  });

  // Isolation test: POST answers with the status of a PaperLinkError or MaterialError (e.g. 400 link, 409 limit).
  // Why: user-safe errors (bad link, 50-source limit) must reach the page with their own status, not a 500.
  it("maps link and source errors to their status", async () => {
    mocks.downloadPaper.mockRejectedValue(new PaperLinkError(400, "Only https links are supported."));
    let res = await POST(post({ url: "http://x.org/a.pdf" }));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ error: "Only https links are supported." });

    mocks.addMaterial.mockRejectedValue(new MaterialError(409, "You can keep up to 50 sources."));
    res = await POST(post({ note: "Hello", title: "t" }));
    expect(res.status).toBe(409);
  });

  // Isolation test: POST rethrows unexpected errors instead of answering with their message.
  // Why: internal error details (e.g. database errors) must not leak to the browser.
  it("rethrows unexpected errors", async () => {
    mocks.addMaterial.mockRejectedValue(new Error("db down"));
    await expect(POST(post({ note: "Hello", title: "t" }))).rejects.toThrow("db down");
  });

  // Isolation test: POST answers 400 when the form has no note, file or link.
  // Why: an empty submit must give a clear message instead of storing an empty source.
  it("asks for content when nothing was sent", async () => {
    expect((await POST(post({ title: "t" }))).status).toBe(400);
  });
});
