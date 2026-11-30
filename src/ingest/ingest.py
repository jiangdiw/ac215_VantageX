"""Ingestion container: raw posts -> clean -> label -> chunk -> embed -> Chroma (peer index)."""
import hashlib
import json
import os
import time

import chromadb

import pipeline
from embedder import collection_name, get_embedder


def connect(host, port, retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            client = chromadb.HttpClient(host=host, port=port)
            client.heartbeat()
            return client
        except Exception as exc:  # Chroma may still be starting
            print(f"[ingest] waiting for Chroma at {host}:{port} ({attempt}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    raise SystemExit(f"[ingest] could not reach Chroma at {host}:{port}")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    host = os.environ.get("CHROMA_HOST", "chroma")
    port = int(os.environ.get("CHROMA_PORT", "8000"))
    model = os.environ.get("EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
    data_path = os.environ.get("DATA_PATH", "/data/sample/sample_posts.jsonl")
    data_version = os.environ.get("DATA_VERSION", "sample-v0")
    out_dir = os.environ.get("OUTPUT_DIR", "/outputs")
    batch_size = int(os.environ.get("BATCH_SIZE", "64"))

    print(f"[ingest] data={data_path} version={data_version} embed_model={model}", flush=True)
    raw = pipeline.load_jsonl(data_path)
    posts, stats = pipeline.clean_posts(raw)
    pipeline.add_engagement(posts)
    pipeline.add_labels(posts)
    print(f"[ingest] cleaning stats: {stats}", flush=True)

    ids, docs, metas = [], [], []
    for post in posts:
        for i, (chunk_id, text) in enumerate(pipeline.chunk_post(post)):
            ids.append(chunk_id)
            docs.append(text)
            metas.append(pipeline.make_metadata(post, i, data_version))
    labeled = sum(1 for p in posts if p.get("y") is not None)
    print(f"[ingest] {len(posts)} posts -> {len(ids)} chunks ({labeled} posts have a label y)", flush=True)

    embedder = get_embedder(model)
    client = connect(host, port)
    name = collection_name(model)
    if os.environ.get("RESET_COLLECTION") == "1":
        # Replacing a snapshot: drop the old vectors so posts from earlier accounts do not stay in the index.
        try:
            client.delete_collection(name)
            print(f"[ingest] RESET_COLLECTION=1: dropped collection '{name}'", flush=True)
        except Exception as exc:  # collection did not exist yet
            print(f"[ingest] RESET_COLLECTION=1: nothing to drop ({exc})", flush=True)
    collection = client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"})
    for start in range(0, len(ids), batch_size):
        end = start + batch_size
        vectors = embedder.embed_documents(docs[start:end])
        collection.upsert(ids=ids[start:end], embeddings=vectors,
                          documents=docs[start:end], metadatas=metas[start:end])
        print(f"[ingest] upserted {min(end, len(ids))}/{len(ids)}", flush=True)

    count = collection.count()
    print(f"[ingest] collection '{name}' now holds {count} vectors", flush=True)

    os.makedirs(out_dir, exist_ok=True)
    report = {"data_path": data_path, "data_version": data_version,
              "data_sha256": sha256_of(data_path), "embed_model": model,
              "collection": name, "cleaning": stats, "chunks": len(ids),
              "posts_with_label": labeled, "collection_count": count}
    with open(os.path.join(out_dir, "ingest_report.json"), "w") as f:
        json.dump(report, f, indent=2)
    print("[ingest] done", flush=True)


if __name__ == "__main__":
    main()
