"""Cleaning, engagement labeling and chunking for the peer-post index.

Pure Python (standard library only) so it can be unit-tested without Docker.
"""
import json
import math
import statistics
from datetime import datetime, timedelta, timezone

HISTORY_DAYS = 30   # window used for the author's "normal" engagement
MIN_HISTORY = 3     # need at least this many earlier posts to compute a label
MAX_CHARS = 1500    # posts longer than this are split into several chunks


def parse_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def load_jsonl(path):
    posts = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                posts.append(json.loads(line))
    return posts


def normalize_text(text):
    return " ".join(text.lower().split())


def clean_posts(raw_posts):
    """Keep original and quote posts in English; drop retweets, replies, empties, duplicates.

    Returns (kept_posts, stats) where stats counts why posts were dropped.
    """
    stats = {"input": len(raw_posts), "retweet": 0, "reply": 0, "non_english": 0,
             "empty": 0, "duplicate": 0, "kept": 0}
    kept, seen_ids, seen_text = [], set(), set()
    for post in raw_posts:
        text = (post.get("text") or "").strip()
        if post.get("is_retweet") or text.startswith("RT @"):
            stats["retweet"] += 1
        elif post.get("is_reply"):
            stats["reply"] += 1
        elif post.get("lang") != "en":
            stats["non_english"] += 1
        elif not text:
            stats["empty"] += 1
        elif post["id"] in seen_ids or normalize_text(text) in seen_text:
            stats["duplicate"] += 1
        else:
            seen_ids.add(post["id"])
            seen_text.add(normalize_text(text))
            kept.append({**post, "text": text})
    stats["kept"] = len(kept)
    kept.sort(key=lambda p: parse_time(p["created_at"]))
    return kept, stats


def add_engagement(posts):
    """E = likes + reposts + replies + quotes; log_e = log(1 + E)."""
    for p in posts:
        p["engagement"] = p["likes"] + p["reposts"] + p["replies"] + p["quotes"]
        p["log_e"] = math.log1p(p["engagement"])
    return posts


def add_labels(posts, history_days=HISTORY_DAYS, min_history=MIN_HISTORY):
    """y = log(1+E) minus the author's median log(1+E) over the previous 30 days.

    Removes the follower-count effect. y is None when the author has too little history.
    """
    by_author = {}
    for p in posts:
        by_author.setdefault(p["author"], []).append(p)
    for author_posts in by_author.values():
        author_posts.sort(key=lambda p: parse_time(p["created_at"]))
        for p in author_posts:
            t = parse_time(p["created_at"])
            lo = t - timedelta(days=history_days)
            history = [q["log_e"] for q in author_posts
                       if lo <= parse_time(q["created_at"]) < t]
            p["y"] = (p["log_e"] - statistics.median(history)) if len(history) >= min_history else None
    return posts


def chunk_post(post, max_chars=MAX_CHARS):
    """One post -> one chunk (one vector per post). Very long posts are split on word boundaries."""
    text = post["text"]
    if len(text) <= max_chars:
        return [(f"{post['id']}:0", text)]
    pieces, current = [], ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > max_chars:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        pieces.append(current)
    return [(f"{post['id']}:{i}", piece) for i, piece in enumerate(pieces)]


def make_metadata(post, chunk_index, data_version):
    """Chroma metadata values must be str/int/float/bool, so None labels are left out."""
    meta = {
        "post_id": post["id"],
        "chunk_index": chunk_index,
        "author": post["author"],
        "author_followers": int(post.get("author_followers", 0)),
        "created_at": post["created_at"],
        "created_ts": int(parse_time(post["created_at"]).timestamp()),
        "likes": post["likes"], "reposts": post["reposts"],
        "replies": post["replies"], "quotes": post["quotes"],
        "engagement": post["engagement"], "log_e": float(post["log_e"]),
        "has_media": bool(post.get("has_media", False)),
        "is_quote": bool(post.get("is_quote", False)),
        "has_label": post.get("y") is not None,
        "data_version": data_version,
    }
    if post.get("y") is not None:
        meta["y"] = float(post["y"])
    return meta
