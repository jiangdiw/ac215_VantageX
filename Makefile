.PHONY: run up down test test-crawl test-api lock sync-embedder clean crawl data-push data-pull frontend-install frontend-dev frontend-test frontend-build

# One command: build images, start Chroma, ingest the sample data, run the retrieval example.
run:
	docker compose build
	docker compose run --rm retrieve

up:
	docker compose up --build

down:
	docker compose down

test:
	python3 -m unittest discover -s tests -v

# ML API tests (in-memory Chroma, mock drafter)
test-api:
	cd src/api && uv run --group dev python -m unittest discover -s tests -t . -v

# crawl tests need the crawl environment (pydantic); uv creates it on first run
test-crawl:
	cd src/crawl && uv run python -m unittest discover -s tests -t . -v

# Create/refresh uv.lock for each container (commit the lock files)
lock:
	cd src/ingest && uv lock
	cd src/retrieve && uv lock
	cd src/crawl && uv lock
	cd src/api && uv lock

sync-embedder:
	cp src/ingest/embedder.py src/retrieve/embedder.py
	cp src/ingest/embedder.py src/api/app/embedder.py

# Also deletes the Chroma data volume
clean:
	docker compose down -v

# --- Data: crawl -> DVC -> GCS (see docs/data_workflow.md) ---
ACCOUNTS ?= data/accounts/bluesky_50.txt
CAP ?= 200

# Crawls Bluesky in the crawl container (public API, no login). Writes raw pages and post.v2 files
# under data/ (git-ignored). Example:
#   make crawl SNAPSHOT=20261029-bluesky SINCE=2026-06-28 UNTIL=2026-10-29
crawl:
	@test -n "$(SNAPSHOT)" -a -n "$(SINCE)" -a -n "$(UNTIL)" || \
		(echo "usage: make crawl SNAPSHOT=<name> SINCE=YYYY-MM-DD UNTIL=YYYY-MM-DD [ACCOUNTS=$(ACCOUNTS)] [CAP=$(CAP)]"; exit 1)
	docker compose run --rm crawl backfill \
		--accounts /$(ACCOUNTS) --since $(SINCE) --until $(UNTIL) --cap $(CAP) --snapshot $(SNAPSHOT)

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
