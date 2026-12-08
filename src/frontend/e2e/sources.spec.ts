/** Browser end-to-end tests of the Source library and its use in drafts. */
import { expect, type Page, test } from "@playwright/test";

import { draftIdea, signUp } from "./helpers";

const NOTE = "We ran 8 benchmarks. LLM judges disagreed with human raters on 3 of 8 tasks.";

/** Adds a pasted note to the Source library with the given title and permission ("Publishable" or "Internal"). */
async function addNote(page: Page, title: string, permission: "Publishable" | "Internal"): Promise<void> {
  await page.goto("/library");
  await page.getByRole("button", { name: /Add (your first )?source/ }).first().click();
  await page.getByText("Write a note", { exact: true }).click();
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Note").fill(NOTE);
  await page.getByText(permission, { exact: true }).first().click();
  await page.getByRole("button", { name: /Add to library/ }).click();
  await expect(page.getByText(title).first()).toBeVisible();
}

// System test: a note added in the Source library is used by the next draft, which shows "Facts from <note title>".
// Why: grounding drafts in the author's own sources is the Source library's purpose; it needs the library page,
// the material table in Postgres, the drafts route and the ML API to work together.
test("a publishable note grounds the next draft", async ({ page }) => {
  await signUp(page, "sources", "/ideas");
  await addNote(page, "E2E lab notes", "Publishable");

  await page.goto("/ideas");
  await draftIdea(page, "LLM judges disagree with human raters on our benchmarks");
  await expect(page.getByText("Facts from").first()).toBeVisible();
  await expect(page.getByText("E2E lab notes").first()).toBeVisible();
});

// System test: a note marked Internal is kept in the library but never cited by a draft.
// Why: internal sources must never reach the drafting model (privacy rule); only an end-to-end run shows that
// nothing between the page and the ML API leaks them.
test("an internal note is never cited", async ({ page }) => {
  await signUp(page, "internal", "/ideas");
  await addNote(page, "E2E private notes", "Internal");

  await page.goto("/ideas");
  await draftIdea(page, "LLM judges disagree with human raters on our benchmarks");
  await expect(page.getByText("Facts from")).toHaveCount(0);
});
