# MS2 screenshots: running instances

Taken on 2026-10-19. Per the staff guidance of October 19, no X data appears in any screenshot: the local run uses the synthetic sample (`data/sample/sample_posts.jsonl`), and no secret values are shown.

## Cloud (GCP project `vantagex-ac-215`)

| # | Screenshot | What it shows |
|---|---|---|
| 1 | [`01_gcp_vm_running.png`](01_gcp_vm_running.png) | Compute Engine: VM `vantagex-ml` (us-central1-a) running |
| 2 | [`02_vm_containers.png`](02_vm_containers.png) | `sudo docker ps` on the VM: the ML API (`vantagex_api_1`, port 8080, VPC only) and ChromaDB (`vantagex_chroma_1`, localhost only) are both up |
| 3 | [`03_cloud_run.png`](03_cloud_run.png) | Cloud Run: service `vantagex-web` (Next.js app) healthy in us-central1; the 7-day scaling chart shows instances starting on demand and scaling to zero |

## Local end-to-end run, step by step

The same pipeline as `make run`, run one step at a time. Logs and outputs from this run are in [`../evidence/`](../evidence/README.md).

| # | Screenshot | Step | Commands |
|---|---|---|---|
| 4 | [`04_local_input_and_build.png`](04_local_input_and_build.png) | Start from an empty vector DB; inspect the input (60 synthetic posts); start building the images | `docker volume rm ac215_project_chroma_data`, `wc -l` / `head -n 2 data/sample/sample_posts.jsonl`, `docker compose build` |
| 5 | [`05_local_build_and_chroma_up.png`](05_local_build_and_chroma_up.png) | Images `ingest` and `retrieve` built (dependency layers cached); ChromaDB started | `docker compose up -d chroma`, `docker compose ps` |
| 6 | [`06_local_ingest.png`](06_local_ingest.png) | Ingest: clean (60 → 56) → label (44 with y) → chunk (56 chunks) → embed with Qwen3-Embedding-0.6B → upsert (56 vectors) | `docker compose run --rm ingest` |
| 7 | [`07_local_vector_db_and_report.png`](07_local_vector_db_and_report.png) | The collection exists in ChromaDB; ingest report with data version, input SHA-256 and counts | `curl …/collections`, `cat outputs/ingest_report.json` |
| 8 | [`08_local_retrieve.png`](08_local_retrieve.png) | Retrieval: query → top-5 similar posts (similarity 0.78–0.83) → knn(x) = +0.379 | `docker compose run --rm --no-deps retrieve` |
| 9 | [`09_local_retrieval_output.png`](09_local_retrieval_output.png) | The output artifact | `cat outputs/retrieval_example.md` |

## Web app skeleton

The Next.js app on Cloud Run, signed in as a team member.

| # | Screenshot | What it shows |
|---|---|---|
| 10 | [`10_app_overview.png`](10_app_overview.png) | Overview page: workspace counters (sources, ideas checked, drafts written, idea resonance) read from Cloud SQL, and the onboarding checklist. Cropped to leave out the format chart, which is computed from the X pilot snapshot |
| 11 | [`11_app_ideas.png`](11_app_ideas.png) | Ideas and drafts page: the five-step flow (sources → idea → similar posts → drafts → publish), the idea input with "Find similar posts" and "Draft 3 posts", and the side panels (resonance estimate, recent drafts, peer index) |

The `HF_TOKEN` warning and the ChromaDB telemetry message in steps 6 and 8 are harmless. The model loads from the local cache, and the telemetry failure comes from a posthog version mismatch that only affects anonymous usage statistics.
