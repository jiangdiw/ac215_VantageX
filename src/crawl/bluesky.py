"""Bluesky post.v2: record model, adapter from app.bsky.feed.defs#postView, and the flat row ingest reads.

Field names follow the Bluesky HTTP API reference (https://endpoints.bsky.app): postView carries
uri, cid, author, record, embed, indexedAt and the count fields likeCount, repostCount,
replyCount, quoteCount and bookmarkCount. Replies and reposts are filtered out by the crawler.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

SCHEMA_VERSION = "post.v2"
ADAPTER_VERSION = "bluesky.1"
SOURCE = "bluesky"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metrics(_Model):
    like_count: int = 0
    repost_count: int = 0
    reply_count: int = 0
    quote_count: int = 0
    bookmark_count: int = 0


class AuthorInfo(_Model):
    did: str
    handle: str | None = None
    display_name: str | None = None
    followers_count: int | None = None
    follows_count: int | None = None
    posts_count: int | None = None


class CollectionInfo(_Model):
    source: Literal["bluesky"] = "bluesky"
    endpoint: str
    observed_at: AwareDatetime
    window_start: str
    window_end: str
    cap_per_account: int
    adapter_version: str = ADAPTER_VERSION


class PostRecordV2(_Model):
    schema_version: Literal["post.v2"] = "post.v2"
    uri: str
    cid: str
    did: str
    handle: str | None = None
    text: str
    created_at: AwareDatetime | None = None
    indexed_at: AwareDatetime | None = None
    langs: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)
    embed_type: str = "none"
    quoted_uri: str | None = None
    metrics: Metrics = Field(default_factory=Metrics)
    author: AuthorInfo
    collection: CollectionInfo


# ------------------------------------------------------------------ helpers

def parse_ts(value: str | None) -> datetime | None:
    """ISO-8601 timestamp from the API (trailing 'Z' allowed) -> aware datetime."""
    if not value:
        return None
    # Bluesky sometimes returns nanosecond fractions (9 digits); fromisoformat accepts at most 6.
    value = re.sub(r"(\.\d{6})\d+", r"\1", value.replace("Z", "+00:00"))
    return datetime.fromisoformat(value)


def is_repost(item: dict[str, Any]) -> bool:
    """Feed items that are reposts carry a 'reason' (reasonRepost)."""
    return bool(item.get("reason"))


def is_reply(item: dict[str, Any]) -> bool:
    return bool(item.get("post", {}).get("record", {}).get("reply"))


_EMBED_NAMES = {"images", "video", "external", "record", "recordWithMedia"}


def embed_type(embed: dict[str, Any] | None) -> str:
    """'app.bsky.embed.images#view' -> 'images'. Unknown or missing embeds -> 'none'."""
    if not embed:
        return "none"
    name = embed.get("$type", "").split("#", 1)[0].rsplit(".", 1)[-1]
    return name if name in _EMBED_NAMES else "none"


def quoted_uri(embed: dict[str, Any] | None) -> str | None:
    """URI of the quoted post, when the embed is a quote (plain or with media)."""
    kind = embed_type(embed)
    if kind == "record":
        rec = embed.get("record", {})
    elif kind == "recordWithMedia":
        rec = embed.get("record", {}).get("record", {})
    else:
        return None
    if isinstance(rec, dict) and rec.get("$type", "").endswith("#viewRecord"):
        return rec.get("uri")
    return None


def facets(record: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Hashtags and link URLs from the rich-text facets of a post record."""
    tags: list[str] = []
    links: list[str] = []
    for facet in record.get("facets") or []:
        for feature in facet.get("features") or []:
            kind = feature.get("$type", "")
            if kind.endswith("#tag") and feature.get("tag"):
                tags.append(feature["tag"])
            elif kind.endswith("#link") and feature.get("uri"):
                links.append(feature["uri"])
    return tags, links


# ------------------------------------------------------------------ adapter

def adapt(
    item: dict[str, Any],
    *,
    observed_at: datetime,
    endpoint: str,
    window_start: str,
    window_end: str,
    cap: int,
    profile: dict[str, Any] | None = None,
) -> PostRecordV2:
    """Map one getAuthorFeed item to a post.v2 record. Raises if a required field is missing."""
    post = item["post"]
    record = post.get("record", {})
    author = post.get("author", {})
    embed = post.get("embed")

    tags, links = facets(record)
    if embed_type(embed) == "external":
        ext_uri = (embed.get("external") or {}).get("uri")
        if ext_uri:
            links.append(ext_uri)

    prof = profile if profile and profile.get("did") == author.get("did") else {}
    metrics = Metrics(
        like_count=post.get("likeCount") or 0,
        repost_count=post.get("repostCount") or 0,
        reply_count=post.get("replyCount") or 0,
        quote_count=post.get("quoteCount") or 0,
        bookmark_count=post.get("bookmarkCount") or 0,
    )
    return PostRecordV2(
        uri=post["uri"],
        cid=post["cid"],
        did=author["did"],
        handle=author.get("handle"),
        text=record.get("text", ""),
        created_at=parse_ts(record.get("createdAt")),
        indexed_at=parse_ts(post.get("indexedAt")),
        langs=list(record.get("langs") or []),
        tags=tags,
        links=links,
        embed_type=embed_type(embed),
        quoted_uri=quoted_uri(embed),
        metrics=metrics,
        author=AuthorInfo(
            did=author["did"],
            handle=author.get("handle"),
            display_name=author.get("displayName"),
            followers_count=prof.get("followersCount"),
            follows_count=prof.get("followsCount"),
            posts_count=prof.get("postsCount"),
        ),
        collection=CollectionInfo(
            endpoint=endpoint,
            observed_at=observed_at,
            window_start=window_start,
            window_end=window_end,
            cap_per_account=cap,
        ),
    )


# ------------------------------------------------------------------ flat view for ingest

def to_pipeline_record(r: PostRecordV2) -> dict[str, Any]:
    """Flat row for cleaning / labels / RAG. Keeps the column names ingest already reads."""
    m = r.metrics
    media = {"images": "photo", "video": "video", "recordWithMedia": "mixed"}.get(r.embed_type, "none")
    return {
        "id": r.uri,
        "author": r.handle,
        "author_id": r.did,
        "author_followers": r.author.followers_count,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "observed_at": r.collection.observed_at.isoformat(),
        "text": r.text,
        "lang": r.langs[0] if r.langs else None,
        "likes": m.like_count,
        "reposts": m.repost_count,
        "replies": m.reply_count,
        "quotes": m.quote_count,
        "bookmarks": m.bookmark_count,
        "views": None,  # Bluesky exposes no view count
        "is_reply": False,  # replies are excluded at crawl time
        "is_retweet": False,  # reposts are excluded at crawl time
        "is_quote": r.quoted_uri is not None,
        "in_reply_to_self": False,
        "conversation_id": None,
        "has_media": media != "none",
        "media_type": media,
        "has_link": bool(r.links),
        "source": r.collection.source,
    }


# ------------------------------------------------------------------ account.v2 (Bluesky accounts)
#
# Annotation and screening blocks, keyed by the Bluesky DID
# instead of the X user id. Annotations are added later; the crawl only needs the list of handles.

Subfield = Literal[
    "llm_nlp", "alignment_interp_safety", "rl", "robotics", "vision_generative",
    "theory_optimization", "ml_systems_efficiency", "ml_for_science", "general_ml",
    "ai_ethics_society", "unclear",
]
Role = Literal[
    "professor", "academic_other", "postdoc", "phd_student", "undergraduate",
    "industry_researcher", "industry_engineer", "researcher_nonprofit", "researcher_other",
    "founder_exec", "other", "unclear",
]


class AccountAnnotations(_Model):
    subfield: Subfield
    subfield_source: Literal["bio", "seed_list", "manual", "none"]
    role: Role
    role_source: Literal["bio", "manual", "none"]
    affiliation: str | None = None  # organisation(s) as stated in the bio, e.g. "CMU / OpenHands"
    method: str  # how the labels were produced, e.g. "llm_bio_reading"
    annotator: str  # who / what produced them
    annotated_at: AwareDatetime
    notes: str | None = None


class AccountScreening(_Model):
    """Metrics used to admit the account to a list; a snapshot, not refreshed."""

    window_start: date
    window_end: date  # inclusive
    followers: int
    original_posts: int  # originals (not reply / retweet) in the window, capped at ``original_posts_cap``
    original_posts_cap: int
    english_share: float  # lang == "en" over all original posts
    english_share_linguistic: float | None = None  # same, over posts with a natural-language tag only
    quote_share: float
    passes_followers: bool
    passes_frequency: bool
    passes_english: bool


ACCOUNT_SCHEMA_VERSION_V2 = "account.v2"


class AccountRecordV2(_Model):
    schema_version: Literal["account.v2"] = "account.v2"
    handle: str
    did: str | None = None
    lists: list[str] = Field(default_factory=list)
    annotations: AccountAnnotations
    screening: AccountScreening | None = None

    def to_json(self) -> str:
        return self.model_dump_json(exclude_none=True)


# ------------------------------------------------------------------ JSON Schema files

def write_json_schema(schemas_dir: "Path | None" = None) -> list["Path"]:
    """Write schemas/post.v2.schema.json and schemas/account.v2.schema.json (generated from the models)."""
    import json
    from pathlib import Path as _Path

    target_dir = _Path(schemas_dir) if schemas_dir else _Path(__file__).resolve().parent / "schemas"
    target_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for model, name in ((PostRecordV2, f"{SCHEMA_VERSION}.schema.json"),
                        (AccountRecordV2, f"{ACCOUNT_SCHEMA_VERSION_V2}.schema.json")):
        target = target_dir / name
        target.write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        out.append(target)
    return out


if __name__ == "__main__":
    for p in write_json_schema():
        print(p)
