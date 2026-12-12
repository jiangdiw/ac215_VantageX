
.PHONY: run up down lint test-catalog test-e2e test test-ingest-retrieve test-cross test-crawl test-collect test-trends test-trend-api test-api lock collect-backfill collect-daily collect-freeze collect-check trends-push trends-features trends-categorize trends-train trends-score trend-api-dev trends-image trend-api-image trends-vertex-job trends-pipeline trend-api-deploy sync-embedder clean crawl data-push data-pull frontend-install frontend-dev frontend-test frontend-build web-image k8s-setup k8s-deploy k8s-status k8s-scale


# One command: build images, start Chroma, ingest the sample data, run the retrieval example.
run:
	docker compose build
	docker compose run --rm retrieve

up:
	docker compose up --build

down:
	docker compose down

# Every Python component's tests (the frontend: make frontend-test; components connected: make test-cross)
test: test-api test-trend-api test-trends test-collect test-crawl test-ingest-retrieve

# ingest / retrieve container tests (tests/ at the repo root; plain python3, no environment needed)
test-ingest-retrieve:
	python3 -m unittest discover -s tests -v

# Python lint, same rules and flake8 version as CI (config in .flake8)
lint:
	uvx flake8==7.1.1 src tests
	python3 scripts/check_test_labels.py src tests
	python3 scripts/test_catalog.py --check

# Browser end-to-end tests (Playwright, real Chromium) against the whole app: a throwaway Postgres container, the trend
# API, Chroma + ingest + ML API and the web app's production build (tests/e2e/run_e2e.py). Needs Docker, uv, Node 22.
E2E_PG_PORT ?= 55432
test-e2e:
	docker rm -f vantagex-e2e-pg >/dev/null 2>&1 || true
	docker run -d --rm --name vantagex-e2e-pg -e POSTGRES_PASSWORD=postgres -p $(E2E_PG_PORT):5432 postgres:16
	npx --prefix src/frontend playwright install chromium
	DATABASE_URL=postgres://postgres:postgres@127.0.0.1:$(E2E_PG_PORT)/postgres python3 tests/e2e/run_e2e.py; \
		code=$$?; docker rm -f vantagex-e2e-pg >/dev/null; exit $$code

# Regenerate docs/test_catalog.md (every test, its file, type and summary) after adding or changing tests
test-catalog:
	python3 scripts/test_catalog.py

# Cross-component tests: trend model -> trend API -> frontend, ingest -> Chroma -> ML API -> frontend (needs uv; Node 22 for the frontend half)
test-cross:
	python3 -m unittest discover -s tests/cross_component -t tests/cross_component -v

# trend API tests (synthetic trends.json)
test-trend-api:
	cd src/trend_api && uv run --python 3.12 pytest -q

# ML API tests (in-memory Chroma, mock drafter)
test-api:
	cd src/api && uv run --group dev python -m unittest discover -s tests -t . -v

# crawl tests need the crawl environment (pydantic); uv creates it on first run
test-crawl:
	cd src/crawl && uv run python -m unittest discover -s tests -t . -v

# collect tests use only the standard library (no environment needed)
test-collect:
	cd src/collect && python3 -m unittest discover -b -s . -t . -p "test_*.py"

# trend model features (src/trends): synthetic data only
test-trends:
	cd src/trends && uv run --python 3.12 pytest -q

# Create/refresh uv.lock for each container (commit the lock files)
lock:
	cd src/ingest && uv lock
	cd src/retrieve && uv lock
	cd src/crawl && uv lock
	cd src/collect && uv lock
	cd src/trend_api && uv lock
	cd src/api && uv lock
	cd src/trends && uv lock

sync-embedder:
	cp src/ingest/embedder.py src/retrieve/embedder.py
	cp src/ingest/embedder.py src/api/app/embedder.py

# Also deletes the Chroma data volume
clean:
	docker compose down -v

# --- Data: crawl -> DVC -> GCS (see docs/data_workflow.md) ---
ACCOUNTS ?= data/accounts/researchers_v4.txt
CAP ?= 200

# Crawls Bluesky in the crawl container (public API, no login). Writes raw pages and post.v2 files
# under data/ (git-ignored). Example:
#   make crawl SNAPSHOT=20261029-bluesky SINCE=2026-06-28 UNTIL=2026-10-29
crawl:
	@test -n "$(SNAPSHOT)" -a -n "$(SINCE)" -a -n "$(UNTIL)" || \
		(echo "usage: make crawl SNAPSHOT=<name> SINCE=YYYY-MM-DD UNTIL=YYYY-MM-DD [ACCOUNTS=$(ACCOUNTS)] [CAP=$(CAP)]"; exit 1)
	docker compose run --rm crawl backfill \
		--accounts /$(ACCOUNTS) --since $(SINCE) --until $(UNTIL) --cap $(CAP) --snapshot $(SNAPSHOT)

# --- Trend data collection (src/collect; see src/collect/README.md) ---
# Needs GITHUB_TOKEN (and BSKY_IDENTIFIER / BSKY_APP_PASSWORD for Bluesky) in your shell or a git-ignored .env.
# Extra flags go in ARGS, e.g.  make collect-backfill ARGS="--source arxiv --since 2025-11-01"
collect-backfill:
	docker compose run --rm collect backfill $(ARGS)

collect-daily:
	docker compose run --rm collect daily $(ARGS)

# Weekly: write a new immutable data version (data/trends_store/frozen/<snapshot>/)
collect-freeze:
	docker compose run --rm collect freeze $(ARGS)

collect-check:
	docker compose run --rm collect check $(ARGS)

# Track one frozen version with DVC (this pins it in git). Example:
#   make trends-push SNAPSHOT=20261108 FROM=cloud    # a weekly version made by the cloud job
#   make trends-push SNAPSHOT=20261102               # a version in the local data/trends_store
# Trend model (src/trends; see src/trends/README.md). Example, after dvc pull data/trends-20261102.dvc:
#   make trends-features SNAPSHOT=20261102   # outputs/trends/<SNAPSHOT>/features + features-null0..4 (~4 min)
#   make trends-categorize SNAPSHOT=20261102 # outputs/trends/<SNAPSHOT>/categories: name categories, local LLM
#   make trends-train SNAPSHOT=20261102      # outputs/trends/<SNAPSHOT>/model; logs to W&B (offline without a key)
#   make trends-score SNAPSHOT=20261102      # outputs/trends/<SNAPSHOT>/trends.json: scores served by src/trend_api
#   make trends-train SNAPSHOT=20261102 ARGS="--feature-set cross_name_cat --categories outputs/trends/20261102/categories"
TRENDS = PYTHONPATH=src/trends uv run --project src/trends --python 3.12 --extra track python -m trends
NULL_SEEDS ?= 0 1 2 3 4
trends-features:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-features SNAPSHOT=<name> [DATA=gs://...]"; exit 1)
	$(TRENDS) features --data $(or $(DATA),data/trends/$(SNAPSHOT)) --out outputs/trends/$(SNAPSHOT)/features $(ARGS)
	for s in $(NULL_SEEDS); do \
		$(TRENDS) features --data $(or $(DATA),data/trends/$(SNAPSHOT)) \
			--out outputs/trends/$(SNAPSHOT)/features-null$$s --null-seed $$s $(ARGS) & \
	done; wait

trends-categorize:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-categorize SNAPSHOT=<name>"; exit 1)
	PYTHONPATH=src/trends uv run --project src/trends --python 3.12 --extra llm python -m trends categorize \
		--data $(or $(DATA),data/trends/$(SNAPSHOT)) --out outputs/trends/$(SNAPSHOT)/categories \
		--features outputs/trends/$(SNAPSHOT)/features $(foreach s,$(NULL_SEEDS),outputs/trends/$(SNAPSHOT)/features-null$(s)) $(ARGS)

trends-train:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-train SNAPSHOT=<name>"; exit 1)
	mkdir -p outputs/wandb
	if [ -f .env ]; then set -a; . ./.env; set +a; fi; \
	WANDB_DIR=outputs/wandb $(TRENDS) train --features outputs/trends/$(SNAPSHOT)/features \
		--null $(foreach s,$(NULL_SEEDS),outputs/trends/$(SNAPSHOT)/features-null$(s)) \
		--out outputs/trends/$(SNAPSHOT)/model $(ARGS)

trends-score:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-score SNAPSHOT=<name>"; exit 1)
	$(TRENDS) score --features outputs/trends/$(SNAPSHOT)/features --model outputs/trends/$(SNAPSHOT)/model \
		--out outputs/trends/$(SNAPSHOT)/trends.json $(ARGS)

# Trend API on :8081 serving outputs/trends/<SNAPSHOT>/trends.json (make trends-score first)
trend-api-dev:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trend-api-dev SNAPSHOT=<name>"; exit 1)
	cd src/trend_api && TRENDS_JSON=../../outputs/trends/$(SNAPSHOT)/trends.json \
		uv run --python 3.12 uvicorn app.main:app --port 8081 --no-access-log

# Cloud (src/trends/vertex, docs/infrastructure.md). Images are tagged with the current git commit.
TAG ?= $(shell git rev-parse --short HEAD)
REGISTRY = us-central1-docker.pkg.dev/vantagex-ac-215/vantagex
TRENDS_SUBMIT = cd src/trends && uv run --python 3.12 --group pipeline python vertex/submit.py
trends-image:
	sh src/trends/vertex/cloud_build.sh src --config src/trends/cloudbuild.yaml --substitutions=_TAG=$(TAG)
trend-api-image:
	sh src/trends/vertex/cloud_build.sh src/trend_api --tag $(REGISTRY)/trend-api:$(TAG)
trends-vertex-job:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-vertex-job SNAPSHOT=<name> [ARGS=--dry-run]"; exit 1)
	$(TRENDS_SUBMIT) job --snapshot $(SNAPSHOT) --tag $(TAG) $(ARGS)
trends-pipeline:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-pipeline SNAPSHOT=<name> [ARGS=--dry-run|--no-publish]"; exit 1)
	$(TRENDS_SUBMIT) pipeline --snapshot $(SNAPSHOT) --tag $(TAG) $(ARGS)
# Submit the pipeline for the newest frozen data version unless it was submitted before (what the Cloud Run Job
# trends-retrain runs). ARGS=--dry-run only prints the decision; needs WANDB_ENTITY and an image built for TAG.
trends-retrain:
	cd src/trends && uv run --python 3.12 --group pipeline --extra gcs python vertex/retrain.py --tag $(TAG) $(ARGS)
# Deploy the Cloud Run Job trends-retrain and its daily trigger. Read deploy/trends/deploy-retrain.sh first and run it
# one step at a time: make trends-retrain-deploy STEP=build, then iam, job, schedule.
trends-retrain-deploy:
	@test -n "$(STEP)" || (echo "usage: make trends-retrain-deploy STEP=build|iam|job|schedule|all [TAG=<image tag>]"; exit 1)
	TAG=$(TAG) deploy/trends/deploy-retrain.sh $(STEP)
trend-api-deploy:
	gcloud run deploy vantagex-trend-api --region us-central1 --image $(REGISTRY)/trend-api:$(TAG) \
		--service-account vantagex-trend-api@vantagex-ac-215.iam.gserviceaccount.com \
		--set-env-vars TRENDS_JSON=gs://vantagex-ac215-data/trends/serving/latest/trends.json,GOOGLE_CLOUD_PROJECT=vantagex-ac-215 \
		--cpu 1 --memory 512Mi --min-instances 0 --max-instances 2 --allow-unauthenticated \
		--labels app=vantagex,component=trend-api

trends-push:
	@test -n "$(SNAPSHOT)" || (echo "usage: make trends-push SNAPSHOT=<name>"; exit 1)
	if [ "$(FROM)" = "cloud" ]; then \
		mkdir -p data/trends && gcloud storage cp -r gs://vantagex-ac215-data/trends/frozen/$(SNAPSHOT) data/trends/; \
	else \
		docker compose run --rm collect export --snapshot $(SNAPSHOT) --dest /data/trends/$(SNAPSHOT); \
	fi
	dvc add data/trends/$(SNAPSHOT)
	mv data/trends/$(SNAPSHOT).dvc data/trends-$(SNAPSHOT).dvc
	sed -i.bak "s#path: '\{0,1\}$(SNAPSHOT)'\{0,1\}\$$#path: trends/$(SNAPSHOT)#" data/trends-$(SNAPSHOT).dvc && rm data/trends-$(SNAPSHOT).dvc.bak
	dvc push data/trends-$(SNAPSHOT).dvc
	@echo "Next: add a row to data/DATA_VERSION.md, then git add data/trends-$(SNAPSHOT).dvc && git commit"

# Track one snapshot: hash data/raw/<snap> and data/canonical/<snap>, move the pointers to data/,
# then upload. Example: make data-push SNAPSHOT=20261029-bluesky-api
data-push:
	@test -n "$(SNAPSHOT)" || (echo "usage: make data-push SNAPSHOT=<name>"; exit 1)
	dvc add data/raw/$(SNAPSHOT) data/canonical/$(SNAPSHOT)
	mv data/raw/$(SNAPSHOT).dvc data/raw-$(SNAPSHOT).dvc
	mv data/canonical/$(SNAPSHOT).dvc data/canonical-$(SNAPSHOT).dvc
	sed -i.bak "s#path: $(SNAPSHOT)#path: raw/$(SNAPSHOT)#" data/raw-$(SNAPSHOT).dvc && rm data/raw-$(SNAPSHOT).dvc.bak
	sed -i.bak "s#path: $(SNAPSHOT)#path: canonical/$(SNAPSHOT)#" data/canonical-$(SNAPSHOT).dvc && rm data/canonical-$(SNAPSHOT).dvc.bak
	dvc push data/raw-$(SNAPSHOT).dvc data/canonical-$(SNAPSHOT).dvc
	@echo "Next: git add data/raw-$(SNAPSHOT).dvc data/canonical-$(SNAPSHOT).dvc && git commit"

# Download the data version referenced by the current commit.
data-pull:
	dvc pull

# --- Frontend (Next.js, src/frontend; see src/frontend/README.md) ---
frontend-install:
	npm --prefix src/frontend ci

frontend-dev:
	npm --prefix src/frontend run dev

# Unit tests + lint
frontend-test:
	npm --prefix src/frontend test
	npm --prefix src/frontend run lint

frontend-build:
	npm --prefix src/frontend run build

# --- Kubernetes (GKE cluster vantagex-gke, namespace vantagex; manifests in deploy/k8s; see docs/ms5/kubernetes.md) ---
K8S_NS = vantagex
WEB_TAG ?=
TREND_API_TAG ?=

web-image:
	sh src/trends/vertex/cloud_build.sh src/frontend --tag $(REGISTRY)/web:$(TAG)

# One-time: cluster, public address, Workload Identity, secrets
k8s-setup:
	sh deploy/k8s/setup.sh

# Applies deploy/k8s and waits for the rollout. WEB_TAG / TREND_API_TAG override the tags in kustomization.yaml.
k8s-deploy:
	kubectl apply -k deploy/k8s
	@test -z "$(WEB_TAG)" || kubectl -n $(K8S_NS) set image deployment/web web=$(REGISTRY)/web:$(WEB_TAG)
	@test -z "$(TREND_API_TAG)" || kubectl -n $(K8S_NS) set image deployment/trend-api trend-api=$(REGISTRY)/trend-api:$(TREND_API_TAG)
	kubectl -n $(K8S_NS) rollout status deployment/trend-api --timeout=300s
	kubectl -n $(K8S_NS) rollout status deployment/web --timeout=300s

k8s-status:
	kubectl -n $(K8S_NS) get deployments,pods,services -o wide

# make k8s-scale REPLICAS=4 [DEPLOYMENT=web]
k8s-scale:
	@test -n "$(REPLICAS)" || (echo "usage: make k8s-scale REPLICAS=<n> [DEPLOYMENT=web]"; exit 1)
	kubectl -n $(K8S_NS) scale deployment/$(or $(DEPLOYMENT),web) --replicas=$(REPLICAS)
	kubectl -n $(K8S_NS) rollout status deployment/$(or $(DEPLOYMENT),web) --timeout=300s

