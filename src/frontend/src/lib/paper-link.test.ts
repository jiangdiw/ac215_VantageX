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

/** Awaits a promise that must reject with a PaperLinkError, and returns that error for further checks. */
async function failure(promise: Promise<unknown>): Promise<PaperLinkError> {
  try {
    await promise;
  } catch (err) {
    expect(err).toBeInstanceOf(PaperLinkError);
    return err as PaperLinkError;
  }
  throw new Error("expected a PaperLinkError");
}

// normalizePaperUrl(): validates a pasted paper link and rewrites arXiv/OpenReview pages to their PDF URL.
// Unit tests.
describe("normalizePaperUrl", () => {
  // Unit test: normalizePaperUrl maps arXiv abs/pdf links to arxiv.org/pdf/ID.
  // Covers version suffix, #fragment, .pdf, www. and old ids like cs/0501001.
  // Why: users paste the abstract page, but we need the PDF bytes to extract text.
  it("turns an arXiv page into its PDF", () => {
    expect(normalizePaperUrl("https://arxiv.org/abs/2401.01234").href).toBe("https://arxiv.org/pdf/2401.01234");
    expect(normalizePaperUrl("https://arxiv.org/abs/2401.01234v2#section").href).toBe("https://arxiv.org/pdf/2401.01234v2");
    expect(normalizePaperUrl("https://arxiv.org/pdf/2401.01234.pdf").href).toBe("https://arxiv.org/pdf/2401.01234");
    expect(normalizePaperUrl("  https://www.arxiv.org/abs/cs/0501001  ").href).toBe("https://arxiv.org/pdf/cs/0501001");
  });

  // Unit test: normalizePaperUrl turns openreview.net/forum?id=X into openreview.net/pdf?id=X.
  // Why: the forum page is HTML; the PDF itself lives at /pdf.
  it("turns an OpenReview forum page into its PDF", () => {
    expect(normalizePaperUrl("https://openreview.net/forum?id=AbC123").href).toBe("https://openreview.net/pdf?id=AbC123");
  });

  // Unit test: normalizePaperUrl returns an https link on an unknown host unchanged.
  // Why: the rewrite must only touch known paper sites and not mangle other links.
  it("keeps other https links as they are", () => {
    expect(normalizePaperUrl("https://example.org/papers/judge.pdf").href).toBe("https://example.org/papers/judge.pdf");
  });

  // Unit test: normalizePaperUrl rejects links the server must not fetch.
  // Non-links, http, file://, user:pw@, custom ports, IPv4/IPv6/loopback IPs, localhost and bare hosts.
  // Why: SSRF protection - the server fetches this link, so it must not reach local files or internal hosts.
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

// isPublicAddress(): checks a DNS-resolved IP is on the public internet (SSRF and DNS-rebinding guard).
// Unit tests.
describe("isPublicAddress", () => {
  // Unit test: isPublicAddress accepts public IPv4/IPv6 addresses (Google DNS, Fastly, Cloudflare).
  // Why: the guard must not block legitimate paper hosts.
  it.each(["8.8.8.8", "151.101.1.42", "2606:4700:4700::1111"])("accepts %s", (a) => expect(isPublicAddress(a)).toBe(true));
  // Unit test: isPublicAddress rejects loopback, private, metadata, reserved and non-IP addresses.
  // Private 10/172.16-31/192.168, cloud metadata 169.254.169.254, CGNAT, 0.0.0.0, multicast,
  // IPv6 ::1 / fd00 / fe80, IPv4-mapped private (::ffff:10.0.0.1) and non-IPs.
  // Why: these would let an attacker make our server read internal services or cloud credentials (SSRF).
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
  // Unit test: isPublicAddress treats 172.32.0.1 as public because only 172.16.x-172.31.x is private.
  // Why: boundary test so the 172.16.0.0/12 check is not too broad (off-by-one).
  it("treats 172.32.x as public", () => expect(isPublicAddress("172.32.0.1")).toBe(true));
});

// fileNameFor(): the file name stored for a source downloaded from a link. Unit tests.
describe("fileNameFor", () => {
  // Unit test: fileNameFor names the file after the paper id, a sanitized path or the host.
  // Uses the arXiv id, the OpenReview id param, a sanitized path ('My%20Paper' -> 'My-Paper') or the host.
  // Why: gives a readable, filesystem-safe name and never '.pdf.pdf' or an empty name.
  it("names the file after the paper id", () => {
    expect(fileNameFor(new URL("https://arxiv.org/pdf/2401.01234v2"))).toBe("2401.01234v2.pdf");
    expect(fileNameFor(new URL("https://openreview.net/pdf?id=AbC123"))).toBe("AbC123.pdf");
    expect(fileNameFor(new URL("https://example.org/papers/My%20Paper.pdf"))).toBe("My-Paper.pdf");
    expect(fileNameFor(new URL("https://example.org/"))).toBe("example.org.pdf");
  });
});

// downloadPaper(): downloads the PDF behind a link; the network is a fake `get` function, so no real HTTP.
// Isolation tests.
describe("downloadPaper", () => {
  // Isolation test: downloadPaper fetches an arXiv link's PDF through the fake `get` and returns its bytes and name.
  // The URL fetched is arxiv.org/pdf/..., chunks rejoin byte-for-byte, and the name is 2401.01234.pdf.
  // Why: happy path - the normalized URL is what is fetched and the PDF is not corrupted.
  it("returns the PDF bytes and a file name", async () => {
    const get = vi.fn<Get>(async () => reply(200, { "content-type": "application/pdf" }, [PDF.subarray(0, 10), PDF.subarray(10)]));
    const out = await downloadPaper("https://arxiv.org/abs/2401.01234", get);
    expect(out.fileName).toBe("2401.01234.pdf");
    expect(out.bytes.equals(PDF)).toBe(true);
    expect(get.mock.calls[0][0].href).toBe("https://arxiv.org/pdf/2401.01234");
  });

  // Isolation test: downloadPaper follows a fake 302 to another https host and names the file from the final URL.
  // Two requests are made.
  // Why: short links and CDNs redirect, so redirects must work.
  it("follows a redirect and checks the new address", async () => {
    const get = vi.fn<Get>(async (url) =>
      url.hostname === "short.example.org" ? reply(302, { location: "https://cdn.example.org/p.pdf" }) : reply(200, {}, [PDF]),
    );
    const out = await downloadPaper("https://short.example.org/x", get);
    expect(out.fileName).toBe("p.pdf");
    expect(get).toHaveBeenCalledTimes(2);
  });

  // Isolation test: downloadPaper refuses fake redirects to disallowed addresses with 400 and makes no second request.
  // Disallowed targets: http, the cloud metadata IP and localhost.
  // Why: SSRF via redirect - a public URL could bounce our server to an internal address; every hop is re-checked.
  it("refuses a redirect to an address that is not allowed", async () => {
    for (const location of ["http://example.org/p.pdf", "https://169.254.169.254/latest", "https://localhost/p.pdf"]) {
      const get = vi.fn<Get>(async () => reply(302, { location }));
      expect((await failure(downloadPaper("https://example.org/x", get))).status).toBe(400);
      expect(get).toHaveBeenCalledTimes(1);
    }
  });

  // Isolation test: downloadPaper stops an endless fake redirect chain with 502 after 4 requests (MAX_REDIRECTS = 3).
  // Why: prevents infinite loops and wasted server resources.
  it("stops redirect loops", async () => {
    const get = vi.fn<Get>(async () => reply(302, { location: "https://example.org/again" }));
    expect((await failure(downloadPaper("https://example.org/x", get))).status).toBe(502);
    expect(get).toHaveBeenCalledTimes(4);
  });

  // Isolation test: downloadPaper turns fake 404, 403 and 500 answers into clear errors.
  // 404 -> 404, 403 -> message telling the user to upload the PDF instead, 500 -> 502.
  // Why: users get a clear, actionable error instead of a generic failure.
  it("explains a missing page and a blocked page", async () => {
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(404)))).status).toBe(404);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(403)))).message).toMatch(/upload it instead/);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => reply(500)))).status).toBe(502);
  });

  // Isolation test: downloadPaper refuses a fake 200 answer whose body is HTML (no %PDF- magic bytes) with 415.
  // Why: many links point to landing pages; saving HTML as a PDF would break text extraction.
  it("refuses an HTML page that is not a PDF", async () => {
    const html = Buffer.from("<!doctype html><title>Paper</title>");
    expect((await failure(downloadPaper("https://example.org/paper", async () => reply(200, { "content-type": "text/html" }, [html])))).status).toBe(415);
  });

  // Isolation test: downloadPaper refuses files over 20 MB with 413.
  // Checked both when Content-Length says so and when the streamed body grows past it.
  // Why: protects server memory; a missing or lying Content-Length must not bypass the limit.
  it("refuses files over 20 MB, declared or streamed", async () => {
    const declared = reply(200, { "content-length": String(MAX_UPLOAD_BYTES + 1) }, [PDF]);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => declared))).status).toBe(413);
    const big = Buffer.alloc(MAX_UPLOAD_BYTES / 2 + 1, 1);
    const streamed = reply(200, {}, [Buffer.concat([PDF, big]), big]);
    expect((await failure(downloadPaper("https://example.org/a.pdf", async () => streamed))).status).toBe(413);
  });

  // Isolation test: downloadPaper calls close() on the fake response after a success and after a 404 failure.
  // Why: avoids leaking open connections when the body is not read to the end.
  it("releases the connection in every case", async () => {
    const close = vi.fn();
    await downloadPaper("https://example.org/a.pdf", async () => ({ ...reply(200, {}, [PDF]), close }));
    await failure(downloadPaper("https://example.org/a.pdf", async () => ({ ...reply(404), close })));
    expect(close).toHaveBeenCalledTimes(2);
  });
});
