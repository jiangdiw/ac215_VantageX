# UI specification

Design source: the MS1 high-fidelity workspace mock (Published posts with the review panel).
Implementation: `src/frontend/src/app/globals.css` (tokens) and `src/frontend/src/components/ui.tsx` (primitives).

## Principles

1. **Content first.** A restrained black-and-gray interface; the user's posts, evidence and numbers carry the page.
2. **Color has one job.** The spectral gradient marks the product and the agent (`AgentMark`) and nothing else.
   Status colors (success, danger) appear only in small text for outcomes and errors.
3. **Evidence is visible.** Every claim the agent makes links to its sources (posts, snapshots, the user's material).
4. **Honest states.** Illustrative or demo content is labeled as such; loading, empty and error states are always designed.

## Tokens

Defined as CSS variables in `globals.css` and exposed to Tailwind (`bg-surface`, `text-muted`, `border-line`, ...).

| Token | Value | Tailwind | Use |
|---|---|---|---|
| `--vx-bg` | `#09090b` | `bg-bg` | Page background, sidebar |
| `--vx-surface` | `#111113` | `bg-surface` | Cards, panels |
| `--vx-surface-2` | `#18181b` | `bg-surface-2` | Inputs, chips, hover, active nav |
| `--vx-surface-3` | `#202024` | `bg-surface-3` | Avatars, user chat bubble, active tab |
| `--vx-border` | `#232327` | `border-line` | Hairline borders, dividers |
| `--vx-border-strong` | `#34343a` | `border-line-strong` | Hover and focus borders |
| `--vx-text` | `#f4f4f5` | `text-fg` | Primary text |
| `--vx-text-muted` | `#a1a1aa` | `text-muted` | Secondary text, labels |
| `--vx-text-subtle` | `#71717a` | `text-subtle` | Metadata, hints, placeholders |
| `--vx-primary` / `-fg` | `#fafafa` / `#09090b` | `bg-primary text-primary-fg` | Primary button (one per view) |
| `--vx-success` / `--vx-danger` | `#4ade80` / `#f87171` | `text-success` / `text-danger` | Above-usual outcomes / errors |
| `--vx-spectrum` | conic gradient | `AgentMark` only | Product and agent mark |

Dark theme only for now. Post images that are user content (e.g. light screenshots) keep their own colors.

### Typography

Geist Sans (UI), Geist Mono (ids, versions). Two weights in practice: 400 and 500/600 for titles.

| Role | Size / weight | Example |
|---|---|---|
| Page title | 28px / 600, tight tracking | "Published posts" |
| Section title | 16px / 500 | "Profile", "Resonance estimate" |
| Body | 15px / 400, relaxed line height | Post text, agent messages |
| UI text | 14px | Nav, buttons, form fields |
| Metadata | 12–13px, `text-subtle` | Handles, dates, snapshot notes |
| Overline | 11px / 500, uppercase, wide tracking | "EVIDENCE", "NEXT EXPERIMENT" |

Numbers use `tabular-nums`. Sentence case everywhere ("New idea", not "New Idea").

### Spacing, radius, elevation

- 4px grid. Card padding 20px (`p-5`); page gutter 32px desktop, 16px mobile; gaps 12–24px.
- Radius: controls 10px (`rounded-control`), cards 14px (`rounded-card`), pills fully rounded.
- No shadows. Separation comes from surface steps and 1px borders.

## Layout

- **App shell:** 240px sidebar (logo, nav, user menu pinned to the bottom) + main column (max 1400px).
  Below 768px the sidebar collapses to a top bar with icon-only nav.
- **Detail pages with the agent:** main column + 360px review panel on the right (≥1280px); the panel stacks below on smaller screens.
- **Page header:** title, optional badge (e.g. "Demo workspace"), subtitle, one primary action on the right, bottom border.

## Navigation

Overview · Source library · Ideas and drafts · Published · Experiments (lucide icons, 18px, stroke 1.75).
Active item: `bg-surface-2` + `text-fg`; inactive: `text-muted`. The user menu links to Account.

## Components

| Component | Rules |
|---|---|
| Button | `primary` (white) for the one main action per view; `secondary` (surface + border) for others; `ghost` for low emphasis. Heights 32px (`sm`) / 40px (`md`). Never wrap text. Disabled actions get a `title` explaining when they arrive. |
| Card | `bg-surface`, 1px `border-line`, 14px radius, 20px padding. Hover on clickable cards: `border-line-strong`. |
| Badge | Small outlined label for state or scope ("Demo workspace", "Live index"). |
| Chip | Icon + short label for sources and context ("Onboarding screenshot"). |
| Tabs | Pill tabs; active `bg-surface-3`. Use `role="tablist"` / `aria-selected`. |
| Metric | Label (12px subtle) over value (18px, tabular). Groups of 4 in a bordered row; always show the snapshot time. |
| Inputs | 40px height, `bg-surface-2`, label above (13px muted), inline error below in `text-danger`. |
| Agent panel | `AgentMark` + "VantageX" + context chip; user messages right-aligned in `bg-surface-3`; agent messages plain text with the mark; an "Evidence" list of linked sources; composer at the bottom. |
| Empty state | Icon in a circle, one-line title, one-sentence explanation, optional single action. |
| Trending row | "Trending in AI" above the idea box: the trend model's top 3 names as outlined pills (neutral style, no gradient), a tooltip that explains the ranking, "as of <week>" from the API (or a "Demo data" badge). A pill's `title` gives the strongest reason. Click = fill the idea box with "Write a post about <name>", set Top 3, and run Search live on Bluesky. Hidden when the trend API is unreachable. |
| Search buttons | Below the idea box, two `secondary` buttons: "Search among researchers" (researcher posts, with % match and the engagement baseline) and "Search live on Bluesky" (public Bluesky posts, no score). Both need at least 3 characters. Only the button that was clicked shows a spinner. The Top 3 / 5 / 10 selector applies to both. Draft stays `primary` and always uses researcher posts as context, whichever results are on screen. |
| Post card | Two variants. `peer` (researcher post): shows % match and "× author's usual", with the masked handle and no link to the original post (see Content rules). `live` (Bluesky post): no % match and no baseline; shows the handle, date, text, counts and a "View on Bluesky" link. |
| Result badge | "Live index" for researcher results, "Bluesky search" for live results, "Demo data" for demo results. |

## States

- **Loading:** inline spinner in the triggering button; skeleton blocks (`bg-surface-3`) for streamed sections; keep previous results dimmed while refreshing. With two search buttons, only the one that was clicked shows a spinner.
- **Empty:** explain what will appear and how to get there.
- **Empty search results:** researcher search shows "No similar posts found."; live search shows "No posts on Bluesky match this search."
- **Error:** a bordered card with `text-danger`, plain-language message, no stack traces.
- **Live search errors:** use the same card and plain language, for example "Live Bluesky search is unavailable right now." Status codes and server messages are not shown.
- **Demo / illustrative:** label demo data ("Demo data", "Illustrative post and metrics") wherever it is shown.

## Content rules

- Engagement is shown relative to the author's usual (e.g. "1.8× author's usual"), never as a bare "viral" score.
- Retrieved peer posts are visible only to signed-in users. Public pages must not show full scraped post text:
  use the post id with a link to X (or the official X embed) instead (see the team's data terms position).
- Retrieved researcher posts (the peer index) never identify their author: handles (also of quoted posts) are masked to their first
  and last character (`s***r`), display names are not shown, draft rationales mask every @mention, and there
  is no link to the original post. Post text and media are shown. Done server-side in
  `src/frontend/src/lib/anonymize.ts`.
- Live Bluesky search results (Search live on Bluesky, and clicking a trending name) are public posts from any account.
  They show the handle and a link to the original post, as on Bluesky, and they are never used as draft references.
  Checked on 2026-11-28: the Bluesky Terms of Service (last updated 2025-08-14) contain no restriction on displaying other
  users' posts or linking to them. Not yet reviewed: the Community Guidelines and the Copyright Policy.
- Trend suggestions are a ranking, not a prediction: say "Trending in AI", never "will be hot"; always show the week the scores describe.
- Dates as `YYYY-MM-DD` in data views, `Mon D` in feeds. Large numbers with thousands separators.

## Accessibility

- Text contrast ≥ 4.5:1 on its surface (`text-subtle` only for non-essential metadata).
- Visible focus ring (`:focus-visible`, 2px). All icon-only buttons have `aria-label`.
- Forms: every input has a `<label>`; errors use `role="alert"`.
- The spectral mark is decorative (`aria-hidden`).
