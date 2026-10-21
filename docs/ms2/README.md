# MS2 — Data pipeline (RAG-ready ingestion + Chroma)

Part of [VantageX](../../README.md). Commands run from the repo root; paths below are relative to the repo root.

Containerized pipeline: raw X posts → clean → engagement label → chunk → embed → ChromaDB, then a retrieval example (query → similar posts + knn feature).

## MS2 deliverables

Slides for the MS2 presentation: [VantageX_MS2_Presentation.pptx](VantageX_MS2_Presentation.pptx)

| Deliverable | Where |
|---|---|
| **1. Virtual environment setup** | |
| Screenshot of running instances | Cloud: [VM `vantagex-ml` running](screenshots/01_gcp_vm_running.png), [containers on the VM (ML API + ChromaDB)](screenshots/02_vm_containers.png), [Cloud Run `vantagex-web`](screenshots/03_cloud_run.png). Local: [ChromaDB container up](screenshots/05_local_build_and_chroma_up.png) |
| **2. End-to-end containerized pipeline** | |
| Dockerfiles + build instructions | Dockerfiles: [ingest](../../src/ingest/Dockerfile), [retrieve](../../src/retrieve/Dockerfile), [crawl](../../src/crawl/Dockerfile), [api](../../src/api/Dockerfile), [frontend](../../src/frontend/Dockerfile)<br>Build: [Step 4](#step-4-build-the-images) (ingest, retrieve) and [Step 2](#step-2-collect-data-already-done-once) (crawl); [frontend container](../../src/frontend/README.md#container); cloud images via [Cloud Build](../infrastructure.md#images-cloud-build) |
| `pyproject.toml` (uv) per container | ingest: [pyproject.toml](../../src/ingest/pyproject.toml), [uv.lock](../../src/ingest/uv.lock)<br>retrieve: [pyproject.toml](../../src/retrieve/pyproject.toml), [uv.lock](../../src/retrieve/uv.lock)<br>crawl: [pyproject.toml](../../src/crawl/pyproject.toml), [uv.lock](../../src/crawl/uv.lock)<br>api: [pyproject.toml](../../src/api/pyproject.toml), [uv.lock](../../src/api/uv.lock)<br>frontend (Node.js): [package.json](../../src/frontend/package.json) |
| Scripts / `docker-compose.yml` | Local: [docker-compose.yml](../../docker-compose.yml) (chroma, ingest, retrieve, crawl), [Makefile](../../Makefile), [.env.example](../../.env.example)<br>VM: [deploy/vm/compose.yaml](../../deploy/vm/compose.yaml) (chroma, api, ingest) |
| Data versioning (DVC) | Config and remote (`gs://vantagex-ac215-data/dvc_store`): [.dvc/config](../../.dvc/config)<br>Snapshot pointers (content hashes, no data in git): [data/raw.dvc](../../data/raw.dvc), [data/canonical.dvc](../../data/canonical.dvc)<br>Snapshots and which data version each container uses: [data/DATA_VERSION.md](../../data/DATA_VERSION.md)<br>Workflow (crawl → DVC → GCS, pull): [docs/data_workflow.md](../data_workflow.md); commands in [Step 3](#step-3-get-the-data-version)<br>The data version is also stored on every vector and in `outputs/ingest_report.json` ([Step 6](#step-6-ingest-clean--label--chunk--embed--load)) |
| Pipeline docs and exact run instructions | This page: [Run the pipeline step by step](#run-the-pipeline-step-by-step), [Run (one command)](#run-one-command) |
| End-to-end evidence (logs + input → output) | Input: [data/sample/sample_posts.jsonl](../../data/sample/sample_posts.jsonl) (60 synthetic posts)<br>Logs: [make_run.log](evidence/make_run.log), [ingest.log](evidence/ingest.log), [compose_ps.txt](evidence/compose_ps.txt)<br>Outputs: [ingest_report.json](evidence/ingest_report.json), [retrieval_example_sample.md](evidence/retrieval_example_sample.md)<br>Step by step: [input + build](screenshots/04_local_input_and_build.png), [build + ChromaDB up](screenshots/05_local_build_and_chroma_up.png), [ingest](screenshots/06_local_ingest.png), [vector DB + report](screenshots/07_local_vector_db_and_report.png), [retrieve](screenshots/08_local_retrieve.png), [output](screenshots/09_local_retrieval_output.png)<br>Overview: [evidence/README.md](evidence/README.md) |
| **3. Teams using LLMs** | |
| RAG pipeline: chunking, vectorization, DB | Containers: ingest [Dockerfile](../../src/ingest/Dockerfile) (chunk, embed, load); retrieve [Dockerfile](../../src/retrieve/Dockerfile) (query); ChromaDB uses the official image `chromadb/chroma:1.0.0`, defined in [docker-compose.yml](../../docker-compose.yml) (no Dockerfile needed); api [Dockerfile](../../src/api/Dockerfile) (RAG behind the web app: retrieval, user materials, grounded drafting)<br>Chunking (+ cleaning, labels): [src/ingest/pipeline.py](../../src/ingest/pipeline.py) (`chunk_post`)<br>Vectorization: [src/ingest/embedder.py](../../src/ingest/embedder.py) (Qwen3-Embedding-0.6B)<br>DB integration: [src/ingest/ingest.py](../../src/ingest/ingest.py) (upsert into ChromaDB)<br>Retrieval: [src/retrieve/retrieve.py](../../src/retrieve/retrieve.py), [src/retrieve/knn.py](../../src/retrieve/knn.py)<br>User-material chunking (PDF → 600-char chunks with 100-char overlap): [src/api/app/materials.py](../../src/api/app/materials.py)<br>Screenshots: [ingest run](screenshots/06_local_ingest.png), [vectors in ChromaDB](screenshots/07_local_vector_db_and_report.png) |
| Pipeline design and usage | This page: [Architecture](#architecture), [Layout](#layout), [Data schema](#data-schema-one-json-object-per-line)<br>RAG design (peer + personal indexes, grounded drafting): [../infrastructure.md#rag-design](../infrastructure.md#rag-design)<br>Data versioning (crawl → DVC → GCS): [../data_workflow.md](../data_workflow.md) |
| Logs with sample data | [evidence/make_run.log](evidence/make_run.log), [evidence/ingest.log](evidence/ingest.log), [evidence/ingest_report.json](evidence/ingest_report.json)<br>Screenshot: [ingest run](screenshots/06_local_ingest.png) |
| End-to-end retrieval example | Output: [evidence/retrieval_example_sample.md](evidence/retrieval_example_sample.md)<br>Code: [src/retrieve/retrieve.py](../../src/retrieve/retrieve.py)<br>Screenshots: [retrieve run](screenshots/08_local_retrieve.png), [output](screenshots/09_local_retrieval_output.png) |
| **5. Application mock-up** | |
| Mock-up + working app skeleton | Demo video (107 s, the live app on Cloud Run: overview → idea → similar posts → drafts): [demo/vantagex_ms2_demo.mp4](demo/vantagex_ms2_demo.mp4)<br>Code: [src/frontend/](../../src/frontend/) (Next.js on Cloud Run), [src/api/](../../src/api/) (ML API on VM `vantagex-ml`) |

## Architecture

![VantageX tech structure](architecture.png)

Editable source: [`architecture.svg`](architecture.svg).

How to read it: the diagram was drawn early in MS2. Its green and yellow boxes (ingest, ChromaDB, retrieve, crawl, GCS + DVC, frontend, backend with demo mode) are all built now. Grey dashed boxes come in later milestones. Personal materials were moved forward and are built too (`src/api`).

What the pipeline runs:

```
data/canonical/<snapshot>/posts_flat.jsonl   (from the crawl, versioned with DVC; or the synthetic data/sample/sample_posts.jsonl)
        |
   [ingest container]   clean -> label y -> chunk -> embed (Qwen3-Embedding-0.6B) -> upsert
        v
   [chroma container]   vector DB with a persistent volume
        ^
   [retrieve container] embed query -> top-k similar posts + knn(x) -> outputs/retrieval_example.md
```

## Run the pipeline step by step

The pipeline, from data collection to a retrieval result, on our X pilot snapshot `20261012-pilot-backfill`: 30 AI/ML researcher accounts ([`data/accounts/pilot_v1.txt`](../../data/accounts/pilot_v1.txt)) and 3,264 posts from 2026-04-12 to 2026-10-11, crawled once on 2026-10-12. Each step lists its purpose, the exact command, and what you should see. The post text stays in the private GCS bucket and is never committed to git. Our TF confirmed on 2026-10-20 that the run instructions may use this snapshot. No new X data is being collected, and the next snapshot will come from Bluesky.

```
Step 0  prereqs    Docker, make, git; gcloud + uv + dvc with access to vantagex-ac-215
Step 1  code       git clone, checkout milestone2, cp .env.example .env, make test
Step 2  crawl      Apify -> data/raw/<snapshot>/ + data/canonical/<snapshot>/posts_flat.jsonl
Step 3  version    DVC -> gs://vantagex-ac215-data/dvc_store (git keeps only the .dvc pointers)
Step 4  build      Docker images for ingest and retrieve
Step 5  chroma     vector DB (persistent volume)
Step 6  ingest     clean -> label y -> chunk -> embed -> upsert into ChromaDB
Step 7  check      collection exists; outputs/ingest_report.json
Step 8  retrieve   query -> top-k similar posts + knn(x) -> outputs/retrieval_example.md
Step 9  stop       inspect outputs/retrieval_example.md; docker compose down
```

The screenshots in [`screenshots/`](screenshots/README.md) and the logs in [`evidence/`](evidence/README.md) show Steps 4–9 run with the same commands on the repo's synthetic sample (`data/sample/sample_posts.jsonl`, no `DATA_PATH` override), so they contain no X data.

### Step 0: Prerequisites

- Docker Desktop (Compose v2), `make` and `git`. About 7 GB of free disk (two ~2.9 GB images and a 1.2 GB model).
- `gcloud`, `uv` and `dvc` with access to GCP project `vantagex-ac-215`. One-time setup: [`../data_workflow.md`](../data_workflow.md#one-time-setup-every-member).
- Crawling (Step 2) also needs `APIFY_TOKEN` in `.env`.

### Step 1: Get the code and config

```bash
git clone https://github.com/jiangdiw/ac215_VantageX.git
cd ac215_VantageX
git checkout milestone2
cp .env.example .env          # Qwen3 embedding model, default query "LLM-as-judge reliability"
make test                     # unit tests for cleaning, labeling, chunking, embedder, knn (no Docker needed)
```

Expected: `Ran 12 tests ... OK`.

### Step 2: Collect data (already done once)

This is how `20261012-pilot-backfill` was created. You do not need to re-run it, because the snapshot is already in DVC (Step 3). The crawl container searches each account in the list and writes a new, immutable snapshot. Each Apify run has a spending cap.

```bash
docker compose run --rm crawl backfill --accounts /data/accounts/pilot_v1.txt \
  --since 2026-04-12 --until 2026-10-12 --per-account 300 --snapshot 20261012-pilot-backfill
```

Output in `data/`: `raw/20261012-pilot-backfill/` (Apify output, unchanged) and `canonical/20261012-pilot-backfill/` (`posts.jsonl`, `posts_flat.jsonl` = the ingest input, and `manifest.json` with counts and cost: 3,264 posts, $0.51). Details: [`../data_workflow.md`](../data_workflow.md#crawl-a-new-snapshot-crawl-operator).

### Step 3: Get the data version

```bash
make data-pull        # dvc pull: downloads the snapshot that the checked-out commit points to
ls data/canonical/20261012-pilot-backfill/   # manifest.json  posts.jsonl  posts_flat.jsonl
```

This is how the snapshot was versioned after the crawl (crawl operator only):

```bash
make data-push        # dvc add data/raw data/canonical && dvc push -> gs://vantagex-ac215-data/dvc_store
git add data/raw.dvc data/canonical.dvc data/.gitignore data/DATA_VERSION.md && git commit -m "data: add snapshot 20261012-pilot-backfill"
```

Raw data never goes into git; git stores only the content hashes in `data/*.dvc`. The snapshot is recorded in [`../../data/DATA_VERSION.md`](../../data/DATA_VERSION.md).

### Step 4: Build the images

```bash
docker compose build
```

Builds `ingest` and `retrieve` from [`src/ingest/Dockerfile`](../../src/ingest/Dockerfile) and [`src/retrieve/Dockerfile`](../../src/retrieve/Dockerfile): Python 3.12 slim, dependencies installed with `uv sync` from the committed `uv.lock`, CPU-only PyTorch. Expected: `Image <folder>-ingest Built` and `Image <folder>-retrieve Built` (Compose prefixes the repo folder name). A rebuild shows `CACHED` layers, because dependencies are installed before the code is copied. Screenshots: [04](screenshots/04_local_input_and_build.png), [05](screenshots/05_local_build_and_chroma_up.png).

### Step 5: Start the vector database

```bash
docker compose up -d chroma
docker compose ps
```

Expected: the `chroma` container is `Up` on port 8000. Its data lives in the Compose volume `chroma_data`, so it survives restarts. Screenshot: [05](screenshots/05_local_build_and_chroma_up.png).

### Step 6: Ingest (clean → label → chunk → embed → load)

```bash
DATA_PATH=/data/canonical/20261012-pilot-backfill/posts_flat.jsonl DATA_VERSION=20261012-pilot-backfill \
  docker compose run --rm ingest
```

**The command.** `docker compose run --rm ingest` runs the ingest container once and removes it when it finishes. The two variables in front apply to this command only:

- `DATA_PATH` is the input file, as seen inside the container. Compose mounts the repo's `data/` folder read-only at `/data`, so this is the `data/canonical/20261012-pilot-backfill/posts_flat.jsonl` that Step 3 downloaded.
- `DATA_VERSION` is a label stored with every vector and in the report, so you can always tell which snapshot an index was built from.

Without the two variables, [`docker-compose.yml`](../../docker-compose.yml) falls back to the synthetic sample (`/data/sample/sample_posts.jsonl`, version `sample-v0`).

**What the container does**, in order ([`ingest.py`](../../src/ingest/ingest.py) runs the steps; the logic is in [`pipeline.py`](../../src/ingest/pipeline.py) and [`embedder.py`](../../src/ingest/embedder.py)):

| # | Stage | What it does | Code | Result on this snapshot |
|---|---|---|---|---|
| 1 | Load | Read `posts_flat.jsonl`: one post per line, with author, time, text, language, engagement counts and flags (reply / retweet / quote) | `load_jsonl` | 3,264 posts |
| 2 | Clean | Keep English original posts and quote posts. Drop retweets, replies, empty posts and duplicates (same id or same normalized text). Sort by time | `clean_posts` | 3,138 kept |
| 3 | Label | Engagement `E = likes + reposts + replies + quotes`. Label `y = log(1+E) − median log(1+E) of the same author's posts in the previous 30 days`, i.e. how this post did compared with the author's usual. `y > 0` means above usual. It removes the follower-count effect: 100 likes is a lot for a small account and little for a large one. Posts with fewer than 3 earlier posts by the same author in that window get no label | `add_engagement`, `add_labels` | 2,999 labeled |
| 4 | Chunk | One chunk per post (posts are short). Posts over 1,500 characters are split on word boundaries. Chunk ids are `<post_id>:<n>` | `chunk_post` | 3,181 chunks |
| 5 | Metadata | Attach to each chunk: post id, author, follower count, time, likes / reposts / replies / quotes, `has_media`, `is_quote`, `y` (if labeled) and the data version | `make_metadata` | — |
| 6 | Embed | Turn each chunk into a normalized 1,024-dim vector with Qwen3-Embedding-0.6B (pretrained, not fine-tuned). The model is downloaded once (~1.2 GB) into the `hf_cache` volume | `SentenceTransformerEmbedder.embed_documents` | 3,181 vectors |
| 7 | Load | Upsert vectors, text and metadata into the ChromaDB collection `peer_posts__qwen_qwen3_embedding_0_6b` (cosine distance), 64 chunks per batch. Upsert means re-running the same snapshot updates entries instead of duplicating them | `collection.upsert` | collection holds 3,181 |
| 8 | Report | Write counts, data path and version, the input file's SHA-256 and the model name to `outputs/ingest_report.json` | `main` | — |

**Expected log** (from the same ingest on VM `vantagex-ml`, 2026-10-12): the cleaning stats with `'input': 3264` and `'kept': 3138`, `3138 posts -> 3181 chunks (2999 posts have a label y)`, then `upserted …/3181`, `collection 'peer_posts__qwen_qwen3_embedding_0_6b' now holds 3181 vectors` and `done`. Embedding runs on CPU and takes a while; on the VM we resized to 16 vCPUs for this run. A `HF_TOKEN` warning and a ChromaDB telemetry message also appear; both are harmless. Screenshot (same steps on the synthetic sample): [06](screenshots/06_local_ingest.png).

### Step 7: Check the vector database

```bash
curl -s localhost:8000/api/v2/tenants/default_tenant/databases/default_database/collections | python3 -m json.tool | grep '"name"'
cat outputs/ingest_report.json
```

Expected: the collection `peer_posts__qwen_qwen3_embedding_0_6b` exists. The report records the data path, `data_version: 20261012-pilot-backfill`, the input file's SHA-256, the embedding model, the cleaning counts and `collection_count: 3181`. Screenshot: [07](screenshots/07_local_vector_db_and_report.png).

### Step 8: Retrieve

```bash
docker compose run --rm --no-deps retrieve
# another query:  QUERY="agent tool use" docker compose run --rm --no-deps retrieve
```

`--no-deps` reuses the index from Step 6 instead of running ingest again. Settings (in `.env` or before the command):

| Variable | Default | Meaning |
|---|---|---|
| `QUERY` | `LLM-as-judge reliability` | Retrieval query |
| `TOP_K` | `5` | Number of posts returned |
| `RETRIEVE_ASOF` | `2026-10-01T00:00:00+00:00` | knn(x) uses labeled posts from the 30 days before this date. Fixed, so results are reproducible |

 What happens ([`src/retrieve/retrieve.py`](../../src/retrieve/retrieve.py), [`knn.py`](../../src/retrieve/knn.py)): the query is embedded with the same model, and ChromaDB returns the top-k most similar posts. knn(x) is the similarity-weighted mean `y` of the 20 most similar labeled posts from the 30 days before `RETRIEVE_ASOF`, which is a metadata-filtered query. The default `RETRIEVE_ASOF` (2026-10-01) falls inside the snapshot window, so knn(x) uses labeled posts from September. Expected: a table of the 5 most similar posts with similarity, author, date and `y`, plus the knn(x) value, written to `outputs/retrieval_example.md`. Screenshot: [08](screenshots/08_local_retrieve.png).

### Step 9: Inspect the output and stop

```bash
cat outputs/retrieval_example.md
docker compose ps -a     # chroma Up; ingest and retrieve Exited (0)
docker compose down      # stop; add -v to also delete the vector data and model cache
```

Each run overwrites `outputs/`. The folder is git-ignored, so a result that contains post text is never committed. Screenshot: [09](screenshots/09_local_retrieval_output.png).

## Run (one command)

`make run` does Steps 4–8 in one command. The [Makefile](../../Makefile) runs `docker compose build` and then `docker compose run --rm retrieve`. In [`docker-compose.yml`](../../docker-compose.yml), `retrieve` waits for `ingest` to finish and `ingest` waits for `chroma`, so Compose builds, starts ChromaDB, ingests, and retrieves, in that order.

```bash
# the X pilot snapshot (after Steps 1 and 3)
DATA_PATH=/data/canonical/20261012-pilot-backfill/posts_flat.jsonl DATA_VERSION=20261012-pilot-backfill make run

# without the variables: the synthetic sample in data/sample/ (no cloud access needed)
make run
```

For a fast check that skips the 1.2 GB model download, set `EMBED_MODEL=stub` (hash-based vectors, so the results are not meaningful).

## Changing dependencies (`make lock`)

Not needed to run the pipeline: every Python service already has a committed `uv.lock`, and its Dockerfile installs exactly those versions (`uv sync`). Run this only after you edit a `pyproject.toml`:

```bash
make lock    # needs uv installed locally; refreshes uv.lock in src/ingest, src/retrieve, src/crawl and src/api; commit them
```

Keep the `chromadb` version in `src/*/pyproject.toml` and `CHROMA_VERSION` in `.env` the same (client and server must match).

## Layout

| Path                            | What                                                                                                       |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `src/ingest/`                 | Dockerfile, `pyproject.toml`, `pipeline.py` (clean/label/chunk), `embedder.py`, `ingest.py`         |
| `src/retrieve/`               | Dockerfile, `pyproject.toml`, `embedder.py` (copy; `make sync-embedder`), `knn.py`, `retrieve.py` |
| `data/`                       | sample data, `DATA_VERSION.md` (which data version each container uses)                                   |
| `docs/ms2/`                   | this page and the architecture diagram (`architecture.png`, `architecture.svg`)                        |
| `docs/ms2/evidence/`          | logs and output artifacts from one end-to-end run on the synthetic sample                                             |
| `docs/ms2/screenshots/`       | screenshots of the running instances (cloud and local)                                                     |
| `src/crawl/`                  | Dockerfile, `pyproject.toml`, Apify runner, `post.v1` schema, snapshot crawl CLI                           |
| `scripts/make_sample_data.py` | regenerates the synthetic sample                                                                           |
| `tests/`                      | unit tests for cleaning, labeling, chunking, embedder, knn                                                 |

## Data schema (one JSON object per line)

`id, author, author_followers, created_at (ISO), text, lang, likes, reposts, replies, quotes, has_media, is_quote, is_retweet, is_reply`

The label `y` is defined in [Step 6](#step-6-ingest-clean--label--chunk--embed--load).
