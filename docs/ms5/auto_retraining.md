# MS5 — Automatic retraining of the trend model

Part of [VantageX](../../README.md). Commands run from the repo root.

Every new frozen data version is trained on without anyone starting it, and a model goes live only when it passes
its gate. **Status: the code, tests and deploy script are in the repo; the job and its trigger are not deployed yet**
(see [Deploy](#deploy)), so the [Evidence](#evidence) section lists what to capture once they are.

## Flow

```mermaid
flowchart TD
  F["Cloud Run Job collect-freeze<br/>Sundays 09:47 UTC (2 h limit)"] -->|"writes trends/frozen/&lt;snapshot&gt;/, manifest.json last"| V[("gs://vantagex-ac215-data/trends/frozen/")]
  S["Cloud Scheduler trends-retrain-trigger<br/>every day 12:17 UTC"] --> J["Cloud Run Job trends-retrain<br/>python vertex/retrain.py"]
  V --> J
  J -->|"newest complete version has a marker<br/>trends/retrain/&lt;snapshot&gt;.json"| X["exit 0, nothing submitted"]
  J -->|"no marker: create it, then submit"| P["Vertex AI pipeline vantagex-trends"]
  P --> T{"train: gate"}
  T -->|"passed"| SC["score"] --> PU["publish -> trends/serving/latest/trends.json"] --> API["trend API reloads within 5 minutes"]
  T -->|"failed (exit status 3)"| N["run fails; score and publish do not run;<br/>serving/latest stays as it was"]
```

| Step | What happens | Where |
|---|---|---|
| 1. Freeze | The collector writes a new immutable data version every Sunday; `manifest.json` is its last file | `src/collect`, Cloud Run Job `collect-freeze` |
| 2. Trigger | Cloud Scheduler starts the job `trends-retrain` every day at 12:17 UTC, after the freeze window (09:47 + 2 h limit). Daily, not weekly, so a late or hand-made freeze is picked up the next day; on days without a new version the job exits in seconds | `deploy/trends/deploy-retrain.sh` |
| 3. Newest version check | The job lists `trends/frozen/`, keeps versions that have `manifest.json` and a date name (`YYYYMMDD`), and takes the newest. If `trends/retrain/<snapshot>.json` exists, that version was submitted before: nothing happens | `src/trends/vertex/retrain.py` (`decide`) |
| 4. Submit once | The job creates the marker with an "only if it does not exist" write (two runs at the same moment submit once), submits the pipeline with the same image tag the job itself runs, then writes the pipeline job name into the marker. If the submission fails the marker is removed and the next day's run tries again | `retrain.py` (`run`), `vertex/submit.py` |
| 5. Pipeline | features of the real data + 5 date-shuffled null versions → train → score → publish | `src/trends/vertex/pipeline.py` |
| 6. Gate | `train` evaluates with rolling-origin blocks and passes only if the best model has ROC-AUC ≥ 0.55, permutation p < 0.025 and is ≥ 2 null standard deviations above the null runs ([src/trends/README.md](../../src/trends/README.md#model-workstream-3)). A failed gate ends the step with exit status 3 | `src/trends/trends/train.py` (`gate_check`) |
| 7. Publish only on pass | `publish` depends on `score`, which depends on `train`, so a failed gate stops the run before anything is copied. `score` also refuses a model whose saved gate did not pass (exit status 4). The trend API keeps serving the previous `trends.json` | `pipeline.py`, `trends/score.py` |

## Design choices

| Question | Choice | Why |
|---|---|---|
| How is "already trained" known? | A marker object per data version, `gs://vantagex-ac215-data/trends/retrain/<snapshot>.json` (state, time, image tag, pipeline job, run folder) | A run folder `runs/pipeline/<snapshot>-*` only appears minutes after submission, when the first step uploads, and hand-started runs with `--no-publish` create one too. The marker exists from the moment of submission and can be created atomically |
| Is a version with a failed gate retried? | No. The marker stays | Same data and same code give the same result. The next weekly version is tried as usual |
| Which image do the steps run? | The tag the retrain job was built from (`GIT_COMMIT` in the image) | Decision code and training code come from one commit. Before this change the pipeline always ran `trends:latest`, whatever tag was submitted |
| Who may do what? | The job runs as `vantagex-trends` (no new role: it already submits pipelines and may only touch `trends/` in the bucket); Cloud Scheduler uses `vantagex-collect-scheduler`, which gets `roles/run.invoker` on this one job | [infrastructure.md](../infrastructure.md#iam-roles-granted) |

Run a version again: `gcloud run jobs execute trends-retrain --region us-central1 --args=vertex/retrain.py,--snapshot,<snapshot>,--force`
(or delete its marker). See what the job would do without submitting: `make trends-retrain ARGS=--dry-run`.

## Known limits

- A pipeline run that fails for a reason other than the gate (quota, a step out of memory) also leaves the marker in
  place; it is not retried automatically. Start it again with `--force`.
- No alert is sent. A failed gate shows as a failed pipeline run in Console → Vertex AI → Pipelines; a job that finds
  no usable data version shows as a failed execution of `trends-retrain`.
- Only the newest version is considered. Versions frozen before the job was deployed are not caught up, and the first
  execution after deployment trains the newest version at that time.
- Data versions with a name that is not a date (`freeze --snapshot <name>`) are ignored unless passed with `--snapshot`.

## Tests

`src/trends/tests/test_retrain.py` (synthetic object names, an in-memory object store, a fake submit function): only
complete versions count; the newest one is chosen; a marked version is skipped; two runs submit once; a new version
after a trained one is submitted; a dry run writes nothing; a failed submission is retried; a version claimed by
another run is not submitted; exit status. `tests/test_pipeline.py` checks that every step of the compiled pipeline
runs the submitted image. Run: `make test-trends`.

## Deploy

Not run yet. Read `deploy/trends/deploy-retrain.sh`, then one step at a time:

```bash
make trends-image                         # trends:<git sha> with vertex/retrain.py inside
make trends-retrain ARGS=--dry-run        # locally: prints the version it would submit; submits nothing
make trends-retrain-deploy STEP=iam       # repeats the two grants a submission needs; prints the bucket grant
make trends-retrain-deploy STEP=job       # Cloud Run Job trends-retrain + run.invoker for the scheduler account
make trends-retrain-deploy STEP=schedule  # Cloud Scheduler trends-retrain-trigger, 17 12 * * * UTC
```

Then set the two new rows in [infrastructure.md](../infrastructure.md#resource-inventory) to "Live".

## Evidence

**To be captured after deployment; nothing below has been run.** Put screenshots in `docs/ms5/images/` under the
names given and paste the command outputs here. `<snapshot>` is the newest version (`frozen/LATEST.json`).

### A. A new data version is trained automatically, passes the gate and is published

| # | Capture | Command or place | File |
|---|---|---|---|
| A1 | The newest data version | `gcloud storage cat gs://vantagex-ac215-data/trends/frozen/LATEST.json` | output |
| A2 | The served file before the run | `gcloud storage objects describe gs://vantagex-ac215-data/trends/serving/latest/trends.json --format="value(generation,update_time)"` and `curl -s https://vantagex-trend-api-977384219102.us-central1.run.app/meta` (note `data_version`) | output |
| A3 | The trigger | `gcloud scheduler jobs describe trends-retrain-trigger --location us-central1 --format="value(schedule,state,lastAttemptTime)"` | output |
| A4 | The job's decision (an execution started by the scheduler, or `gcloud run jobs execute trends-retrain --region us-central1 --wait`) | `gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="trends-retrain"' --freshness 1d --format="value(textPayload)"`; expect `version <snapshot>: submit (no marker yet)` and `submitted projects/…/pipelineJobs/…` | output + `retrain_job_execution.webp` (Console → Cloud Run → Jobs → trends-retrain → the execution) |
| A5 | The marker | `gcloud storage cat gs://vantagex-ac215-data/trends/retrain/<snapshot>.json` (`state: submitted`, `pipeline_job`) | output |
| A6 | The pipeline run, all steps green including `publish` | Console → Vertex AI → Pipelines → run `trends-<snapshot>-<time>` | `retrain_pipeline_passed.webp` |
| A7 | The gate result | the `train` step's log line `chosen …; gate PASSED`, or the run's `gate/passed` in W&B | `retrain_gate_passed.webp` |
| A8 | The served file after the run | the two commands of A2: a new `generation`, and `/meta` shows `data_version` = `<snapshot>` | output |
| A9 | Running again does nothing | `gcloud run jobs execute trends-retrain --region us-central1 --wait`, then the command of A4; expect `version <snapshot>: skip (already submitted …)` and no new run in Vertex AI | output |

### B. A model that fails the gate is not published

A stricter gate (ROC-AUC ≥ 0.99, which the model does not reach) on the same data version, through the same job:

| # | Capture | Command or place | File |
|---|---|---|---|
| B1 | The served file before the run | the two commands of A2 (note `generation` and `data_version`) | output |
| B2 | Start the run | `gcloud run jobs execute trends-retrain --region us-central1 --wait --args="vertex/retrain.py,--force,--train-args=--min-auc 0.99"` | output |
| B3 | The pipeline run: `train` failed, `score` and `publish` not run | Console → Vertex AI → Pipelines → the new run | `retrain_pipeline_gate_failed.webp` |
| B4 | The gate result | the `train` step's log: `gate FAILED`, exit status 3 | `retrain_gate_failed.webp` |
| B5 | The served file is unchanged | the two commands of A2: the same `generation` and `data_version` as in B1 | output |

After B the marker of `<snapshot>` records `train_args: --min-auc 0.99`; the published scores are still those of run A.
