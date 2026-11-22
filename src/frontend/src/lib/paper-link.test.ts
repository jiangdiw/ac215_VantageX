import { describe, expect, it, vi } from "vitest";

import { MAX_UPLOAD_BYTES } from "./materials-contract";
import { PaperLinkError, downloadPaper, fileNameFor, isPublicAddress, normalizePaperUrl, type Get, type RawResponse } from "./paper-link";

const PDF = Buffer.from("%PDF-1.7\n1 0 obj\n<<>>\nendobj\n");

async function* body(...chunks: Buffer[]) {
  for (const c of chunks) yield c;
}

const reply = (status: number, headers: Record<string, string> = {}, data: Buffer[] = []): RawResponse => ({
  status,
  headers,
  body: body(...data),
});

async function failure(promise: Promise<unknown>): Promise<PaperLinkError> {
  try {
    await promise;
  } catch (err) {
    expect(err).toBeInstanceOf(PaperLinkError);
    return err as PaperLinkError;
  }
  throw new Error("expected a PaperLinkError");
}

describe("normalizePaperUrl", () => {
  it("turns an arXiv page into its PDF", () => {
    expect(normalizePaperUrl("https://arxiv.org/abs/2401.01234").href).toBe("https://arxiv.org/pdf/2401.01234");
    expect(normalizePaperUrl("https://arxiv.org/abs/2401.01234v2#section").href).toBe("https://arxiv.org/pdf/2401.01234v2");
    expect(normalizePaperUrl("https://arxiv.org/pdf/2401.01234.pdf").href).toBe("https://arxiv.org/pdf/2401.01234");
    expect(normalizePaperUrl("  https://www.arxiv.org/abs/cs/0501001  ").href).toBe("https://arxiv.org/pdf/cs/0501001");
  });

  it("turns an OpenReview forum page into its PDF", () => {
    expect(normalizePaperUrl("https://openreview.net/forum?id=AbC123").href).toBe("https://openreview.net/pdf?id=AbC123");
  });

  it("keeps other https links as they are", () => {
    expect(normalizePaperUrl("https://example.org/papers/judge.pdf").href).toBe("https://example.org/papers/judge.pdf");
  });

  it.each([
    ["not a link", "judge reliability"],
    ["http", "http://arxiv.org/abs/2401.01234"],
    ["file", "file:///etc/passwd"],
    ["credentials", "https://user:pw@example.org/a.pdf"],
    ["custom port", "https://example.org:8443/a.pdf"],
    ["IPv4", "https://93.184.216.34/a.pdf"],
    ["loopback", "https://127.0.0.1/a.pdf"],
    ["IPv6", "https://[::1]/a.pdf"],
    ["localhost", "https://localhost/a.pdf"],
    ["bare host", "https://intranet/a.pdf"],
  ])("rejects %s", (_name, link) => {
    expect(() => normalizePaperUrl(link)).toThrow(PaperLinkError);
  });
});

describe("isPublicAddress", () => {
  it.each(["8.8.8.8", "151.101.1.42", "2606:4700:4700::1111"])("accepts %s", (a) => expect(isPublicAddress(a)).toBe(true));
  it.each([
    "127.0.0.1",
    "10.1.2.3",
    "172.16.0.1",
    "172.31.255.255",
    "192.168.1.1",
    "169.254.169.254",
    "100.64.0.1",
    "0.0.0.0",
    "224.0.0.1",
    "::1",
    "fd00::1",
    "fe80::1",
    "::ffff:10.0.0.1",
    "not-an-ip",
  ])("rejects %s", (a) => expect(isPublicAddress(a)).toBe(false));
  it("treats 172.32.x as public", () => expect(isPublicAddress("172.32.0.1")).toBe(true));
});

describe("fileNameFor", () => {
  it("names the file after the paper id", () => {
    expect(fileNameFor(new URL("https://arxiv.org/pdf/2401.01234v2"))).toBe("2401.01234v2.pdf");
    expect(fileNameFor(new URL("https://openreview.net/pdf?id=AbC123"))).toBe("AbC123.pdf");
    expect(fileNameFor(new URL("https://example.org/papers/My%20Paper.pdf"))).toBe("My-Paper.pdf");
    expect(fileNameFor(new URL("https://example.org/"))).toBe("example.org.pdf");
  });
});

describe("downloadPaper", () => {
  it("returns the PDF bytes and a file name", async () => {
    const get = vi.fn<Get>(async () => reply(200, { "content-type": "application/pdf" }, [PDF.subarray(0, 10), PDF.subarray(10)]));
    const out = await downloadPaper("https://arxiv.org/abs/2401.01234", get);
    expect(out.fileName).toBe("2401.01234.pdf");
    expect(out.bytes.equals(PDF)).toBe(true);
    expect(get.mock.calls[0][0].href).toBe("https://arxiv.org/pdf/2401.01234");
  });

  it("follows a redirect and checks the new address", async () => {
    const get = vi.fn<Get>(async (url) =>
      url.hostname === "short.example.org" ? reply(302, { location: "https://cdn.example.org/p.pdf" }) : reply(200, {}, [PDF]),
    );
    const out = await downloadPaper("https://short.example.org/x", get);
    expect(out.fileName).toBe("p.pdf");
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("refuses a redirect to an address that is not allowed", async () => {
    for (const location of ["http://example.org/p.pdf", "https://169.254.169.254/latest", "https://localhost/p.pdf"]) {
      const get = vi.fn<Get>(async () => reply(302, { location }));
      expect((await failure(downloadPaper("https://example.org/x", get))).status).toBe(400);
      expect(get).toHaveBeenCalledTimes(1);
    }
  });

  it("stops redirect loops", async () => {
    const get = vi.fn<Get>(async () => reply(302, { location: "https://example.org/again" }));
    expect((await failure(downloadPaper("https://example.org/x", get))).status).toBe(502);
    expect(get).toHaveBeenCalledTimes(4);
  });

  it("explains a missing page and a blocked page", async () => {
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(404)))).status).toBe(404);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(403)))).message).toMatch(/upload it instead/);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(500)))).status).toBe(502);
  });

  it("refuses an HTML page that is not a PDF", async () => {
    const html = Buffer.from("<!doctype html><title>Paper</title>");
    expect((await failure(downloadPaper("https://example.org/paper", async () => reply(200, { "content-type": "text/html" }, [html])))).status).toBe(415);
  });

  it("refuses files over 20 MB, declared or streamed", async () => {
    const declared = reply(200, { "content-length": String(MAX_UPLOAD_BYTES + 1) }, [PDF]);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => declared))).status).toBe(413);
    const big = Buffer.alloc(MAX_UPLOAD_BYTES / 2 + 1, 1);
    const streamed = reply(200, {}, [Buffer.concat([PDF, big]), big]);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => streamed))).status).toBe(413);
  });

  it("releases the connection in every case", async () => {
    const close = vi.fn();
    await downloadPaper("https://example.org/a.pdf", async () => ({ ...reply(200, {}, [PDF]), close }));
    await failure(downloadPaper("https://example.org/a.pdf", async () => ({ ...reply(404), close })));
    expect(close).toHaveBeenCalledTimes(2);
  });
});
