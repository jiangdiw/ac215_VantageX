.PHONY: run up down test test-crawl lock sync-embedder clean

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

# crawl tests need the crawl environment (pydantic); uv creates it on first run
test-crawl:
	cd src/crawl && uv run python -m unittest discover -s tests -t . -v

# Create/refresh uv.lock for each container (commit the lock files)
lock:
	cd src/ingest && uv lock
	cd src/retrieve && uv lock
	cd src/crawl && uv lock

sync-embedder:
	cp src/ingest/embedder.py src/retrieve/embedder.py

# Also deletes the Chroma data volume
clean:
	docker compose down -v
