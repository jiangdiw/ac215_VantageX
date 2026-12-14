# MS5 — Automatic retraining of the trend model

Part of [VantageX](../../README.md). Commands run from the repo root.

Every new frozen data version is trained on without anyone starting it, and a model goes live only when it passes
its gate. **Status: deployed on 2026-12-12** (job `trends-retrain`, trigger `trends-retrain-trigger`, image
`trends:054ca7a`); the [Evidence](#evidence) section records the first runs: one that failed the gate and was not
published, and one that passed and was.

## Flow

```mermaid
flowchart TD
  F["Cloud Run Job collect-freeze<br/>Mondays 09:47 UTC (2 h limit)"] -->|"writes trends/frozen/&lt;snapshot&gt;/, manifest.json last"| V[("gs://vantagex-ac215-data/trends/frozen/")]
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
| 1. Freeze | The collector writes a new immutable data version every Monday, through the Sunday just ended; `manifest.json` is its last file | `src/collect`, Cloud Run Job `collect-freeze` |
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

Recorded on 2026-12-12 (UTC) against the deployed job. All runs went through the Cloud Run Job `trends-retrain`;
nothing was submitted by hand. Times are UTC. The object state is `generation` / `updated` / `md5Hash` of
`gs://vantagex-ac215-data/trends/serving/latest/trends.json`, read from the Cloud Storage API.

**Summary**

| Run | Data version | Started by | Gate | Published | Served file afterwards |
|---|---|---|---|---|---|
| 1 | `20261206` (newest) | the job with no arguments, as the scheduler starts it | **failed** (gap to the null runs 1.29 sd, needs 2.0) | no: `train` failed, `score` and `publish` did not run | unchanged (generation `1795215281312853`, 2026-11-20) |
| 2 | `20261115` | the job with `--snapshot 20261115 --force` | **passed** (gap 3.84 sd) | yes | replaced (generation `1797038726557289`, 2026-12-12 01:25:26) |

Run 1 is the automatic path end to end. Its model did not pass the gate, which is a real result on that data version,
not a raised threshold. Because no data version newer than the one being served passes at the moment, run 2 used the
job's manual override on the version that is being served (`20261115`) to record a passing run through the same job
and pipeline; it republished scores for the data version the API was already serving.

### The trigger

```console
$ gcloud scheduler jobs describe trends-retrain-trigger --location us-central1 --format="value(schedule,state,timeZone)"
17 12 * * *	ENABLED	UTC
```

The trigger was created on 2026-12-12 after that day's 12:17 slot, so the runs below were started with
`gcloud run jobs execute`, which is the same call the trigger makes. The first scheduled start is 2026-12-12 12:17 UTC.

### Run 1: newest version, gate failed, nothing published

The served file before the run:

```text
generation 1795215281312853   updated 2026-11-20T22:54:41.414Z   md5Hash joqsj2cv5p5yudR2zwcGxA==
```

The job's decision (`gcloud run jobs execute trends-retrain --region us-central1 --wait`, execution
`trends-retrain-nh5hm`), from its log:

```text
00:47:21  retrain: complete frozen versions: 20261102, 20261108, 20261115, 20261122, 20261129, 20261206
00:47:21  retrain: version 20261206: submit (no marker yet)
00:47:28  PipelineJob created. Resource name: projects/977384219102/locations/us-central1/pipelineJobs/vantagex-trends-20261212004728
00:47:29  retrain: submitted projects/977384219102/locations/us-central1/pipelineJobs/vantagex-trends-20261212004728; wrote trends/retrain/20261206.json
00:47:29  Container called exit(0).
```

The marker `gs://vantagex-ac215-data/trends/retrain/20261206.json`:

```json
{
  "snapshot": "20261206",
  "image_tag": "054ca7a",
  "train_args": "",
  "claimed_at": "2026-12-12T00:47:21Z",
  "state": "submitted",
  "submitted_at": "2026-12-12T00:47:28Z",
  "pipeline_job": "projects/977384219102/locations/us-central1/pipelineJobs/vantagex-trends-20261212004728",
  "run_root": "gs://vantagex-ac215-data/trends/runs/pipeline/20261206-20261212-004723"
}
```

Running the job again right away does nothing (execution `trends-retrain-k7cn9`):

```text
00:50:19  retrain: version 20261206: skip (already submitted (marker trends/retrain/20261206.json))
00:50:19  Container called exit(0).
```

The pipeline run `vantagex-trends-20261212004728` ended `PIPELINE_STATE_FAILED` at 01:04: all six feature steps
succeeded, `train-model` failed with exit status 3 (the gate), `score-names` and the publish condition were
`NOT_TRIGGERED`. From the `train` step's log:

```text
evaluating on 20261206: 1134 labeled candidates, features 'cross_name' (16), embargo 12 weeks, 5 null runs
test rows 358 (base rate 0.101) over 3 blocks
  logistic_regression                ROC-AUC 0.652 [0.57-0.73] p=0.001  PR-AUC 0.189  P@5 0.20  null 0.537±0.030
  gradient_boosting                  ROC-AUC 0.666 [0.59-0.74] p=0.001  PR-AUC 0.205  P@5 0.18  null 0.560±0.083
  baseline_cross_platform            ROC-AUC 0.646 [0.55-0.73] p=0.003  PR-AUC 0.177  P@5 0.22  null 0.468±0.032
chosen gradient_boosting; gate FAILED
```

The gate record in `runs/pipeline/20261206-20261212-004723/model/metrics.json`: `roc_auc` 0.666 (≥ 0.55, ok),
`p_value` 0.001 (< 0.025, ok), `null_roc_auc_mean` 0.560, `null_roc_auc_sd` 0.083, `gap_in_null_sd` **1.292**
(needs ≥ 2.0), `passed: false`. W&B run: `vantagex-trends/runs/vnkyli78`.

The served file after the run is the same object:

```text
generation 1795215281312853   updated 2026-11-20T22:54:41.414Z   md5Hash joqsj2cv5p5yudR2zwcGxA==
```

### Run 2: a version that passes the gate is published

Started with `gcloud run jobs execute trends-retrain --region us-central1 --wait --args="vertex/retrain.py,--snapshot,20261115,--force"`
(execution `trends-retrain-w7bgz`):

```text
01:06:51  retrain: version 20261115: submit (no marker yet)
01:07:08  retrain: submitted projects/977384219102/locations/us-central1/pipelineJobs/vantagex-trends-20261212010708; wrote trends/retrain/20261115.json
```

The pipeline run `vantagex-trends-20261212010708` ended `PIPELINE_STATE_SUCCEEDED` at 01:25:44, with `train-model`,
`score-names` and `publish` all succeeded. The gate record in
`runs/pipeline/20261115-20261212-010656/model/metrics.json`: model `logistic_regression`, `roc_auc` 0.640,
`p_value` 0.006, `null_roc_auc_mean` 0.518, `null_roc_auc_sd` 0.032, `gap_in_null_sd` **3.837**, `passed: true`.

The served file after the run is a new object, written by the `publish` step:

```text
generation 1797038726557289   updated 2026-12-12T01:25:26.652Z   md5Hash gLZy2aSfP3K0s2++DP0Xjw==
```

and the trend API reports the version it serves:

```console
$ curl -s https://vantagex-trend-api-977384219102.us-central1.run.app/health
{"status":"ok","as_of_week":"2026-11-09","data_version":"20261115","model_version":"lasting.v1","items":359,"detail":null}
```

### Not captured

- Console screenshots of the two pipeline runs (Vertex AI → Pipelines) and of the job executions; the states above
  come from the Vertex AI and Cloud Storage APIs and the job's logs.
- An execution started by Cloud Scheduler itself: the first one is due 2026-12-12 12:17 UTC and will log
  `version 20261206: skip (already submitted …)`.

### Notes from the first runs

- The job's log shows a `403 … storage.buckets.get` traceback from the Vertex AI SDK before `Creating PipelineJob`.
  The SDK checks that the pipeline bucket exists and `vantagex-trends` may not read bucket metadata; the SDK
  continues and the run is created. It is noise, not a failure.
- While the newest versions do not pass the gate, the API keeps serving `20261115` (`as_of_week` 2026-11-09). That
  is the intended behavior of the gate.
