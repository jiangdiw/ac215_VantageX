import { describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  auth: { name: "auth-instance" },
  get: vi.fn(async () => new Response("get")),
  post: vi.fn(async () => new Response("post")),
  toNextJsHandler: vi.fn(),
}));
mocks.toNextJsHandler.mockImplementation(() => ({ GET: mocks.get, POST: mocks.post }));
vi.mock("@/lib/auth", () => ({ getAuth: async () => mocks.auth }));
vi.mock("better-auth/next-js", () => ({ toNextJsHandler: mocks.toNextJsHandler }));

const { GET, POST } = await import("./route");

// /api/auth/[...all]: hands every Better Auth endpoint to the library's handler. Isolation test (Better Auth faked).
describe("/api/auth/[...all]", () => {
  // Isolation test: GET and POST forward the request to Better Auth's handler built from the shared auth instance.
  // Why: sign-in, OAuth callbacks and sessions must all go through the one configured auth instance.
  it("forwards requests to Better Auth", async () => {
    const getReq = new Request("http://localhost/api/auth/session");
    const postReq = new Request("http://localhost/api/auth/sign-in/email", { method: "POST" });
    expect(await (await GET(getReq)).text()).toBe("get");
    expect(await (await POST(postReq)).text()).toBe("post");
    expect(mocks.toNextJsHandler).toHaveBeenCalledWith(mocks.auth);
    expect(mocks.get).toHaveBeenCalledWith(getReq);
    expect(mocks.post).toHaveBeenCalledWith(postReq);
  });
});
