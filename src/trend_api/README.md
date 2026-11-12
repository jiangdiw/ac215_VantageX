# trend_api: the trend model's scores over HTTP

A small FastAPI service that serves `trends.json`, the file `python -m trends score` writes (see
[src/trends](../trends/README.md)): names that surfaced in AI papers, repositories and models during the last
~3 months, ranked by how likely they are to keep getting attention, with the reasons the model gives.

```
data version ──> python -m trends features ──> train ──> score ──> trends.json ──> trend_api ──> GET /trends
                 (src/trends, weekly batch)                        (local or gs://)   (this service)
```

**Why batch scores and not live inference**: the model's inputs are weekly counts over a whole data version
(~950k items), which only change once a week, so scoring every name once per week and serving the file is
cheaper and faster (sub-millisecond responses, no model or scikit-learn in the image) than recomputing features
per request. A new `trends.json` is picked up without a redeploy (checked every `TRENDS_REFRESH_SECONDS`; a
broken new file is ignored and the last good one keeps being served).

No item text is served: only names, counts and scores.

**Live:** https://vantagex-trend-api-977384219102.us-central1.run.app (interactive docs: https://vantagex-trend-api-977384219102.us-central1.run.app/docs). Deployed with `make trend-api-image && make trend-api-deploy`
(Cloud Run `vantagex-trend-api`, see [docs/infrastructure.md](../../docs/infrastructure.md)); it serves the scores the
Vertex AI pipeline publishes to `gs://vantagex-ac215-data/trends/serving/latest/trends.json`.

## Endpoints

| Method and path | What it returns |
|---|---|
| `GET /health` | `200 {"status": "ok", "as_of_week", "data_version", "model_version", "items"}`; `503` when no trends file is loaded |
| `GET /meta` | versions of data, features and model, the evaluation gate (ROC-AUC, null-test gap), how to read the score |
| `GET /trends` | ranked names. Query: `view` = `lasting` (default, one entry per name, best first) / `new` (detected in the as-of week) / `all` (every detection); `source` = `arxiv` / `hackernews` / `github` / `huggingface`; `min_score` (0–1); `limit` (1–100, default 20); `offset` |
| `GET /trends/{name}` | one name (case-insensitive: `qwen3.8`, `Qwen3.8`): every recent detection with its reasons, and weekly document counts per source for the last 16 weeks. `404` if the name was not scored |
| `GET /docs` | interactive OpenAPI documentation (try requests in the browser); `GET /openapi.json` is the schema |

Fields of an entry: `rank` (among all detections, so ranks in the `lasting` view can skip numbers),
`name` (canonical key), `display`, `source`, `detected_week`, `weeks_ago`, `lasting_score`, `burst_z`,
`n_sources_last_4_weeks`, `sources_last_4_weeks`, `reasons` (top 3: `label`, `effect` = raises / lowers, `contribution` to the log-odds).

`lasting_score` ranks names; it is not a calibrated probability. On held-out weeks about 13% of each week's
top-5 names lasted vs a 10% base rate (`/meta` has the numbers).

### Example calls (data version 20261102; locally use http://localhost:8081)

```bash
curl https://vantagex-trend-api-977384219102.us-central1.run.app/health
# {"status":"ok","as_of_week":"2026-11-02","data_version":"20261102","model_version":"lasting.v1","items":359,"detail":null}

curl "https://vantagex-trend-api-977384219102.us-central1.run.app/trends?limit=2"
# {"as_of_week":"2026-11-02","view":"lasting","total":345,"items":[
#   {"rank":1,"name":"qwen3.8","display":"Qwen3.8","source":"arxiv","detected_week":"2026-08-31","weeks_ago":9,
#    "lasting_score":0.9174,"burst_z":..., "n_sources_last_4_weeks":5,
#    "sources_last_4_weeks":["arxiv","hackernews","github","huggingface","bluesky"],
#    "reasons":[{"feature":"log_cross_hackernews","label":"many Hacker News mentions in the last 4 weeks","effect":"raises",...}, ...]},
#   {"rank":2,"name":"minimax-h3","display":"MiniMax-H3",...}]}

curl "https://vantagex-trend-api-977384219102.us-central1.run.app/trends?view=new&source=github&limit=3"
curl https://vantagex-trend-api-977384219102.us-central1.run.app/trends/Qwen3.8
curl https://vantagex-trend-api-977384219102.us-central1.run.app/meta
```

## Run and test

```bash
make trends-score SNAPSHOT=20261102       # writes outputs/trends/20261102/trends.json
make trend-api-dev SNAPSHOT=20261102      # http://localhost:8081/docs
make test-trend-api                       # synthetic trends.json only
```

Configuration (env): `TRENDS_JSON` (path or `gs://bucket/path/trends.json`; required), `TRENDS_REFRESH_SECONDS`
(default 300), `CORS_ORIGINS` (default `*`; the API is read-only), `LOG_LEVEL`, `PORT` (container, default 8080),
`GOOGLE_CLOUD_PROJECT` (links log lines to Cloud Run request traces).

Container: `docker build -t trend-api src/trend_api` and
`docker run -p 8080:8080 -e TRENDS_JSON=/data/trends.json -v $PWD/outputs/trends/20261102:/data trend-api`.

## Logs

Every request writes one JSON line to stdout: `severity`, `message`, `httpRequest` (method, URL, status, latency,
user agent), `latency_ms`, `request_id` (also returned as the `X-Request-ID` header) and endpoint fields
(`endpoint`, `view`, `source`, `items_returned`, `total`, `query_name`, `found`). 4xx responses are logged as
WARNING, 5xx as ERROR with the traceback. On Cloud Run these lines become structured Cloud Logging entries
(filter e.g. `jsonPayload.endpoint="trend" AND jsonPayload.found=false` for names users looked for that were not
scored) and errors are grouped by Error Reporting.
