# MS2 — Data pipeline (RAG-ready ingestion + Chroma)

Part of [VantageX](../../README.md). Commands run from the repo root; paths below are relative to the repo root.

Containerized pipeline: raw X posts → clean → engagement label → chunk → embed → ChromaDB, then a retrieval example (query → similar posts + knn feature).

## MS2 deliverables

| Deliverable | Where |
|---|---|
| **1. Virtual environment setup** | |
| Screenshot of running instances | [`screenshots/`](screenshots/README.md): VM, VM containers, Cloud Run (01–03); local run (04–09) |
| **2. End-to-end containerized pipeline** | |
| Dockerfiles + build instructions | `src/{ingest,retrieve,crawl,api,frontend}/Dockerfile`; [Run](#run-one-command) below |
| `pyproject.toml` (uv) per container | `src/{ingest,retrieve,crawl,api}/pyproject.toml` + `uv.lock` |
| Scripts / `docker-compose.yml` | [`docker-compose.yml`](../../docker-compose.yml), [`Makefile`](../../Makefile) |
| Pipeline docs and exact run instructions | This page: [Run](#run-one-command), [Tests](#tests-no-docker-needed), [Crawl container](#crawl-container) |
| End-to-end evidence (logs + input → output) | [`evidence/`](evidence/README.md) |
| **3. Teams using LLMs** | |
| RAG pipeline: chunking, vectorization, DB | `src/ingest/pipeline.py` (chunk), `src/ingest/embedder.py` (embed), `src/ingest/ingest.py` (Chroma) |
| Pipeline design and usage | [Architecture](#architecture) below; RAG design in [`../infrastructure.md`](../infrastructure.md) |
| Logs with sample data | [`evidence/make_run.log`](evidence/make_run.log), [`evidence/ingest.log`](evidence/ingest.log) |
| End-to-end retrieval example | [`evidence/retrieval_example_sample.md`](evidence/retrieval_example_sample.md); screenshots [08](screenshots/08_local_retrieve.png)–[09](screenshots/09_local_retrieval_output.png) |
| **5. Application mock-up** | |
| Mock-up + working app skeleton | `src/frontend/` (live on Cloud Run); screenshots [10](screenshots/10_app_overview.png) and [11](screenshots/11_app_ideas.png) |

## Architecture

![VantageX tech structure](architecture.png)

Editable source: [`architecture.svg`](architecture.svg).

How to read it: the diagram was drawn early in MS2. Its green and yellow boxes (ingest, ChromaDB, retrieve, crawl, GCS + DVC, frontend, backend with demo mode) are all built now; see [Status](#status) below. Grey dashed boxes come in later milestones. Personal materials were moved forward and are built too (`src/api`).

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
| `docs/ms2/evidence/`          | logs and output artifacts from one end-to-end run (`make run`)                                             |
| `docs/ms2/screenshots/`       | screenshots of the running instances (cloud and local)                                                     |
| `src/crawl/`                  | Dockerfile, `pyproject.toml`, Apify runner, `post.v1` schema, snapshot crawl CLI                           |
| `scripts/make_sample_data.py` | regenerates the synthetic sample                                                                           |
| `tests/`                      | unit tests for cleaning, labeling, chunking, embedder, knn                                                 |

## Data schema (one JSON object per line)

`id, author, author_followers, created_at (ISO), text, lang, likes, reposts, replies, quotes, has_media, is_quote, is_retweet, is_reply`

Label: `y = log(1+E) − median over the author's previous 30 days of log(1+E)`, `E = likes + reposts + replies + quotes`; left out when the author has fewer than 3 earlier posts.

## Crawl container

Not part of `make run`, because it needs an Apify token and costs money:

```bash
docker compose run --rm crawl backfill --accounts /data/accounts/<list>.txt \
  --since YYYY-MM-DD --until YYYY-MM-DD --snapshot <name>
```

Per the staff guidance of October 19, no further X collection is planned. The next data source is Bluesky, through a new adapter in `src/crawl/adapters/`.

## Evidence

- End-to-end run (logs + sample input → output artifacts): [`evidence/`](evidence/README.md)
- Screenshots of running instances: [`screenshots/`](screenshots/README.md)

## Status

| MS2 item | Status |
|---|---|
| Containerized pipeline (crawl, ingest, retrieve, Chroma), one command `make run` | Done |
| `pyproject.toml` + `uv.lock` per Python container | Done |
| Data versioning (DVC + GCS, `data/DATA_VERSION.md`) | Done |
| RAG: chunking, embedding, vector DB, retrieval example | Done |
| App skeleton (Next.js on Cloud Run, ML API on VM `vantagex-ml`) | Done; see [`../infrastructure.md`](../infrastructure.md) |
| Logs and sample input → output | Done ([`evidence/`](evidence/README.md)) |
| Screenshots of running instances (cloud + local, step by step) | Done ([`screenshots/`](screenshots/README.md)) |
