/** Browser end-to-end tests of signing up and signing in (real Chromium, real database, real rate limit). */
import { expect, test } from "@playwright/test";

import { hammerSignIn, PASSWORD, signIn, signUp } from "./helpers";

// System test: an anonymous visitor who opens /ideas is sent to the sign-in page, which remembers where they wanted to go.
// Why: workspace pages must never render without a session; the `next` parameter brings the user back after signing in.
test("anonymous visitors are redirected to sign-in", async ({ page }) => {
  await page.goto("/ideas");
  await expect(page).toHaveURL(/\/signin\?next=%2Fideas/);
  await expect(page.getByRole("button", { name: "Sign in with email" })).toBeVisible();
});

// System test: a new user creates an account, lands in the workspace, and can sign in again later with the same password.
// Why: this is the first thing every user does; it exercises the sign-in page, Better Auth, the session cookie, the
// proxy redirect and the user and account tables in Postgres together.
test("a new user signs up, then signs in again", async ({ page, context }) => {
  const email = await signUp(page, "account", "/ideas");
  await expect(page.getByLabel("Your idea or draft")).toBeVisible();

  await context.clearCookies();
  await page.goto("/signin");
  expect((await signIn(page, email, PASSWORD)).status()).toBe(200);
  await page.waitForURL("**/overview");
});

// System test: signing in with a wrong password shows an error and keeps the user on the sign-in page.
// Why: a failed sign-in must be visible to the user and must not create a session.
test("a wrong password is refused", async ({ page, context }) => {
  const email = await signUp(page, "badpw", "/ideas");
  await context.clearCookies();
  await page.goto("/signin");
  expect((await signIn(page, email, "not-the-right-password")).status()).toBe(401);
  await expect(page.getByRole("alert").filter({ hasText: /./ })).toBeVisible();
  await expect(page).toHaveURL(/\/signin/);
  await page.goto("/ideas");
  await expect(page).toHaveURL(/\/signin/);
});

// System test: repeated sign-in attempts from one address are answered with 429 "Too many requests" by the rate limit.
// Why: brute-force protection for passwords; only a test against the running server shows the limit is really on.
test("repeated sign-in attempts are rate-limited", async ({ page }) => {
  await page.goto("/signin");
  const statuses = await hammerSignIn(page, "nobody@example.test", "wrong-password-123", 6);
  expect(statuses).toContain(429);
  await expect(page.getByRole("alert").filter({ hasText: /too many requests/i })).toBeVisible();
});
