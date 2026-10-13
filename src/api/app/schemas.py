"""Request / response models. They mirror the zod contracts the web app validates against:
src/frontend/src/lib/retrieval-contract.ts and src/frontend/src/lib/drafts-contract.ts."""
from typing import Literal

from pydantic import BaseModel, Field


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


class MaterialChunk(BaseModel):
    chunk_id: str
    material_id: str
    title: str
    page: int
    text: str
    similarity: float
    permission: Literal["publishable", "internal"]


class DraftRequest(BaseModel):
    idea: str = Field(min_length=10, max_length=4000)
    n: int = Field(default=3, ge=1, le=8)
    context_k: int = Field(default=5, ge=0, le=20)
    material_ids: list[str] = Field(default_factory=list, max_length=20)
    # Set by the web app's server (trusted caller) from the session; selects the personal index.
    user_id: str | None = Field(default=None, max_length=200)
    personal_k: int = Field(default=3, ge=0, le=10)


class Draft(BaseModel):
    id: str
    text: str
    rationale: str
    evidence_post_ids: list[str]
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    score: float | None = None  # ranker score, from MS3


class DraftEvidence(BaseModel):
    posts: list[RetrievedPost]
    chunks: list[MaterialChunk]


class DraftResponse(BaseModel):
    mode: Literal["live", "demo"]
    model: str | None  # Claude model id; None = mock generator (no API key configured)
    data_version: str
    drafts: list[Draft]
    evidence: DraftEvidence


class MaterialInfo(BaseModel):
    material_id: str
    title: str
    permission: Literal["publishable", "internal"]
    source: str
    chunks: int
