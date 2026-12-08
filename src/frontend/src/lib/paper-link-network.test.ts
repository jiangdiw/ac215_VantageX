import { EventEmitter } from "node:events";
import { Readable } from "node:stream";

import { beforeEach, describe, expect, it, vi } from "vitest";

import { PaperLinkError, downloadPaper } from "./paper-link";

type Address = { address: string; family: number };
type LookupCallback = (err: Error | null, address: string | Address[], family?: number) => void;
type LookupFn = (hostname: string, options: { all?: boolean }, callback: LookupCallback) => void;
type ResponseCallback = (res: unknown) => void;

/** A fake ClientRequest: records end(), and destroy(err) emits "error" like node:https does. */
class FakeRequest extends EventEmitter {
  end = vi.fn();
  destroy(err?: Error) {
    if (err) this.emit("error", err);
    return this;
  }
}

const net = vi.hoisted(() => ({
  dnsLookup: vi.fn(),
  request: vi.fn(),
}));
vi.mock("node:dns", () => ({ lookup: net.dnsLookup, default: { lookup: net.dnsLookup } }));
vi.mock("node:https", () => ({ request: net.request, default: { request: net.request } }));

/** The last call to the faked https.request: URL, options (incl. the lookup guard), response callback, request. */
let last: { url: URL; options: { lookup: LookupFn; timeout: number; headers: Record<string, string> }; respond: ResponseCallback; req: FakeRequest };

const PDF = Buffer.from("%PDF-1.7\n1 0 obj\n<<>>\nendobj\n");

/** A fake IncomingMessage: a readable stream of `chunks` with a status code and headers. */
function incoming(statusCode: number, headers: Record<string, string | string[]>, chunks: Buffer[] = []) {
  return Object.assign(Readable.from(chunks), { statusCode, headers });
}

/** Makes the faked DNS answer every lookup with `addresses` (or with `err`). */
function dnsAnswers(addresses: Address[], err: Error | null = null) {
  net.dnsLookup.mockImplementation((_host: string, _opts: unknown, cb: (e: Error | null, a: Address[]) => void) => cb(err, addresses));
}

/** Runs the request's DNS lookup guard for `hostname` and returns what it passed to its callback. */
function runLookup(options: { all?: boolean } = {}): Promise<{ err: Error | null; address: unknown; family: unknown }> {
  return new Promise((resolve) => last.options.lookup("paper.example.org", options, (err, address, family) => resolve({ err, address, family })));
}

beforeEach(() => {
  vi.clearAllMocks();
  net.request.mockImplementation((url: URL, options: typeof last.options, respond: ResponseCallback) => {
    last = { url, options, respond, req: new FakeRequest() };
    return last.req;
  });
});

// The default network function of downloadPaper (httpsGet over node:https) and its DNS guard. node:dns and
// node:https are faked, so nothing leaves the machine. Isolation tests.
describe("downloadPaper over https", () => {
  // Isolation test: downloadPaper's default getter requests the normalized URL with a timeout and PDF accept header.
  // It then streams the faked response into the result and releases the connection.
  // Why: the production path (not the injected test getter) must actually return the bytes and close the socket.
  it("downloads a PDF through node:https", async () => {
    const pending = downloadPaper("https://arxiv.org/abs/2401.01234");
    expect(String(last.url)).toBe("https://arxiv.org/pdf/2401.01234");
    expect(last.options.timeout).toBe(30_000);
    expect(last.options.headers.accept).toBe("application/pdf");
    expect(last.req.end).toHaveBeenCalled();

    const res = incoming(200, { "content-type": "application/pdf", "set-cookie": ["a=1", "b=2"] }, [PDF]);
    const destroy = vi.spyOn(res, "destroy");
    last.respond(res);
    const out = await pending;
    expect(out.bytes.equals(PDF)).toBe(true);
    expect(out.fileName).toBe("2401.01234.pdf");
    expect(destroy).toHaveBeenCalled();
  });

  // Isolation test: a request timeout turns into PaperLinkError 504.
  // Why: a slow or hanging site must not hold the upload request open forever.
  it("maps a timeout to 504", async () => {
    const pending = downloadPaper("https://example.org/a.pdf");
    last.req.emit("timeout");
    await expect(pending).rejects.toMatchObject({ status: 504 });
  });

  // Isolation test: a network error turns into PaperLinkError 502 with a readable message.
  // Why: connection errors must reach the user as a clear message, not an unhandled 500.
  it("maps a network error to 502", async () => {
    const pending = downloadPaper("https://example.org/a.pdf");
    last.req.emit("error", new Error("ECONNRESET"));
    const err = await pending.catch((e: unknown) => e);
    expect(err).toBeInstanceOf(PaperLinkError);
    expect(err).toMatchObject({ status: 502, message: "Could not reach that site: ECONNRESET" });
  });

  // Isolation test: a PaperLinkError raised during the request (by the DNS guard) is passed on unchanged.
  // Why: the guard's 400 "not on the public internet" must not be rewritten into a generic 502.
  it("keeps the DNS guard's error", async () => {
    const pending = downloadPaper("https://example.org/a.pdf");
    last.req.emit("error", new PaperLinkError(400, "That address is not on the public internet."));
    await expect(pending).rejects.toMatchObject({ status: 400 });
  });

  // Isolation test: a 410 Gone and a 504 upstream answer from the real getter map to 404 and 502.
  // Why: users need "not found" for removed papers and a clear upstream error otherwise.
  it("maps 410 and upstream 5xx answers", async () => {
    let pending = downloadPaper("https://example.org/a.pdf");
    last.respond(incoming(410, {}));
    await expect(pending).rejects.toMatchObject({ status: 404 });

    pending = downloadPaper("https://example.org/a.pdf");
    last.respond(incoming(504, {}));
    await expect(pending).rejects.toMatchObject({ status: 502, message: "The site answered with an error (504)." });
  });
});

// The DNS lookup guard passed to https.request: refuses hosts that resolve to non-public addresses (SSRF and
// DNS-rebinding protection). Isolation tests (node:dns faked).
describe("DNS lookup guard", () => {
  // Isolation test: the guard refuses a host that resolves only to a private or metadata address.
  // Why: SSRF - a public-looking hostname must not let the server reach 10.x, 127.x or 169.254.169.254.
  it.each([["10.0.0.5"], ["127.0.0.1"], ["169.254.169.254"], ["::1"]])("refuses %s", async (address) => {
    void downloadPaper("https://paper.example.org/a.pdf").catch(() => undefined);
    dnsAnswers([{ address, family: address.includes(":") ? 6 : 4 }]);
    const out = await runLookup();
    expect(out.err).toBeInstanceOf(PaperLinkError);
    expect((out.err as PaperLinkError).status).toBe(400);
  });

  // Isolation test: the guard refuses a host whose answers mix a public and a private address.
  // Why: DNS rebinding - the socket could otherwise connect to the private address after the public one was checked.
  it("refuses a mix of public and private addresses", async () => {
    void downloadPaper("https://paper.example.org/a.pdf").catch(() => undefined);
    dnsAnswers([
      { address: "93.184.216.34", family: 4 },
      { address: "192.168.1.1", family: 4 },
    ]);
    expect((await runLookup()).err).toBeInstanceOf(PaperLinkError);
  });

  // Isolation test: the guard resolves all addresses and hands the socket only the checked public one.
  // It answers in single-address form, or in list form when the caller asked for all addresses.
  // Why: the address checked must be exactly the address used, in the form node's socket code expects.
  it("passes on the checked public address", async () => {
    void downloadPaper("https://paper.example.org/a.pdf").catch(() => undefined);
    dnsAnswers([{ address: "93.184.216.34", family: 4 }]);
    expect(await runLookup()).toEqual({ err: null, address: "93.184.216.34", family: 4 });
    expect(net.dnsLookup.mock.calls[0][1]).toMatchObject({ all: true });
    expect((await runLookup({ all: true })).address).toEqual([{ address: "93.184.216.34", family: 4 }]);
  });

  // Isolation test: the guard passes a DNS resolution error through to the request.
  // Why: an unknown host must fail the request (then mapped to 502), not hang or connect anywhere.
  it("passes DNS errors through", async () => {
    void downloadPaper("https://paper.example.org/a.pdf").catch(() => undefined);
    const notFound = new Error("ENOTFOUND");
    dnsAnswers([], notFound);
    expect((await runLookup()).err).toBe(notFound);
  });
});
