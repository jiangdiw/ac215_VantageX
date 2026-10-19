# MS2 evidence: end-to-end run

Logs and output artifacts from one local run of `make run` (2026-10-19, commit `db6e3d1`, Docker 29.5.3), with the real embedding model `Qwen/Qwen3-Embedding-0.6B`.

## Input → output

| | File | What it shows |
|---|---|---|
| Input | [`data/sample/sample_posts.jsonl`](../../../data/sample/sample_posts.jsonl) | 60 synthetic posts in the canonical flat schema (no scraped text) |
| Log | [`make_run.log`](make_run.log) | Full `make run`: image builds, Chroma start, ingest, retrieval; ends with `exit 0` |
| Log | [`ingest.log`](ingest.log) | Ingest container: cleaning stats, chunking, labels, embedding, upsert |
| Containers | [`compose_ps.txt`](compose_ps.txt) | `docker compose ps -a` after the run: Chroma up, ingest exited 0 |
| Output | [`ingest_report.json`](ingest_report.json) | Counts, data version, input SHA-256, embedding model, collection size |
| Output | [`retrieval_example_sample.md`](retrieval_example_sample.md) | Query → top-5 similar posts + knn(x) feature |

## What happened in the run

1. **Clean:** 60 posts in → 56 kept (dropped 1 retweet, 1 reply, 1 non-English and 1 duplicate).
2. **Label:** 44 of the 56 posts have a label y; the rest have fewer than 3 earlier posts from the same author in the previous 30 days.
3. **Chunk + embed:** 56 chunks (one per post), embedded with Qwen3-Embedding-0.6B.
4. **Index:** 56 vectors upserted into Chroma collection `peer_posts__qwen_qwen3_embedding_0_6b`.
5. **Retrieve:** query `LLM-as-judge reliability` → top-5 posts (similarity 0.78–0.83) and knn(x) = +0.379 from 20 similar labeled posts.

## Reproduce

```bash
cp .env.example .env
make run                  # writes outputs/ingest_report.json and outputs/retrieval_example.md
docker compose logs ingest
```

All data in this run is synthetic (`"synthetic": true` on every input row); no X data appears in these logs or outputs.
