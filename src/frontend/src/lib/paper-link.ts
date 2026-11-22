import "server-only";

import { lookup as dnsLookup } from "node:dns";
import { request } from "node:https";
import { isIP } from "node:net";

import { MAX_UPLOAD_BYTES } from "./materials-contract";

/** A link that cannot be turned into a PDF. The message is safe to show to the user. */
export class PaperLinkError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const TIMEOUT_MS = 30_000;
const MAX_REDIRECTS = 3;

export type PaperDownload = { bytes: Buffer; fileName: string };

/** One HTTP response as the downloader needs it; tests replace the network with this shape. */
export type RawResponse = {
  status: number;
  headers: Record<string, string | undefined>;
  body: AsyncIterable<Buffer | Uint8Array>;
  /** Releases the connection when the body is not read to the end. */
  close?: () => void;
};
export type Get = (url: URL) => Promise<RawResponse>;

/** True for addresses on the public internet; false for loopback, private, link-local, metadata and reserved ranges. */
export function isPublicAddress(address: string): boolean {
  const kind = isIP(address);
  if (kind === 4) {
    const [a, b] = address.split(".").map(Number);
    if (a === 0 || a === 10 || a === 127) return false;
    if (a === 100 && b >= 64 && b <= 127) return false; // carrier-grade NAT
    if (a === 169 && b === 254) return false; // link-local, cloud metadata (169.254.169.254)
    if (a === 172 && b >= 16 && b <= 31) return false;
    if (a === 192 && b === 168) return false;
    if (a === 192 && b === 0) return false;
    if (a === 198 && (b === 18 || b === 19)) return false;
    if (a >= 224) return false; // multicast and reserved
    return true;
  }
  if (kind === 6) {
    const a = address.toLowerCase();
    if (a === "::" || a === "::1") return false;
    const mapped = a.match(/^::ffff:(\d+\.\d+\.\d+\.\d+)$/);
    if (mapped) return isPublicAddress(mapped[1]);
    if (/^f[cd]/.test(a)) return false; // unique local fc00::/7
    if (/^fe[89ab]/.test(a)) return false; // link-local fe80::/10
    if (a.startsWith("ff")) return false; // multicast
    return true;
  }
  return false;
}

/**
 * Checks a pasted link and rewrites known paper pages to their PDF: arxiv.org/abs/ID -> arxiv.org/pdf/ID,
 * openreview.net/forum?id=ID -> openreview.net/pdf?id=ID. Only plain https links on the default port are
 * accepted, never raw IP addresses or links with a user name or password.
 */
export function normalizePaperUrl(raw: string): URL {
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    throw new PaperLinkError(400, "That doesn't look like a link. Paste a full https:// address.");
  }
  if (url.protocol !== "https:") throw new PaperLinkError(400, "Only https links are supported.");
  if (url.username || url.password) throw new PaperLinkError(400, "Links with a user name or password are not supported.");
  if (url.port && url.port !== "443") throw new PaperLinkError(400, "Links with a custom port are not supported.");
  const host = url.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  if (isIP(host) || host === "localhost" || !host.includes(".")) {
    throw new PaperLinkError(400, "Use the paper's web address, not an IP address or a local name.");
  }
  url.hash = "";

  const isArxiv = host === "arxiv.org" || host === "www.arxiv.org";
  const arxiv = url.pathname.match(/^\/(?:abs|pdf|html)\/(.+?)(?:\.pdf)?\/?$/);
  if (isArxiv && arxiv) return new URL(`https://arxiv.org/pdf/${arxiv[1]}`);
  if ((host === "openreview.net" || host === "www.openreview.net") && /^\/(forum|pdf)$/.test(url.pathname)) {
    const id = url.searchParams.get("id");
    if (id) return new URL(`https://openreview.net/pdf?${new URLSearchParams({ id })}`);
  }
  return url;
}

/** File name for the indexed source, taken from the link ("2401.01234.pdf"). */
export function fileNameFor(url: URL): string {
  const last = decodeURIComponent(url.pathname.split("/").filter(Boolean).pop() ?? "");
  const base = (url.searchParams.get("id") || last || url.hostname)
    .replace(/[^\w.-]+/g, "-")
    .replace(/\.pdf$/i, "")
    .slice(0, 80);
  return `${base || "paper"}.pdf`;
}

/** Default network access: node:https with a DNS lookup that refuses non-public addresses (also blocks DNS rebinding). */
const httpsGet: Get = (url) =>
  new Promise((resolve, reject) => {
    const req = request(
      url,
      {
        method: "GET",
        timeout: TIMEOUT_MS,
        headers: { accept: "application/pdf", "user-agent": "VantageX-source-fetch/1.0" },
        lookup: (hostname, options, callback) => {
          dnsLookup(hostname, { ...options, all: true }, (err, addresses) => {
            if (err) return callback(err, "", 4);
            const list = Array.isArray(addresses) ? addresses : [];
            const ok = list.find((a) => isPublicAddress(a.address));
            if (!ok || list.some((a) => !isPublicAddress(a.address))) {
              return callback(new PaperLinkError(400, "That address is not on the public internet."), "", 4);
            }
            if (options.all) return callback(null, [ok] as never, undefined as never);
            callback(null, ok.address, ok.family);
          });
        },
      },
      (res) => {
        const headers: Record<string, string | undefined> = {};
        for (const [k, v] of Object.entries(res.headers)) headers[k] = Array.isArray(v) ? v[0] : v;
        resolve({ status: res.statusCode ?? 0, headers, body: res, close: () => res.destroy() });
      },
    );
    req.on("timeout", () => req.destroy(new PaperLinkError(504, "The site took too long to answer.")));
    req.on("error", (err) =>
      reject(err instanceof PaperLinkError ? err : new PaperLinkError(502, `Could not reach that site: ${err.message}`)),
    );
    req.end();
  });

/**
 * Downloads the PDF behind a pasted link. Follows at most 3 redirects, re-checking every hop; refuses
 * non-PDF answers and anything over 20 MB.
 */
export async function downloadPaper(raw: string, get: Get = httpsGet): Promise<PaperDownload> {
  let url = normalizePaperUrl(raw);
  for (let hop = 0; ; hop++) {
    const res = await get(url);
    try {
      if (res.status >= 300 && res.status < 400 && res.headers.location) {
        if (hop >= MAX_REDIRECTS) throw new PaperLinkError(502, "The link redirects too many times.");
        try {
          url = normalizePaperUrl(new URL(res.headers.location, url).toString());
        } catch (err) {
          if (err instanceof PaperLinkError) throw new PaperLinkError(400, "The link redirects somewhere that is not allowed.");
          throw err;
        }
        continue;
      }
      if (res.status === 404 || res.status === 410) throw new PaperLinkError(404, "That link was not found (404).");
      if (res.status === 401 || res.status === 403) {
        throw new PaperLinkError(403, "That site needs a login or blocks automatic downloads. Download the PDF and upload it instead.");
      }
      if (res.status < 200 || res.status >= 300) throw new PaperLinkError(502, `The site answered with an error (${res.status}).`);

      const declared = Number(res.headers["content-length"] ?? 0);
      if (declared > MAX_UPLOAD_BYTES) throw new PaperLinkError(413, "That PDF is larger than 20 MB.");
      const chunks: Buffer[] = [];
      let total = 0;
      for await (const chunk of res.body) {
        total += chunk.length;
        if (total > MAX_UPLOAD_BYTES) throw new PaperLinkError(413, "That PDF is larger than 20 MB.");
        chunks.push(Buffer.from(chunk));
      }
      const bytes = Buffer.concat(chunks);
      if (bytes.subarray(0, 5).toString("latin1") !== "%PDF-") {
        throw new PaperLinkError(415, "That link doesn't point to a PDF. Paste the paper's PDF link (arXiv and OpenReview pages work too).");
      }
      return { bytes, fileName: fileNameFor(url) };
    } finally {
      res.close?.();
    }
  }
}
