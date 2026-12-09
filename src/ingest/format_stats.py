"""Format stats for the overview card "What resonates in your niche, by format".

Reads one snapshot's posts_flat.jsonl, runs the same cleaning and labelling as ingest (pipeline.py), and writes
aggregates only (counts and medians per post format, no post text) to a JSON file the web app ships as
src/frontend/src/data/niche-formats.json.

Usage (where the snapshot lives, e.g. on VM vantagex-ml):
    python3 format_stats.py /var/lib/vantagex/data/<snapshot>/posts_flat.jsonl --data-version <snapshot> -o out.json
"""
import argparse
import json
import math
import statistics
from datetime import datetime, timezone

import pipeline

# Display order of the formats; each post gets exactly one (first match wins, see post_format).
FORMATS = ["Video", "Image", "Text only", "Link", "Quote post"]


def post_format(post):
    """The one format a post counts under: quote first (also quote-with-media), then video, image, link, text."""
    if post.get("is_quote"):
        return "Quote post"
    media = post.get("media_type") or "none"
    if media == "video":
        return "Video"
    if media in ("photo", "mixed"):
        return "Image"
    if post.get("has_link"):
        return "Link"
    return "Text only"


def format_rows(posts):
    """Per format: labelled posts, median ratio to the author's usual (exp of median y), share above usual.

    Only posts with a label y count. Formats without labelled posts are left out. Rows keep FORMATS order
    re-sorted by median ratio, highest first, as the card draws them.
    """
    ys = {f: [] for f in FORMATS}
    for p in posts:
        if p.get("y") is not None:
            ys[post_format(p)].append(p["y"])
    rows = [
        {"format": f, "posts": len(v), "median_ratio": round(math.exp(statistics.median(v)), 3),
         "share_above": round(sum(1 for y in v if y > 0) / len(v), 3)}
        for f, v in ys.items() if v
    ]
    return sorted(rows, key=lambda r: r["median_ratio"], reverse=True)


def build(raw_posts, data_version, computed_at=None):
    """The niche-formats.json document for one snapshot: clean -> engagement -> label -> aggregate."""
    posts, stats = pipeline.clean_posts(raw_posts)
    pipeline.add_engagement(posts)
    pipeline.add_labels(posts)
    rows = format_rows(posts)
    return {
        "data_version": data_version,
        "computed_at": computed_at or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "note": "Aggregates only. Median engagement vs the author's usual (exp of the median label y) per post "
                "format, over labeled posts of the snapshot; computed with src/ingest/format_stats.py (same clean "
                "and label steps as ingest). Correlational: format is not randomized.",
        "posts_input": stats["input"],
        "posts_kept": stats["kept"],
        "authors": len({p["author"] for p in posts}),
        "posts_labeled": sum(r["posts"] for r in rows),
        "rows": rows,
    }


def main(argv=None):
    """CLI: read posts_flat.jsonl, write the aggregate JSON, print a one-line summary (no post text)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("posts_flat")
    ap.add_argument("--data-version", required=True)
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    doc = build(pipeline.load_jsonl(args.posts_flat), args.data_version)
    with open(args.out, "w") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    summary = ", ".join(f"{r['format']} {r['median_ratio']}x (n={r['posts']})" for r in doc["rows"])
    print(f"[format_stats] {doc['data_version']}: {doc['posts_kept']} kept, {doc['posts_labeled']} labeled; {summary}")


if __name__ == "__main__":
    main()
