"""Retrieval container: query -> embed -> top-k similar peer posts (+ knn performance feature)."""
import argparse
import os
import time
from datetime import datetime, timedelta, timezone

import chromadb

from embedder import collection_name, get_embedder
from knn import knn_feature


def connect(host, port, retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            client = chromadb.HttpClient(host=host, port=port)
            client.heartbeat()
            return client
        except Exception as exc:
            print(f"[retrieve] waiting for Chroma ({attempt}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    raise SystemExit("[retrieve] could not reach Chroma")


def short(text, n=110):
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default=os.environ.get("QUERY", "LLM-as-judge reliability"))
    parser.add_argument("--k", type=int, default=int(os.environ.get("TOP_K", "5")))
    parser.add_argument("--asof", default=os.environ.get("RETRIEVE_ASOF", "2026-10-01T00:00:00+00:00"),
                        help="reference time for the 30-day knn window")
    args = parser.parse_args()

    host = os.environ.get("CHROMA_HOST", "chroma")
    port = int(os.environ.get("CHROMA_PORT", "8000"))
    model = os.environ.get("EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
    out_dir = os.environ.get("OUTPUT_DIR", "/outputs")

    embedder = get_embedder(model)
    collection = connect(host, port).get_collection(collection_name(model))
    q_vec = embedder.embed_queries([args.query])

    # 1) Top-k most similar posts (the retrieved context)
    res = collection.query(query_embeddings=q_vec, n_results=args.k)
    rows = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        rows.append({"sim": 1.0 - dist, "doc": doc, "meta": meta})

    # 2) knn feature: similar *labeled* posts from the 30 days before --asof
    asof = datetime.fromisoformat(args.asof)
    lo, hi = int((asof - timedelta(days=30)).timestamp()), int(asof.timestamp())
    where = {"$and": [{"has_label": True}, {"created_ts": {"$gte": lo}}, {"created_ts": {"$lt": hi}}]}
    nn = collection.query(query_embeddings=q_vec, n_results=20, where=where)
    pairs = [(1.0 - d, m.get("y")) for m, d in zip(nn["metadatas"][0], nn["distances"][0])]
    feature, n_used = knn_feature(pairs, k=20)

    lines = [f"# Retrieval example", "",
             f"- **Query:** `{args.query}`",
             f"- **Embedding model:** `{model}`  |  **top-k:** {args.k}",
             f"- **knn window:** 30 days before {args.asof}", "",
             "## Retrieved context", "",
             "| rank | similarity | author | date | y | text |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        m = r["meta"]
        y = f"{m['y']:+.2f}" if "y" in m else "n/a"
        lines.append(f"| {i} | {r['sim']:.3f} | {m['author']} | {m['created_at'][:10]} | {y} | {short(r['doc'])} |")
    knn_text = "n/a (no labeled neighbors in window)" if feature is None else f"{feature:+.3f} (from {n_used} similar posts)"
    lines += ["", f"## knn(x) feature", "", f"Similarity-weighted mean y of similar recent posts: **{knn_text}**", ""]
    report = "\n".join(lines)
    print(report, flush=True)

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "retrieval_example.md"), "w") as f:
        f.write(report)
    print(f"[retrieve] wrote {os.path.join(out_dir, 'retrieval_example.md')}", flush=True)


if __name__ == "__main__":
    main()
