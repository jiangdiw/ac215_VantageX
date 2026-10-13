"""Draft generation: turn an idea into candidate X posts grounded in similar peer posts.

ClaudeDrafter calls the Anthropic API (needs ANTHROPIC_API_KEY); MockDrafter is a deterministic
stand-in used when no key is configured, so the whole retrieve -> draft flow runs end to end.
"""
from __future__ import annotations

import json
import math
import re
from typing import Protocol

import anthropic

from .schemas import Draft, RetrievedPost

SYSTEM_PROMPT = """\
You help AI researchers turn an idea into posts for X (Twitter).

You receive the author's idea and a few posts by other researchers in the same niche that are close to it,
each with how it performed relative to its own author's usual engagement. Use those posts to understand
which formats and angles resonate in this community. Do not copy their wording and do not borrow their
claims: every factual statement in a draft must come from the author's idea. If a strong post would need
a number or detail the idea does not give, leave it out rather than inventing it.

Write distinct candidates (different angles or formats, not rephrasings), each at most 280 characters,
in a direct first-person voice without hashtags or emojis unless the idea uses them. For each candidate
give a one-sentence rationale and the ids of the reference posts that informed it."""

DRAFTS_SCHEMA = {
    "type": "object",
    "properties": {
        "drafts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "rationale": {"type": "string"},
                    "evidence_post_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "rationale", "evidence_post_ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["drafts"],
    "additionalProperties": False,
}


class DraftError(RuntimeError):
    """The generator could not produce drafts (API error, refusal, malformed output)."""


class Drafter(Protocol):
    model: str | None

    def draft(self, idea: str, evidence: list[RetrievedPost], n: int) -> list[Draft]: ...


def relative(y: float | None) -> str:
    return "too new to label" if y is None else f"{math.exp(y):.1f}x the author's usual engagement"


def build_user_prompt(idea: str, evidence: list[RetrievedPost], n: int) -> str:
    refs = "\n".join(
        f'<post id="{p.post_id}" author="@{p.author}" performance="{relative(p.y)}">\n{p.text}\n</post>'
        for p in evidence
    )
    return (
        f"<idea>\n{idea}\n</idea>\n\n"
        f"<reference_posts>\n{refs or '(none)'}\n</reference_posts>\n\n"
        f"Write {n} candidate posts."
    )


class ClaudeDrafter:
    def __init__(self, model: str = "claude-opus-5-5", effort: str = "medium", client: anthropic.Anthropic | None = None):
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()

    def draft(self, idea: str, evidence: list[RetrievedPost], n: int) -> list[Draft]:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                # Server-side fallback: a safety-classifier refusal is re-run on Anthropic's recommended model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": DRAFTS_SCHEMA}},
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": build_user_prompt(idea, evidence, n)}],
            )
        except anthropic.RateLimitError as exc:
            raise DraftError("Claude rate limit reached; try again shortly") from exc
        except anthropic.APIStatusError as exc:
            raise DraftError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise DraftError("Could not reach the Claude API") from exc

        if response.stop_reason == "refusal":
            raise DraftError("Claude declined to draft posts for this idea")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise DraftError(f"No text in the response (stop_reason={response.stop_reason})")
        try:
            items = json.loads(text)["drafts"]
        except (json.JSONDecodeError, KeyError) as exc:
            raise DraftError("Claude returned malformed drafts") from exc

        known = {p.post_id for p in evidence}
        return [
            Draft(
                id=f"d{i + 1}",
                text=item["text"].strip(),
                rationale=item["rationale"].strip(),
                evidence_post_ids=[pid for pid in item["evidence_post_ids"] if pid in known],
            )
            for i, item in enumerate(items[:n])
        ]


class MockDrafter:
    """Deterministic drafts built from the idea and the retrieved posts (no API call)."""

    model = None
    ANGLES = [
        ("Result first", "{lead}. {rest}"),
        ("Question hook", "What happens when {lower}? {rest}"),
        ("Lesson learned", "One thing I learned: {lower}. {rest}"),
        ("Short list", "{lead}. Three takeaways below."),
    ]

    def draft(self, idea: str, evidence: list[RetrievedPost], n: int) -> list[Draft]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", idea.strip()) if s.strip()]
        lead = sentences[0].rstrip(".!?") if sentences else idea.strip()
        rest = " ".join(sentences[1:]) or "Details in the thread."
        drafts = []
        for i in range(n):
            label, template = self.ANGLES[i % len(self.ANGLES)]
            ref = evidence[i % len(evidence)] if evidence else None
            text = template.format(lead=lead, lower=lead[:1].lower() + lead[1:], rest=rest)[:280]
            why = f"{label} format" + (f", modeled on @{ref.author}'s post ({relative(ref.y)})" if ref else "")
            drafts.append(
                Draft(id=f"mock-{i + 1}", text=text, rationale=f"Mock draft: {why}.", evidence_post_ids=[ref.post_id] if ref else [])
            )
        return drafts
