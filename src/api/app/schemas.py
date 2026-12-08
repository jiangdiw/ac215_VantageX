"""Request / response models. They mirror the zod contracts the web app validates against:
src/frontend/src/lib/retrieval-contract.ts and src/frontend/src/lib/drafts-contract.ts."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)


class RetrievedPost(BaseModel):
    post_id: str
    author: str
    author_followers: int | None
    created_at: str
    text: str
    similarity: float
    y: float | None  # engagement vs the author's usual, log scale; None when unlabeled
    likes: int
    reposts: int
    replies: int
    quotes: int
    url: str | None


class Knn(BaseModel):
    value: float | None
    n_used: int


class RetrieveResponse(BaseModel):
    mode: Literal["live", "demo"]
    query: str
    k: int
    data_version: str
    results: list[RetrievedPost]
    knn: Knn


MAX_SOURCES_CHARS = 100_000  # total text of the author's sources in one request; the web app fits to this


class SourceText(BaseModel):
    """One of the author's publishable sources, sent whole by the web app (which stores them)."""
    material_id: str = Field(max_length=200)
    title: str = Field(max_length=200)
    text: str = Field(max_length=MAX_SOURCES_CHARS)


class SourceInfo(BaseModel):
    material_id: str
    title: str
    chars: int


class DraftRequest(BaseModel):
    idea: str = Field(min_length=10, max_length=4000)
    n: int = Field(default=3, ge=1, le=8)
    context_k: int = Field(default=5, ge=0, le=20)
    # The author's publishable sources as full text, chosen and sent by the web app (trusted caller).
    sources: list[SourceText] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _sources_fit(self):
        if sum(len(s.text) for s in self.sources) > MAX_SOURCES_CHARS:
            raise ValueError(f"sources are longer than {MAX_SOURCES_CHARS} characters in total")
        return self


class Draft(BaseModel):
    id: str
    text: str
    rationale: str
    evidence_post_ids: list[str]
    evidence_source_ids: list[str] = Field(default_factory=list)  # ids of the author's sources the facts rely on
    score: float | None = None  # ranker score, from MS3


class DraftEvidence(BaseModel):
    posts: list[RetrievedPost]
    sources: list[SourceInfo] = Field(default_factory=list)


class DraftResponse(BaseModel):
    mode: Literal["live", "demo"]
    model: str | None  # Claude model id; None = mock generator (no API key configured)
    data_version: str
    drafts: list[Draft]
    evidence: DraftEvidence


class FormatRow(BaseModel):
    """One post format of the format card: median engagement vs the author's usual, and the share above usual."""
    format: str
    posts: int
    median_ratio: float
    share_above: float


class FormatStats(BaseModel):
    """GET /stats/formats: the format card of the loaded peer snapshot (aggregates only, no post text)."""
    data_version: str
    computed_at: str
    posts_kept: int
    authors: int
    posts_labeled: int
    rows: list[FormatRow]
