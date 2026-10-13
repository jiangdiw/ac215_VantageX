"""Adapter for the Apify actor xquik/x-tweet-scraper (search, profile and tweet-id modes).

Source layout notes (verified on real output, 2026-10-12):
  * Keys whose value is empty are omitted entirely (no ``media`` key = no media).
  * Retweets: ``id`` / ``createdAt`` / ``author`` describe the retweet itself; the
    original post is in ``retweeted_tweet`` and ``retweetedAt`` is the retweet time.
  * Long posts: ``text`` is already the full text; ``noteTweet`` repeats it.
  * Polls arrive as a card (``card.name`` starts with "poll") without a poll id.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from schema import (
    Attachments,
    Collection,
    EditControls,
    Entities,
    Extensions,
    Includes,
    Media,
    MediaVariant,
    MentionEntity,
    NoteTweet,
    Poll,
    PollOption,
    Post,
    PostPublicMetrics,
    PostRecord,
    ReferencedTweet,
    TagEntity,
    UrlEntity,
    User,
    UserPublicMetrics,
)

SOURCE = "apify:xquik/x-tweet-scraper"
ADAPTER_VERSION = "xquik.1"

# Top-level keys this adapter maps. Anything else goes to PostRecord.vendor_extra.
_POST_KEYS = {
    "id", "text", "createdAt", "author", "conversationId", "inReplyToId", "inReplyToUserId",
    "inReplyToUsername", "lang", "source", "possiblySensitive", "displayTextRange", "edit",
    "entities", "media", "retweetCount", "replyCount", "likeCount", "quoteCount", "bookmarkCount",
    "viewCount", "isReply", "isRetweet", "isQuoteStatus", "quotedTweetId", "quoted_tweet",
    "retweeted_tweet", "noteTweet", "article", "card",
}
_EXTENSION_KEYS = {
    "url", "isNoteTweet", "isPinned", "isTranslatable", "retweetedAt", "previousCounts",
    "hasCommunityNotes", "communityNote", "conversationControl", "limitedActions", "viewState",
}
_USER_KEYS = {
    "id", "username", "name", "createdAt", "description", "location", "url", "profilePicture",
    "profileBannerUrl", "coverPicture", "protected", "verified", "isVerified", "verifiedType",
    "parodyCommentaryFanLabel", "affiliatesHighlightedLabel", "pinnedTweetIds", "followers",
    "following", "statusesCount", "favouritesCount", "mediaCount", "isBlueVerified",
}
_MEDIA_KEYS = {
    "mediaKey", "type", "mediaUrl", "durationMillis", "height", "width", "altText",
    "videoVariants", "sourceStatusId", "expandedUrl", "displayUrl",
}


def parse_x_time(value: str | None) -> datetime | None:
    """'Sun Oct 11 01:34:30 +0000 2026' or ISO 8601 -> aware datetime."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y")
    except ValueError:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _ms_to_time(value: Any) -> datetime | None:
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc) if value not in (None, "") else None


def _span(entity: dict[str, Any]) -> tuple[int | None, int | None]:
    idx = entity.get("indices") or [None, None]
    return idx[0], idx[1]


def _entities(raw: dict[str, Any] | None) -> Entities | None:
    if raw is None:
        return None
    urls = [
        UrlEntity(start=_span(u)[0], end=_span(u)[1], url=u.get("url"),
                  expanded_url=u.get("expanded_url"), display_url=u.get("display_url"))
        for u in raw.get("urls") or []
    ]
    mentions = [
        MentionEntity(start=_span(m)[0], end=_span(m)[1], username=m.get("screen_name"), id=m.get("id_str"))
        for m in raw.get("user_mentions") or []
    ]
    hashtags = [TagEntity(start=_span(h)[0], end=_span(h)[1], tag=h.get("text")) for h in raw.get("hashtags") or []]
    cashtags = [TagEntity(start=_span(s)[0], end=_span(s)[1], tag=s.get("text")) for s in raw.get("symbols") or []]
    return Entities(urls=urls, mentions=mentions, hashtags=hashtags, cashtags=cashtags)


def _metrics(raw: dict[str, Any]) -> PostPublicMetrics:
    return PostPublicMetrics(
        retweet_count=raw.get("retweetCount"), reply_count=raw.get("replyCount"),
        like_count=raw.get("likeCount"), quote_count=raw.get("quoteCount"),
        bookmark_count=raw.get("bookmarkCount"), impression_count=raw.get("viewCount"),
    )


def _user(raw: dict[str, Any]) -> User:
    pinned = [str(p) for p in raw.get("pinnedTweetIds") or []]
    parody_label = raw.get("parodyCommentaryFanLabel")
    return User(
        id=str(raw["id"]),
        username=raw.get("username"),
        name=raw.get("name"),
        created_at=parse_x_time(raw.get("createdAt")),
        description=raw.get("description"),
        location=raw.get("location"),
        url=raw.get("url"),
        profile_image_url=raw.get("profilePicture"),
        profile_banner_url=raw.get("profileBannerUrl") or raw.get("coverPicture"),
        protected=raw.get("protected"),
        verified=raw.get("verified", raw.get("isVerified")),
        verified_type=raw.get("verifiedType"),
        parody=None if "parodyCommentaryFanLabel" not in raw else parody_label not in (None, "", "None"),
        affiliation=raw.get("affiliatesHighlightedLabel") or None,
        pinned_tweet_id=pinned[0] if pinned else None,
        pinned_tweet_ids=pinned,
        is_blue_verified=raw.get("isBlueVerified"),
        public_metrics=UserPublicMetrics(
            followers_count=raw.get("followers"), following_count=raw.get("following"),
            tweet_count=raw.get("statusesCount"), like_count=raw.get("favouritesCount"),
            media_count=raw.get("mediaCount"),
        ),
        vendor_extra={k: v for k, v in raw.items() if k not in _USER_KEYS},
    )


def _media(raw: dict[str, Any]) -> Media:
    is_photo = raw.get("type") == "photo"
    return Media(
        media_key=raw["mediaKey"],
        type=raw.get("type"),
        url=raw.get("mediaUrl") if is_photo else None,
        preview_image_url=None if is_photo else raw.get("mediaUrl"),
        duration_ms=raw.get("durationMillis"),
        height=raw.get("height"),
        width=raw.get("width"),
        alt_text=raw.get("altText"),
        variants=[
            MediaVariant(bit_rate=v.get("bitrate"), content_type=v.get("contentType"), url=v.get("url"))
            for v in raw.get("videoVariants") or []
        ],
        source_post_id=raw.get("sourceStatusId"),
        expanded_url=raw.get("expandedUrl"),
        display_url=raw.get("displayUrl"),
        vendor_extra={k: v for k, v in raw.items() if k not in _MEDIA_KEYS},
    )


def _poll(card: dict[str, Any] | None) -> Poll | None:
    if not card or not str(card.get("name", "")).startswith("poll"):
        return None
    values = card.get("bindingValues") or {}
    options, i = [], 1
    while f"choice{i}_label" in values:
        options.append(PollOption(position=i, label=values.get(f"choice{i}_label"), votes=values.get(f"choice{i}_count")))
        i += 1
    final = values.get("counts_are_final")
    return Poll(
        options=options,
        duration_minutes=values.get("duration_minutes"),
        end_datetime=parse_x_time(values.get("end_datetime_utc")),
        voting_status=None if final is None else ("closed" if final in (True, "true") else "open"),
    )


def _post(raw: dict[str, Any], includes: Includes) -> Post:
    """Map one post (top-level or nested) and add its author, media and referenced posts to includes."""
    author = raw.get("author") or {}
    if author.get("id") is not None and all(u.id != str(author["id"]) for u in includes.users):
        includes.users.append(_user(author))

    media = [_media(m) for m in raw.get("media") or [] if m.get("mediaKey")]
    for m in media:
        if all(x.media_key != m.media_key for x in includes.media):
            includes.media.append(m)

    poll = _poll(raw.get("card"))
    if poll:
        includes.polls.append(poll)

    refs: list[ReferencedTweet] = []
    rt = raw.get("retweeted_tweet")
    if raw.get("isRetweet") and rt and rt.get("id"):
        refs.append(ReferencedTweet(type="retweeted", id=str(rt["id"])))
    quoted_id = raw.get("quotedTweetId") or (raw.get("quoted_tweet") or {}).get("id")
    if quoted_id:
        refs.append(ReferencedTweet(type="quoted", id=str(quoted_id)))
    if raw.get("inReplyToId"):
        refs.append(ReferencedTweet(type="replied_to", id=str(raw["inReplyToId"])))

    for nested in (rt, raw.get("quoted_tweet")):
        if nested and nested.get("id") and all(t.id != str(nested["id"]) for t in includes.tweets):
            includes.tweets.append(_post(nested, includes))

    edit = raw.get("edit") or {}
    note = raw.get("noteTweet")
    source = raw.get("source")
    return Post(
        id=str(raw["id"]),
        text=raw.get("text"),
        created_at=parse_x_time(raw.get("createdAt")),
        author_id=str(author["id"]) if author.get("id") is not None else None,
        conversation_id=raw.get("conversationId"),
        in_reply_to_user_id=raw.get("inReplyToUserId"),
        lang=raw.get("lang"),
        source=re.sub(r"<[^>]+>", "", source) if source else None,  # HTML anchor -> client name
        possibly_sensitive=raw.get("possiblySensitive"),
        display_text_range=raw.get("displayTextRange"),
        edit_history_tweet_ids=[str(i) for i in edit.get("editTweetIds") or []],
        edit_controls=EditControls(editable_until=_ms_to_time(edit.get("editableUntilMsecs"))) if edit else None,
        entities=_entities(raw.get("entities")),
        attachments=Attachments(media_keys=[m.media_key for m in media]) if media else None,
        referenced_tweets=refs,
        public_metrics=_metrics(raw),
        note_tweet=NoteTweet(text=note["text"], entities=_entities(note.get("entities"))) if note and note.get("text") else None,
        article=raw.get("article"),
        media_metadata=[{"media_key": m.media_key, "alt_text": m.alt_text} for m in media if m.alt_text],
    )


_COLLECTION_KEYS = {"searchTerm"}


def adapt(item: dict[str, Any], *, observed_at: datetime, run_id: str | None = None, query: str | None = None) -> PostRecord:
    """One raw xquik dataset item -> PostRecord."""
    includes = Includes()
    post = _post(item, includes)
    prev = item.get("previousCounts")
    extensions = Extensions(
        url=item.get("url"),
        is_note_tweet=item.get("isNoteTweet"),
        is_pinned=item.get("isPinned"),
        is_translatable=item.get("isTranslatable"),
        retweeted_at=parse_x_time(item.get("retweetedAt")),
        previous_public_metrics=_metrics(prev) if prev else None,
        has_community_note=item.get("hasCommunityNotes", True if item.get("communityNote") else None),
        community_note=item.get("communityNote"),
        conversation_control=item.get("conversationControl"),
        limited_actions=item.get("limitedActions") or [],
        view_state=item.get("viewState"),
        card=item.get("card"),
    )
    return PostRecord(
        data=post,
        includes=includes,
        extensions=extensions,
        collection=Collection(
            source=SOURCE, adapter_version=ADAPTER_VERSION, observed_at=observed_at,
            source_run_id=run_id, source_query=query or item.get("searchTerm"),
        ),
        vendor_extra={k: v for k, v in item.items() if k not in _POST_KEYS | _EXTENSION_KEYS | _COLLECTION_KEYS},
    )
