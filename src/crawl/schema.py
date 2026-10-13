"""Canonical post schema (post.v1) for crawled X data.

Every data source (an Apify actor today, maybe the official X API later) is
mapped by an adapter into the same record. The record mirrors the X API v2
response shape, so field names and meanings follow the official data dictionary:
https://docs.x.com/x-api/fundamentals/data-dictionary

    PostRecord
      schema_version  "post.v1"
      data            Post        X API v2 Post object
      includes        Includes    X API v2 expansions: users, media, places, polls, tweets
      extensions      Extensions  fields some sources return that X API v2 does not
      collection      Collection  where, when and how the record was collected
      vendor_extra    dict        raw top-level keys the adapter did not map

Account-level annotations we infer (subfield, role, affiliation) are a separate record,
``AccountRecord`` (account.v1), joined to posts by author id / handle.

Rules:
  * Nothing is dropped: unmapped source keys go to ``vendor_extra`` and the raw
    source output is stored separately, unchanged.
  * Only ids are required. A value the source does not provide is None (or an
    empty list), never a guessed default.
  * Downstream code (cleaning, labels, RAG, ranker) reads ``to_pipeline_record``
    or the canonical fields, never source-specific keys.

Run ``python schema.py`` to regenerate ``schemas/post.v1.schema.json`` and ``schemas/account.v1.schema.json``.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

SCHEMA_VERSION = "post.v1"
JSON_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / f"{SCHEMA_VERSION}.schema.json"

# Hosts whose links point back to X itself (quoted posts, media pages), not external content.
X_HOSTS = {"x.com", "twitter.com", "www.x.com", "www.twitter.com", "mobile.twitter.com", "t.co"}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- entities

class UrlEntity(_Model):
    start: int | None = None
    end: int | None = None
    url: str | None = None
    expanded_url: str | None = None
    display_url: str | None = None
    media_key: str | None = None
    status: int | None = None
    title: str | None = None
    description: str | None = None
    unwound_url: str | None = None


class MentionEntity(_Model):
    start: int | None = None
    end: int | None = None
    username: str | None = None
    id: str | None = None


class TagEntity(_Model):
    """Hashtag or cashtag; ``tag`` has no leading # or $."""

    start: int | None = None
    end: int | None = None
    tag: str | None = None


class AnnotationEntity(_Model):
    start: int | None = None
    end: int | None = None
    probability: float | None = None
    type: str | None = None
    normalized_text: str | None = None


class Entities(_Model):
    urls: list[UrlEntity] = Field(default_factory=list)
    mentions: list[MentionEntity] = Field(default_factory=list)
    hashtags: list[TagEntity] = Field(default_factory=list)
    cashtags: list[TagEntity] = Field(default_factory=list)
    annotations: list[AnnotationEntity] = Field(default_factory=list)


# ---------------------------------------------------------------- post

class ReferencedTweet(_Model):
    type: Literal["retweeted", "quoted", "replied_to"]
    id: str


class Attachments(_Model):
    media_keys: list[str] = Field(default_factory=list)
    poll_ids: list[str] = Field(default_factory=list)


class EditControls(_Model):
    edits_remaining: int | None = None
    is_edit_eligible: bool | None = None
    editable_until: AwareDatetime | None = None


class NoteTweet(_Model):
    """Full text of a long-form post (> 280 characters)."""

    text: str
    entities: Entities | None = None


class Geo(_Model):
    place_id: str | None = None
    coordinates: dict[str, Any] | None = None


class Withheld(_Model):
    copyright: bool | None = None
    country_codes: list[str] = Field(default_factory=list)
    scope: str | None = None


class PostPublicMetrics(_Model):
    retweet_count: int | None = None
    reply_count: int | None = None
    like_count: int | None = None
    quote_count: int | None = None
    bookmark_count: int | None = None
    impression_count: int | None = None  # "views" on x.com


class ContextAnnotation(_Model):
    domain: dict[str, Any]
    entity: dict[str, Any]


class Post(_Model):
    """X API v2 Post object. Metrics are as of ``Collection.observed_at``."""

    id: str
    text: str | None = None
    created_at: AwareDatetime | None = None
    author_id: str | None = None
    conversation_id: str | None = None
    in_reply_to_user_id: str | None = None
    lang: str | None = None
    source: str | None = None
    possibly_sensitive: bool | None = None
    reply_settings: str | None = None
    display_text_range: list[int] | None = None
    edit_history_tweet_ids: list[str] = Field(default_factory=list)
    edit_controls: EditControls | None = None
    entities: Entities | None = None
    attachments: Attachments | None = None
    referenced_tweets: list[ReferencedTweet] = Field(default_factory=list)
    public_metrics: PostPublicMetrics | None = None
    non_public_metrics: dict[str, Any] | None = None  # owner auth only
    organic_metrics: dict[str, Any] | None = None  # owner auth only
    promoted_metrics: dict[str, Any] | None = None  # owner auth only
    context_annotations: list[ContextAnnotation] = Field(default_factory=list)
    geo: Geo | None = None
    withheld: Withheld | None = None
    note_tweet: NoteTweet | None = None
    article: dict[str, Any] | None = None
    card_uri: str | None = None
    community_id: str | None = None
    paid_partnership: bool | None = None
    scopes: dict[str, Any] | None = None
    media_metadata: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------- user

class UserPublicMetrics(_Model):
    followers_count: int | None = None
    following_count: int | None = None
    tweet_count: int | None = None
    listed_count: int | None = None
    like_count: int | None = None
    media_count: int | None = None


class User(_Model):
    """X API v2 User object, as a snapshot at ``Collection.observed_at``."""

    id: str
    username: str | None = None
    name: str | None = None
    created_at: AwareDatetime | None = None
    description: str | None = None
    location: str | None = None
    url: str | None = None
    entities: dict[str, Any] | None = None
    profile_image_url: str | None = None
    profile_banner_url: str | None = None
    protected: bool | None = None
    verified: bool | None = None
    verified_type: str | None = None
    verified_followers_count: int | None = None
    is_identity_verified: bool | None = None
    parody: bool | None = None
    affiliation: dict[str, Any] | None = None
    pinned_tweet_id: str | None = None
    most_recent_tweet_id: str | None = None
    public_metrics: UserPublicMetrics | None = None
    withheld: Withheld | None = None
    subscription_type: str | None = None
    # Relative to an authenticated user in the official API; scrapers leave them empty.
    confirmed_email: str | None = None
    connection_status: list[str] = Field(default_factory=list)
    receives_your_dm: bool | None = None
    subscription: dict[str, Any] | None = None
    # Not in X API v2.
    is_blue_verified: bool | None = None
    pinned_tweet_ids: list[str] = Field(default_factory=list)
    vendor_extra: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------- media, place, poll

class MediaVariant(_Model):
    bit_rate: int | None = None
    content_type: str | None = None
    url: str | None = None


class MediaPublicMetrics(_Model):
    view_count: int | None = None


class Media(_Model):
    media_key: str
    type: str | None = None  # photo | video | animated_gif
    url: str | None = None
    duration_ms: int | None = None
    height: int | None = None
    width: int | None = None
    preview_image_url: str | None = None
    alt_text: str | None = None
    variants: list[MediaVariant] = Field(default_factory=list)
    public_metrics: MediaPublicMetrics | None = None
    non_public_metrics: dict[str, Any] | None = None
    organic_metrics: dict[str, Any] | None = None
    promoted_metrics: dict[str, Any] | None = None
    # Not in X API v2.
    source_post_id: str | None = None  # set when the media was first posted in another post
    expanded_url: str | None = None
    display_url: str | None = None
    vendor_extra: dict[str, Any] = Field(default_factory=dict)


class Place(_Model):
    id: str
    full_name: str | None = None
    name: str | None = None
    place_type: str | None = None
    country: str | None = None
    country_code: str | None = None
    contained_within: list[str] = Field(default_factory=list)
    geo: dict[str, Any] | None = None


class PollOption(_Model):
    position: int
    label: str | None = None
    votes: int | None = None


class Poll(_Model):
    id: str | None = None  # scrapers that expose polls through cards give no poll id
    options: list[PollOption] = Field(default_factory=list)
    duration_minutes: int | None = None
    end_datetime: AwareDatetime | None = None
    voting_status: str | None = None  # open | closed


# ---------------------------------------------------------------- record

class Includes(_Model):
    users: list[User] = Field(default_factory=list)
    media: list[Media] = Field(default_factory=list)
    places: list[Place] = Field(default_factory=list)
    polls: list[Poll] = Field(default_factory=list)
    tweets: list[Post] = Field(default_factory=list)  # referenced (quoted / retweeted) posts


class Extensions(_Model):
    """Fields some sources return that X API v2 does not."""

    url: str | None = None  # permalink
    is_note_tweet: bool | None = None
    is_pinned: bool | None = None
    is_translatable: bool | None = None
    retweeted_at: AwareDatetime | None = None  # retweets only; data.created_at is then the retweet time
    previous_public_metrics: PostPublicMetrics | None = None  # metrics of the version before the last edit
    has_community_note: bool | None = None
    community_note: dict[str, Any] | None = None
    conversation_control: dict[str, Any] | None = None
    limited_actions: list[dict[str, Any]] = Field(default_factory=list)
    view_state: str | None = None
    card: dict[str, Any] | None = None  # link preview or poll card, as returned


class Collection(_Model):
    source: str  # e.g. "apify:xquik/x-tweet-scraper"
    adapter_version: str
    observed_at: AwareDatetime  # when the metrics were read
    source_run_id: str | None = None
    source_query: str | None = None  # search term / handle that returned the record


class PostRecord(_Model):
    schema_version: Literal["post.v1"] = SCHEMA_VERSION
    data: Post
    includes: Includes = Field(default_factory=Includes)
    extensions: Extensions = Field(default_factory=Extensions)
    collection: Collection
    vendor_extra: dict[str, Any] = Field(default_factory=dict)

    @property
    def author(self) -> User | None:
        return next((u for u in self.includes.users if u.id == self.data.author_id), None)

    def to_json(self) -> str:
        """One JSONL line. None values are omitted; they read back as None."""
        return self.model_dump_json(exclude_none=True)


# ---------------------------------------------------------------- pipeline view

def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def media_type(record: PostRecord) -> str:
    """none | image | video (video includes animated GIFs)."""
    keys = set(record.data.attachments.media_keys) if record.data.attachments else set()
    types = {m.type for m in record.includes.media if m.media_key in keys}
    if not types:
        return "none"
    return "video" if types & {"video", "animated_gif"} else "image"


def has_external_link(record: PostRecord) -> bool:
    urls = record.data.entities.urls if record.data.entities else []
    for u in urls:
        host = urlparse(u.expanded_url or u.url or "").netloc.lower()
        if host and host not in X_HOSTS:
            return True
    return False


def to_pipeline_record(record: PostRecord) -> dict[str, Any]:
    """Flat row for cleaning / labels / RAG. Keeps the field names ingest already uses."""
    d, m = record.data, record.data.public_metrics or PostPublicMetrics()
    author = record.author
    refs = {r.type for r in d.referenced_tweets}
    is_reply = "replied_to" in refs or d.in_reply_to_user_id is not None
    mtype = media_type(record)
    return {
        "id": d.id,
        "author": author.username if author else None,
        "author_id": d.author_id,
        "author_followers": author.public_metrics.followers_count if author and author.public_metrics else None,
        "created_at": _iso(d.created_at),
        "observed_at": _iso(record.collection.observed_at),
        "text": d.note_tweet.text if d.note_tweet else d.text,
        "lang": d.lang,
        "likes": m.like_count,
        "reposts": m.retweet_count,
        "replies": m.reply_count,
        "quotes": m.quote_count,
        "bookmarks": m.bookmark_count,
        "views": m.impression_count,
        "is_reply": is_reply,
        "is_retweet": "retweeted" in refs,
        "is_quote": "quoted" in refs,
        "in_reply_to_self": is_reply and d.in_reply_to_user_id is not None and d.in_reply_to_user_id == d.author_id,
        "conversation_id": d.conversation_id,
        "has_media": mtype != "none",
        "media_type": mtype,
        "has_link": has_external_link(record),
        "source": record.collection.source,
    }


# ---------------------------------------------------------------- accounts (account.v1)
#
# Account-level annotations we infer ourselves (not returned by X). They live in their own
# record, linked to posts by user id / handle, so they can be revised without re-crawling.
# Value definitions: docs/account_annotations.md.

ACCOUNT_SCHEMA_VERSION = "account.v1"
ACCOUNT_JSON_SCHEMA_PATH = JSON_SCHEMA_PATH.parent / f"{ACCOUNT_SCHEMA_VERSION}.schema.json"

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


class AccountRecord(_Model):
    schema_version: Literal["account.v1"] = ACCOUNT_SCHEMA_VERSION
    handle: str
    user_id: str | None = None
    lists: list[str] = Field(default_factory=list)  # account lists it belongs to, e.g. ["pilot_v1"]
    annotations: AccountAnnotations
    screening: AccountScreening | None = None

    def to_json(self) -> str:
        return self.model_dump_json(exclude_none=True)


def load_accounts(path: Path) -> dict[str, AccountRecord]:
    """account.v1 JSONL -> {lowercase handle: record}; also keyed by user id when known."""
    index: dict[str, AccountRecord] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = AccountRecord.model_validate_json(line)
            index[rec.handle.lower()] = rec
            if rec.user_id:
                index[rec.user_id] = rec
    return index


def account_fields(row: dict[str, Any], accounts: dict[str, AccountRecord]) -> dict[str, Any]:
    """Author annotations for one ``to_pipeline_record`` row (None when the author is unknown)."""
    rec = accounts.get(row.get("author_id") or "") or accounts.get((row.get("author") or "").lower())
    a = rec.annotations if rec else None
    return {
        "author_subfield": a.subfield if a else None,
        "author_role": a.role if a else None,
        "author_affiliation": a.affiliation if a else None,
    }


def write_json_schema(path: Path = JSON_SCHEMA_PATH) -> list[Path]:
    """Write the JSON Schemas for post.v1 and account.v1 next to each other."""
    out = []
    for model, target in ((PostRecord, path), (AccountRecord, path.parent / ACCOUNT_JSON_SCHEMA_PATH.name)):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        out.append(target)
    return out


if __name__ == "__main__":
    for p in write_json_schema():
        print(p)
