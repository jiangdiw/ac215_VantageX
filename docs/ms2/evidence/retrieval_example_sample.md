# Retrieval example

- **Query:** `LLM-as-judge reliability`
- **Embedding model:** `Qwen/Qwen3-Embedding-0.6B`  |  **top-k:** 5
- **knn window:** 30 days before 2026-10-01T00:00:00+00:00

## Retrieved context

| rank | similarity | author | date | y | text |
|---|---|---|---|---|---|
| 1 | 0.833 | sample_researcher_a | 2026-09-12 | +0.57 | We measured LLM-as-judge reliability: judges disagreed with humans on 3 of 8 tasks. Chart below. (week 12 not… |
| 2 | 0.832 | sample_researcher_d | 2026-08-29 | +1.33 | We measured LLM-as-judge reliability: judges disagreed with humans on 3 of 8 tasks. Chart below. (week 6 note… |
| 3 | 0.786 | sample_researcher_c | 2026-09-12 | +0.69 | 5 lessons from our latest work on LLM-as-judge reliability (thread). (week 12 notes from lab C) |
| 4 | 0.784 | sample_researcher_b | 2026-08-28 | +1.09 | 5 lessons from our latest work on LLM-as-judge reliability (thread). (week 6 notes from lab B) |
| 5 | 0.781 | sample_researcher_d | 2026-09-12 | -0.11 | Hot take: most people misunderstand LLM-as-judge reliability. Stop treating it as solved. (week 12 notes from… |

## knn(x) feature

Similarity-weighted mean y of similar recent posts: **+0.379 (from 20 similar posts)**
