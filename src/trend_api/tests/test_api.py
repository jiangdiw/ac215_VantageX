"""Trend API tests on a synthetic trends.json (no collected data).

Contains Integration tests (TestClient requests served by the real TrendStore reading a real temp file, nothing faked),
one Isolation test (the store is stubbed to raise) and one Unit test (logs.trace_field).

Run from the repo root: make test-trend-api
"""
import json
import logging
import os

import pytest
from fastapi.testclient import TestClient

from app import logs
from app.main import app
from app.store import TrendStore

WEEKS = [f"2026-10-{d:02d}" for d in (5, 12, 19, 26)]


def item(rank, name, display, source, weeks_ago, score):
    """Build one scored trend entry (rank, name, source, weeks_ago, lasting_score, reasons) in the trends.v1 item layout."""
    return {"rank": rank, "name": name, "display": display, "source": source, "detected_week": "2026-10-12",
            "weeks_ago": weeks_ago, "lasting_score": score, "burst_z": 4.2, "n_sources_last_4_weeks": 2,
            "sources_last_4_weeks": ["arxiv", "github"],
            "reasons": [{"feature": "n_sources_cross", "label": "mentioned on many sources in the last 4 weeks",
                         "effect": "raises", "contribution": 0.4}]}


def doc(as_of="2026-11-02"):
    """Build a synthetic trends.v1 document: SparseRL (arxiv + github), TabZoo and WMT26 (new this week), plus SparseRL's weekly series."""
    items = [item(1, "sparserl", "SparseRL", "arxiv", 3, 0.81),
             item(2, "sparserl", "SparseRL", "github", 2, 0.74),
             item(3, "tabzoo", "TabZoo", "github", 0, 0.52),
             item(4, "wmt26", "WMT26", "arxiv", 0, 0.12)]
    return {"meta": {"schema": "trends.v1", "as_of_week": as_of, "data_version": "test0001",
                     "features_version": "features.v2", "model": {"version": "lasting.v1"},
                     "series_weeks": WEEKS, "score_note": "ranking score"},
            "items": items, "series": {"sparserl": {"arxiv": [0, 3, 5, 6], "github": [0, 0, 2, 4]}}}


@pytest.fixture()
def client(tmp_path):
    """Fixture: write doc() to a temp trends.json, load it into a TrendStore with no refresh delay, and yield (TestClient, path)."""
    path = tmp_path / "trends.json"
    path.write_text(json.dumps(doc()))
    app.state.store = TrendStore(str(path), refresh_seconds=0)
    with TestClient(app) as c:
        yield c, path
    del app.state.store


def test_health_reports_the_loaded_version(client):
    """Integration test: GET /health returns the loaded file's versions and item count and sets an x-request-id header.
    Checks as_of_week, data_version, model_version and items, read through the real TrendStore from a temp trends.json.
    Why: lets operators confirm which trends file and model are live, and that request ids are attached for log tracing."""
    c, _ = client
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "as_of_week": "2026-11-02", "data_version": "test0001",
                        "model_version": "lasting.v1", "items": 4, "detail": None}
    assert r.headers["x-request-id"]


def test_health_is_503_without_a_file(tmp_path):
    """Integration test: GET /health and GET /trends both return 503 when the trends file does not exist.
    Why: Cloud Run/readiness checks must see the service as not ready instead of it serving empty or crashing with 500."""
    app.state.store = TrendStore(str(tmp_path / "missing.json"))
    try:
        with TestClient(app) as c:
            assert c.get("/health").status_code == 503
            assert c.get("/trends").status_code == 503
    finally:
        del app.state.store


def test_lasting_view_lists_each_name_once_best_first(client):
    """Integration test: The default 'lasting' view of /trends lists each name once, best score first.
    3 of 4 items are returned, and SparseRL keeps its top (arxiv) entry.
    Why: a name found on several sources must not show up as duplicates in the main ranked list."""
    c, _ = client
    body = c.get("/trends").json()
    assert body["view"] == "lasting" and body["total"] == 3
    assert [i["display"] for i in body["items"]] == ["SparseRL", "TabZoo", "WMT26"]
    assert body["items"][0]["source"] == "arxiv"


def test_filters_and_paging(client):
    """Integration test: The /trends query parameters view, source, min_score, limit and offset filter and page the list correctly.
    Why: guards every query parameter of /trends that the frontend uses for filtering and pagination."""
    c, _ = client
    assert [i["name"] for i in c.get("/trends?view=new").json()["items"]] == ["tabzoo", "wmt26"]
    assert [i["source"] for i in c.get("/trends?view=all&source=github").json()["items"]] == ["github", "github"]
    assert c.get("/trends?min_score=0.5").json()["total"] == 2
    page = c.get("/trends?view=all&limit=2&offset=1").json()
    assert page["total"] == 4 and [i["rank"] for i in page["items"]] == [2, 3]


@pytest.mark.parametrize("query", ["/trends?limit=0", "/trends?limit=101", "/trends?view=hot",
                                   "/trends?source=bluesky", "/trends?min_score=2"])
def test_bad_parameters_are_rejected(client, query):
    """Integration test: Out-of-range or unknown /trends query values return 422.
    Covers limit 0/101, view=hot, source=bluesky and min_score=2.
    Why: invalid input must be rejected by validation instead of silently returning wrong or unbounded results."""
    c, _ = client
    assert c.get(query).status_code == 422


def test_name_lookup_is_case_insensitive_and_returns_counts(client):
    """Integration test: GET /trends/{name} matches names case-insensitively and returns all entries and weekly doc counts.
    /trends/SPARSERL finds SparseRL with best score 0.81; a name with no series gets weekly_docs {}.
    Why: users type names in any case, and the detail chart needs the series to line up with series_weeks."""
    c, _ = client
    r = c.get("/trends/SPARSERL")
    assert r.status_code == 200
    body = r.json()
    assert body["display"] == "SparseRL" and body["best_score"] == 0.81
    assert [e["source"] for e in body["entries"]] == ["arxiv", "github"]
    assert body["series_weeks"] == WEEKS and body["weekly_docs"]["arxiv"] == [0, 3, 5, 6]
    assert c.get("/trends/TabZoo").json()["weekly_docs"] == {}


def test_unknown_name_is_404(client):
    """Integration test: GET /trends/{name} for an unknown name returns 404 with the as_of_week in the error detail.
    Why: unknown names need a clear not-found error that says which snapshot was searched, not a 500 or empty body."""
    c, _ = client
    r = c.get("/trends/NotAName")
    assert r.status_code == 404 and "2026-11-02" in r.json()["detail"]


def test_meta_and_openapi_docs(client):
    """Integration test: GET /meta returns the file's meta and /openapi.json documents all four endpoints.
    Why: keeps the API self-documenting and makes sure no endpoint is dropped from the published spec."""
    c, _ = client
    assert c.get("/meta").json()["schema"] == "trends.v1"
    spec = c.get("/openapi.json").json()
    assert {"/health", "/meta", "/trends", "/trends/{name}"} <= set(spec["paths"])


def test_new_file_is_picked_up_without_restart(client):
    """Integration test: After trends.json is rewritten with a newer mtime, /health reports the new as_of_week.
    Why: the weekly job replaces the file in place; the API must hot-reload it without a redeploy or restart."""
    c, path = client
    path.write_text(json.dumps(doc(as_of="2026-11-09")))
    os.utime(path, ns=(10**18, 10**18))           # make sure the modification time changes
    assert c.get("/health").json()["as_of_week"] == "2026-11-09"


def test_bad_new_file_keeps_serving_the_last_good_one(client):
    """Integration test: When the new trends.json is invalid, /health keeps the old as_of_week and reports the failed reload.
    status stays 'ok' and detail contains 'last reload failed'.
    Why: a broken upload must not take the service down; it keeps the last good snapshot and surfaces the error."""
    c, path = client
    path.write_text("{not json")
    os.utime(path, ns=(2 * 10**18, 2 * 10**18))
    r = c.get("/health").json()
    assert r["status"] == "ok" and r["as_of_week"] == "2026-11-02" and "last reload failed" in r["detail"]


def test_each_request_writes_one_structured_log_line(client, caplog):
    """Integration test: One GET /trends request writes exactly one structured JSON 'request' log line.
    The line has severity, endpoint, items_returned and httpRequest.
    Why: Cloud Logging dashboards and alerts rely on one structured line per request with these fields."""
    c, _ = client
    with caplog.at_level(logging.INFO, logger="vantagex.trend_api"):
        c.get("/trends?view=new", headers={"user-agent": "pytest"})
    lines = [r for r in caplog.records if getattr(r, "fields", {}).get("event") == "request"]
    assert len(lines) == 1
    entry = json.loads(logs.JsonFormatter().format(lines[0]))
    assert entry["severity"] == "INFO" and entry["endpoint"] == "trends" and entry["items_returned"] == 2
    assert entry["httpRequest"]["status"] == 200 and entry["httpRequest"]["requestUrl"] == "/trends?view=new"


def test_errors_are_logged_with_traceback(client, caplog, monkeypatch):
    """Isolation test: When a stubbed store raises, the request returns 500 and an ERROR log line holds the message and traceback.
    The error line also carries httpRequest status 500.
    Why: unhandled errors must be debuggable from Cloud Logging, not only show up as a bare 500."""
    c, _ = client

    def boom():
        """Stand-in for TrendStore.get that always fails, to simulate an unexpected server error."""
        raise RuntimeError("store exploded")
    monkeypatch.setattr(app.state.store, "get", boom)
    with caplog.at_level(logging.INFO, logger="vantagex.trend_api"):
        r = TestClient(app, raise_server_exceptions=False).get("/trends")
    assert r.status_code == 500
    errors = [json.loads(logs.JsonFormatter().format(rec)) for rec in caplog.records if rec.levelno >= logging.ERROR]
    assert any("store exploded" in e["message"] and "Traceback" in e["message"] for e in errors)
    assert any(e.get("httpRequest", {}).get("status") == 500 for e in errors)


def test_trace_header_is_linked_when_the_project_is_known(monkeypatch):
    """Unit test: trace_field builds a Cloud Trace field from X-Cloud-Trace-Context only when GOOGLE_CLOUD_PROJECT is set.
    Why: links logs to Cloud Run request traces in production without writing a broken trace field when run locally."""
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj")
    assert logs.trace_field("abc123/1;o=1") == {"logging.googleapis.com/trace": "projects/proj/traces/abc123"}
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    assert logs.trace_field("abc123/1;o=1") == {}
