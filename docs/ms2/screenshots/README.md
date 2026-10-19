# MS2 screenshots: running instances

Put the PNGs in this folder with the file names below.

Per the staff guidance of October 19, **no X data may appear in any screenshot**: no post text, handles, post IDs or links from the pilot crawl. Use synthetic or demo data wherever content is visible.

| File | What to capture | Where |
|---|---|---|
| `01_gcp_vm.png` | VM `vantagex-ml` with status Running | Cloud Console → Compute Engine → VM instances |
| `02_vm_containers.png` | `docker compose ps` on the VM (chroma + api up) | Compute Engine → `vantagex-ml` → SSH |
| `03_cloud_run.png` | Service `vantagex-web` healthy, with its URL | Cloud Console → Cloud Run |
| `04_cloud_sql.png` | Instance `vantagex-db` running (instance page only, no table contents) | Cloud Console → SQL |
| `05_gcs_dvc.png` | Bucket `vantagex-ac215-data` overview (bucket level, don't open snapshot files) | Cloud Console → Cloud Storage |
| `06_artifact_registry.png` | Images `web`, `api`, `ingest` in repo `vantagex` | Cloud Console → Artifact Registry |
| `07_app_ideas.png` | Ideas page, **only if it shows synthetic demo data**; skip it if it shows pilot posts | https://vantagex-web-977384219102.us-central1.run.app |
| `08_local_compose.png` | Local `make run` finishing and `docker compose ps` (synthetic sample data) | Terminal or Docker Desktop |

Don't show any secret values.
