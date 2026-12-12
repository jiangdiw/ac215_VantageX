# Account annotations (`account.v1`)

Account-level labels we infer ourselves: research subfield, role and affiliation. X does not return these.
They are stored separately from posts so they can be revised without re-crawling, and joined to posts by author id or handle.

> **Note.** Written for the first (X-era) record format `account.v1`. The crawler now writes `account.v2` for Bluesky accounts
> (`AccountRecordV2` in [src/crawl/bluesky.py](../src/crawl/bluesky.py), JSON Schema `src/crawl/schemas/account.v2.schema.json`); the
> annotation vocabularies below (subfield, role, affiliation) are still the ones used. Field names in the table are from `account.v1`.

- Schema (v1, historical): `AccountRecord`; current: see the note above.
- Data: `data/accounts/<list>.accounts.jsonl`, one record per account in `data/accounts/<list>.txt` (in git; no post text, no bios).
- Join: `schema.account_fields(row, load_accounts(path))` adds `author_subfield`, `author_role` and `author_affiliation` to a `posts_flat.jsonl` row.

## Record

| Field | Meaning |
|---|---|
| `handle`, `user_id` | X handle; numeric user id (stable across renames; filled from crawled posts when known) |
| `lists` | Account lists the account belongs to, e.g. `["pilot_v1"]` |
| `annotations.subfield` / `subfield_source` | Main research area (values below) / `bio`, `seed_list`, `manual` or `none` |
| `annotations.role` / `role_source` | Position (values below) / `bio`, `manual` or `none` |
| `annotations.affiliation` | Organisation(s) as stated in the bio, free text; `A / B` for several, `(prev X)` for past ones; empty if the bio names none |
| `annotations.method`, `annotator`, `annotated_at`, `notes` | How, by whom and when the labels were produced; short free-text remarks |
| `screening.*` | Metrics used to admit the account: window, followers, original posts in the window (capped), English share, quote share, pass flags |

## `subfield` values

| Value | Covers |
|---|---|
| `llm_nlp` | Language models and NLP: pretraining, post-training, evaluation, agents, code models |
| `alignment_interp_safety` | Alignment, mechanistic interpretability, AI safety and security, robustness, privacy attacks |
| `rl` | Reinforcement learning, sequential decision making, open-endedness |
| `robotics` | Robot learning, embodied AI, manipulation, locomotion |
| `vision_generative` | Computer vision, image/video generation, vision-language |
| `theory_optimization` | Learning theory, optimization, statistics and probability for ML |
| `ml_systems_efficiency` | Training and inference systems, kernels, distributed training, quantization, efficiency |
| `ml_for_science` | ML applied to biology, chemistry, physics, medicine |
| `general_ml` | Broad ML research with no single dominant area |
| `ai_ethics_society` | Fairness, policy, societal impact of AI |
| `unclear` | Neither the bio nor another source names an area |

## `role` values

| Value | Covers |
|---|---|
| `professor` | Faculty: assistant, associate or full professor ("prof") |
| `academic_other` | Academic position with unclear rank (lecturer, research faculty, "at <university>") |
| `postdoc` | Postdoctoral researcher |
| `phd_student` | PhD student or candidate |
| `undergraduate` | Undergraduate student |
| `industry_researcher` | Research scientist or research engineer at a company or industry lab |
| `industry_engineer` | Non-research engineering role in industry |
| `researcher_nonprofit` | Researcher at a nonprofit or independent research organisation |
| `researcher_other` | Says "researcher" but the sector is unclear |
| `founder_exec` | Founder, CEO, CTO or executive as the main identity |
| `other` | Anything else |
| `unclear` | The bio does not say |

## How `pilot_v1` was annotated (2026-10-12)

- `method = llm_bio_reading`, `annotator = claude-subagent`: an LLM agent read each account's display name, bio and location
  and assigned `role`, `subfield` and `affiliation` from the bio only.
- When the bio named no area, `subfield` falls back to the area written in the agent's seed list (prior knowledge, not the bio);
  those rows have `subfield_source = seed_list`. In `pilot_v1` all 30 subfields come from the bio.
- Screening window 2026-09-12 to 2026-10-11, at most 20 original posts read per account.
- These are model judgments. Spot-check them before using them as features or for stratified evaluation; corrections go in with
  `role_source` / `subfield_source = manual`.

## Changing annotations

Edit `data/accounts/<list>.accounts.jsonl`, keep the values inside the vocabularies above (the schema rejects others), set the
`*_source` to `manual` and update `annotator` / `annotated_at`, then run `make test-crawl` (it validates every file against its
handle list). Adding a new value to a vocabulary is a schema change: update `src/crawl/bluesky.py`, regenerate the JSON Schema and this page.
