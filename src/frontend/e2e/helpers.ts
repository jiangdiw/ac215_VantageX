/** Shared steps for the browser end-to-end specs. */
import { expect, type Page, type Response } from "@playwright/test";

/** Test-only password for the throwaway accounts the specs create in the temporary E2E database. */
export const PASSWORD = "e2e-password-not-real";

/** A fresh, unique email for one test run, so every test starts with an empty workspace. */
export function uniqueEmail(tag: string): string {
  return `e2e-${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.test`;
}

/** Waits for the next answer from Better Auth's sign-in or sign-up endpoint. */
function authAnswer(page: Page): Promise<Response> {
  return page.waitForResponse((r) => /\/api\/auth\/sign-(in|up)\//.test(r.url()));
}

/**
 * Fills the email sign-in / sign-up form with `fill`, clicks `button` and returns Better Auth's answer.
 *
 * The form is a React form action, which clears its fields after every submit, so `fill` runs before each attempt.
 * Better Auth rate-limits these endpoints per address (a few attempts per 10 seconds), and every test runs from
 * 127.0.0.1. When the answer is 429, this waits the X-Retry-After seconds the server asks for, fills the form again
 * and resubmits, as a person would. The app's rate limit stays on: the tests run the production configuration.
 */
export async function submitAuthForm(page: Page, button: string, fill: () => Promise<void>): Promise<Response> {
  for (let attempt = 1; attempt <= 4; attempt++) {
    await fill();
    const answer = authAnswer(page);
    await page.getByRole("button", { name: button }).click();
    const res = await answer;
    if (res.status() !== 429) return res;
    const wait = Number(res.headers()["x-retry-after"] ?? "10");
    await page.waitForTimeout((Number.isFinite(wait) ? wait : 10) * 1000 + 500);
  }
  throw new Error(`still rate-limited after 4 attempts at "${button}"`);
}

/**
 * Creates an account through the sign-in page, as a new user would, and waits until the app has opened `next`.
 * Returns the email so the test can sign in again later.
 */
export async function signUp(page: Page, tag: string, next = "/ideas"): Promise<string> {
  const email = uniqueEmail(tag);
  await page.goto(`/signin?next=${encodeURIComponent(next)}`);
  await page.getByRole("tab", { name: "Create account" }).click();
  const res = await submitAuthForm(page, "Create account", async () => {
    await page.getByLabel("Name").fill("E2E Researcher");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(PASSWORD);
  });
  expect(res.status()).toBe(200);
  await page.waitForURL(`**${next}`);
  return email;
}

/** Fills the sign-in form (on /signin) with `email` and `password` and submits it; returns Better Auth's answer. */
export async function signIn(page: Page, email: string, password: string): Promise<Response> {
  return submitAuthForm(page, "Sign in with email", async () => {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
  });
}

/**
 * Submits the sign-in form `times` times in a row with the given (wrong) credentials, refilling it each time, and
 * returns every HTTP status Better Auth answered, without waiting out a 429. Used to check the rate limit itself.
 */
export async function hammerSignIn(page: Page, email: string, password: string, times: number): Promise<number[]> {
  const statuses: number[] = [];
  for (let i = 0; i < times; i++) {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    const answer = authAnswer(page);
    await page.getByRole("button", { name: "Sign in with email" }).click();
    statuses.push((await answer).status());
  }
  return statuses;
}

/** Types an idea into the Ideas page and asks for drafts; waits until the drafts from the (mock) drafter are shown. */
export async function draftIdea(page: Page, idea: string): Promise<void> {
  await page.getByLabel("Your idea or draft").fill(idea);
  await page.getByRole("button", { name: /Draft 3 posts/ }).click();
  await expect(page.getByText("Mock generator")).toBeVisible();
}
