/** Browser end-to-end tests of the Ideas page: trends from the trend API and drafts from the ML API. */
import { expect, test } from "@playwright/test";

import { draftIdea, signUp } from "./helpers";

// System test: the Ideas page shows the trend model's top names from the running trend API, and clicking one starts a
// post about it.
// Why: this is the product's main entry point (tests/e2e/fixtures/trends.json -> trend API -> /api/trends -> page);
// each piece is tested alone, but only a browser run shows the row actually renders and reacts to a click.
test("trending names come from the trend API and start a post", async ({ page }) => {
  await signUp(page, "trends", "/ideas");
  const row = page.getByRole("region", { name: "Trending in AI" });
  for (const name of ["SparseRL", "TabZoo", "WMT26"]) {
    await expect(row.getByRole("button", { name })).toBeVisible();
  }
  await expect(row.getByText("as of 2026-11-23")).toBeVisible();

  await row.getByRole("button", { name: "SparseRL" }).click();
  await expect(page.getByLabel("Your idea or draft")).toHaveValue("Write a post about SparseRL");
});

// System test: a signed-in user types an idea, gets three drafts and similar researcher posts, and finds the run in
// their history after reloading the page.
// Why: the core user flow; it goes browser -> Next.js route -> ML API -> Chroma (posts loaded by the real ingest job)
// and stores the run in Postgres, so a break anywhere in the chain fails this test.
test("an idea becomes three drafts that are saved in the history", async ({ page }) => {
  await signUp(page, "draft", "/ideas");
  const idea = "We evaluated LLM judges on eight benchmarks and found low agreement with human raters";
  await draftIdea(page, idea);

  await expect(page.getByRole("button", { name: "Copy draft" })).toHaveCount(3);
  await expect(page.getByText(/View on Bluesky|similar|posts like/i).first()).toBeVisible();

  await page.reload();
  await expect(page.getByText(idea.slice(0, 40)).first()).toBeVisible();
});
