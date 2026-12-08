# MS2 — Data pipeline (RAG-ready ingestion + Chroma)

Part of [VantageX](../../README.md). Commands run from the repo root; paths below are relative to the repo root.

Containerized pipeline: raw X posts → clean → engagement label → chunk → embed → ChromaDB, then a retrieval example (query → similar posts + knn feature).

## Architecture

![VantageX tech structure](architecture.png)

Editable source: [`architecture.svg`](architecture.svg).

How to read it:

- **Green** boxes are scaffolded in this repo (ingest, ChromaDB, retrieve).
- **Yellow** boxes are still to do for MS2 (Apify crawl, GCS + DVC, frontend, backend with demo mode).
- **Grey dashed** boxes come in later milestones (ranker training, validation gate, scoring API; personal materials became text stored in Postgres in MS4).

What this repo runs today:

```
data/sample/sample_posts.jsonl   (synthetic sample; real data comes from the Apify crawl)
        |
   [ingest container]   clean -> label y -> chunk -> embed (Qwen3-Embedding-0.6B) -> upsert
        v
   [chroma container]   vector DB with a persistent volume
        ^
   [retrieve container] embed query -> top-k similar posts + knn(x) -> outputs/retrieval_example.md
```

## Requirements

Docker Desktop (with Compose v2) and `make`. Optional: `uv` for `make lock`.

## Run (one command)

```bash
cp .env.example .env     # optional; defaults work
make run                 # builds, starts Chroma, ingests sample data, prints the retrieval example
```

- First run downloads Qwen3-Embedding-0.6B (~1.2 GB, cached in the `hf_cache` volume).
- Fast smoke test without the big model: `EMBED_MODEL=stub make run`.
- `make down` stops everything; `make clean` also deletes the Chroma data volume.
- Outputs land in `outputs/`: `ingest_report.json` (counts, data version, file SHA-256) and `retrieval_example.md`.

## Before the first run

```bash
make lock    # creates uv.lock in src/ingest and src/retrieve; commit both
```

Keep the `chromadb` version in `src/*/pyproject.toml` and `CHROMA_VERSION` in `.env` the same (client and server must match).

## Tests (no Docker needed)

```bash
make test
```

## Layout

| Path                            | What                                                                                                       |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `src/ingest/`                 | Dockerfile, `pyproject.toml`, `pipeline.py` (clean/label/chunk), `embedder.py`, `ingest.py`         |
| `src/retrieve/`               | Dockerfile, `pyproject.toml`, `embedder.py` (copy; `make sync-embedder`), `knn.py`, `retrieve.py` |
| `data/`                       | sample data, `DATA_VERSION.md` (which data version each container uses)                                   |
| `docs/ms2/`                   | this page and the architecture diagram (`architecture.png`, `architecture.svg`)                        |
| `scripts/make_sample_data.py` | regenerates the synthetic sample                                                                           |
| `tests/`                      | unit tests for cleaning, labeling, chunking, embedder, knn                                                 |

## Data schema (one JSON object per line)

`id, author, author_followers, created_at (ISO), text, lang, likes, reposts, replies, quotes, has_media, is_quote, is_retweet, is_reply`

Label: `y = log(1+E) − median over the author's previous 30 days of log(1+E)`, `E = likes + reposts + replies + quotes`; left out when the author has fewer than 3 earlier posts.

## Still to do for MS2

DVC for real crawl snapshots, Apify crawl container, app skeleton (UI + backend), demo mode with cached drafts, screenshots/logs, slides.
