from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class View(str, Enum):
    lasting = "lasting"      # one entry per name, best score first
    new = "new"              # names detected in the as-of week
    all = "all"              # every (name, source, week) entry


class Source(str, Enum):
    arxiv = "arxiv"
    hackernews = "hackernews"
    github = "github"
    huggingface = "huggingface"


class Reason(BaseModel):
    feature: str = Field(examples=["n_sources_cross"])
    label: str = Field(examples=["mentioned on many sources in the last 4 weeks"])
    effect: str = Field(description="'raises' or 'lowers' the lasting score")
    contribution: float = Field(description="contribution to the model's log-odds")


class TrendItem(BaseModel):
    rank: int = Field(description="rank among all scored entries (1 = most likely to last)")
    name: str = Field(examples=["qwen3.8"], description="canonical name key")
    display: str = Field(examples=["Qwen3.8"])
    source: str = Field(description="where the name surfaced: arxiv, hackernews, github or huggingface")
    detected_week: str = Field(examples=["2026-10-12"], description="Monday of the week the burst was detected")
    weeks_ago: int
    lasting_score: float = Field(ge=0, le=1, description="ranking score from the model; not a calibrated probability")
    burst_z: float
    n_sources_last_4_weeks: int
    sources_last_4_weeks: list[str]
    reasons: list[Reason]


class TrendList(BaseModel):
    as_of_week: str
    view: View
    total: int = Field(description="entries matching the filters before limit/offset")
    items: list[TrendItem]


class NameDetail(BaseModel):
    name: str
    display: str
    as_of_week: str
    best_score: float
    entries: list[TrendItem] = Field(description="every source / week where the name surfaced recently")
    series_weeks: list[str]
    weekly_docs: dict[str, list[int]] = Field(description="documents per week and source (counts only)")


class Health(BaseModel):
    status: str
    as_of_week: str | None = None
    data_version: str | None = None
    model_version: str | None = None
    items: int | None = None
    detail: str | None = None
