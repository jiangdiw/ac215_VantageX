.PHONY: run up down test lock sync-embedder clean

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

# Create/refresh uv.lock for each container (commit the lock files)
lock:
	cd src/ingest && uv lock
	cd src/retrieve && uv lock

sync-embedder:
	cp src/ingest/embedder.py src/retrieve/embedder.py

# Also deletes the Chroma data volume
clean:
	docker compose down -v
