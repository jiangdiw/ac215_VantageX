"""Name categories from a small local open LLM: what kind of thing a candidate name is.

Why: the model's largest weights are about the kind of name (generic acronyms and Hugging Face model releases fade,
names that spread from another platform last), and the rule-based `is_acronym` / `has_digit` see only the spelling.
ELBO, ANOVA and GRPO look alike to them; an LLM that reads where the name was used can tell a generic statistics
term from a new training method.

Leakage rules:
- Context: up to `max_context` of the earliest arXiv / Hacker News / GitHub / Hugging Face items that mention the
  name, all from weeks before the name's FIRST candidate week (so before every row of that name). No Bluesky text.
  Names that are candidates only in null versions get their earliest items (null labels carry no trend anyway).
- The LLM must not know which names later became popular: the default model, Qwen3-4B-Instruct-2507 (July 2025),
  was trained before the data window starts (November 2025).
- The answer is the LLM's probability for each category letter after one forward pass (no sampling), so the
  table is reproducible.

Output: categories.parquet with name, category, p_<category>, n_context; no text. The context sent to the LLM is
written next to it (contexts.jsonl.gz, git-ignored like all outputs) for spot checks.
"""
from __future__ import annotations

import gzip
import heapq
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import pandas as pd

from . import cleaning, load
from .config import Params

CATEGORY_VERSION = "category.v1"
DEFAULT_MODEL = "Qwen/Qwen3-4B-Instruct-2507"
CONTEXT_SOURCES = ("arxiv", "hackernews", "github", "huggingface")

# letter, column suffix, description shown to the LLM
CATEGORIES = [
    ("A", "model", "a specific trained AI model or model family (e.g. Llama 3, Qwen3-VL, Stable Diffusion, o1)"),
    ("B", "method", "a named method, algorithm, architecture or training technique (e.g. GRPO, LoRA, FlashAttention)"),
    ("C", "dataset", "a named dataset, benchmark, leaderboard or competition (e.g. ImageNet, SWE-bench, MMLU)"),
    ("D", "tool", "a named software tool, library, framework, app or protocol (e.g. PyTorch, ComfyUI, vLLM, MCP)"),
    ("E", "organization", "a company, lab, organization or commercial product brand (e.g. DeepSeek, Hugging Face)"),
    ("F", "hardware", "a chip, GPU, device or other hardware (e.g. H100, RTX 5090, Raspberry Pi)"),
    ("G", "generic", "a generic technical term or common acronym, not one specific thing (e.g. ELBO, ANOVA, P2P, FPGA)"),
    ("H", "other", "something else or unclear: a person, place, event, file name or extraction noise"),
]
CATEGORY_COLUMNS = [f"cat_{key}" for _, key, _ in CATEGORIES]

PROMPT = """You label names that appear in AI and tech news, papers and repositories.

Name: {name}

Where it appeared:
{context}

What is "{name}"? Answer with one letter.
{options}"""


def snippet(row: dict) -> str:
    """Short public metadata of an item (no post text)."""
    source, title = row["source"], (row.get("title") or "").strip()
    if source == "github":
        desc = (row.get("text") or "").strip().replace("\n", " ")
        return f"[GitHub] {row.get('item_id') or title}: {desc[:160]}"
    if source == "huggingface":
        tags = [t for t in row.get("tags") or [] if not t.startswith(("base_model:", "license:", "region:"))][:6]
        return f"[Hugging Face] {row.get('item_id') or title}" + (f" ({', '.join(tags)})" if tags else "")
    label = {"arxiv": "arXiv paper", "hackernews": "Hacker News"}[source]
    return f"[{label}] {title[:200]}"


def first_candidate_weeks(candidates: pd.DataFrame) -> dict[str, int]:
    return candidates.groupby("name")["week_idx"].min().astype(int).to_dict()


def collect_contexts(location: str, names: Iterable[str], before_week: dict[str, int], params: Params,
                     max_context: int = 5, cache_dir: str | None = None) -> dict[str, list[str]]:
    """Earliest items per name; for names in `before_week`, only items from weeks before that week index."""
    wanted = set(names)
    folder = load.resolve_version(location, cache_dir)
    manifest = json.loads((folder / "manifest.json").read_text())
    weeks = load.week_grid(date.fromisoformat(manifest["cutoff"]), params.n_weeks)
    first, end = weeks[0], weeks[-1] + timedelta(days=7)
    pre_cleaned = bool((manifest.get("cleaning") or {}).get("applied"))
    heaps: dict[str, list] = {n: [] for n in wanted}     # max-heap of the earliest items: (-day, -seq, text)
    seq = 0
    for source in CONTEXT_SOURCES:
        info = manifest["sources"].get(source)
        if info is None:
            continue
        for row in load._rows(folder / info["file"]):
            day = load._parse_day(row.get("created_at"))
            if day is None or not (first <= day < end):
                continue
            if not pre_cleaned and cleaning.reason_to_drop(row):
                continue
            hits = wanted.intersection(load.names_of(row))
            if not hits:
                continue
            week = (day - first).days // 7
            text = None
            for name in hits:
                if week >= before_week.get(name, params.n_weeks + 1):
                    continue
                text = text or snippet(row)
                seq += 1
                item = (-day.toordinal(), -seq, text)
                h = heaps[name]
                if len(h) < max_context:
                    heapq.heappush(h, item)
                elif item > h[0]:
                    heapq.heapreplace(h, item)
    return {n: [t for _, _, t in sorted(h, reverse=True)] for n, h in heaps.items()}


def build_prompt(name: str, context: list[str]) -> str:
    ctx = "\n".join(f"- {c}" for c in context) if context else "- (no earlier mentions)"
    options = "\n".join(f"{letter}. {desc}" for letter, _, desc in CATEGORIES)
    return PROMPT.format(name=name, context=ctx, options=options)


Scorer = Callable[[list[str]], np.ndarray]   # prompts -> (n, len(CATEGORIES)) probabilities


def llm_scorer(model_id: str = DEFAULT_MODEL, batch_size: int = 4, max_gpu_fraction: float = 0.4,
               log=print) -> Scorer:
    """Probability of each category letter as the first answer token of a local instruct model.

    Memory: only the last position's logits are computed (`logits_to_keep=1`; all positions x 152k vocabulary x
    16 prompts took several GB and filled a 36 GB Mac), prompts run in small batches sorted by length, and on
    Apple GPUs PyTorch is capped at `max_gpu_fraction` of memory so it fails instead of starving the machine.
    """
    os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", str(max_gpu_fraction))
    os.environ.setdefault("PYTORCH_MPS_LOW_WATERMARK_RATIO", str(max_gpu_fraction / 2))   # must be <= high
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(model_id, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.bfloat16 if device != "cpu" else torch.float32).to(device).eval()
    letter_ids = []
    for letter, _, _ in CATEGORIES:
        ids = tok.encode(letter, add_special_tokens=False)
        assert len(ids) == 1, f"category letter {letter} is not one token"
        letter_ids.append(ids[0])
    log(f"category LLM {model_id} on {device}, batch {batch_size}")

    def score(prompts: list[str]) -> np.ndarray:
        chats = [tok.apply_chat_template([{"role": "user", "content": p}], tokenize=False, add_generation_prompt=True)
                 for p in prompts]
        order = np.argsort([len(c) for c in chats], kind="stable")     # similar lengths per batch: little padding
        probs = np.zeros((len(prompts), len(CATEGORIES)))
        started = time.time()
        for b, i in enumerate(range(0, len(order), batch_size)):
            idx = order[i:i + batch_size]
            enc = tok([chats[j] for j in idx], return_tensors="pt", padding=True).to(device)
            with torch.inference_mode():
                logits = model(**enc, logits_to_keep=1).logits[:, -1, :]
            probs[idx] = torch.softmax(logits[:, letter_ids].float(), dim=-1).cpu().numpy()
            del enc, logits
            if device == "mps":
                torch.mps.empty_cache()
            if b % 50 == 0:
                log(f"  categorized {min(i + batch_size, len(order))}/{len(order)} ({time.time() - started:.0f}s)")
        return probs

    return score


def classify(contexts: dict[str, list[str]], display: dict[str, str], scorer: Scorer) -> pd.DataFrame:
    names = sorted(contexts)
    probs = scorer([build_prompt(display.get(n, n), contexts[n]) for n in names])
    table = pd.DataFrame({"name": names, "n_context": [len(contexts[n]) for n in names]})
    keys = [key for _, key, _ in CATEGORIES]
    for j, key in enumerate(keys):
        table[f"p_{key}"] = probs[:, j]
    table["category"] = [keys[j] for j in probs.argmax(axis=1)] if len(names) else []
    return table


def add_features(cands: pd.DataFrame, categories: pd.DataFrame) -> pd.DataFrame:
    """One-hot category columns (cat_<category>); names without a category get all zeros."""
    out = cands.drop(columns=[c for c in CATEGORY_COLUMNS if c in cands], errors="ignore")
    cat = out["name"].map(categories.set_index("name")["category"])
    for _, key, _ in CATEGORIES:
        out[f"cat_{key}"] = (cat == key).astype(float)
    return out


def run(data: str, features_dirs: list[str], out: str, model_id: str = DEFAULT_MODEL, max_context: int = 5,
        params: Params = Params(), cache_dir: str | None = None, scorer: Scorer | None = None, log=print) -> dict:
    """Categorize every candidate name of the given features folders (first one = real data)."""
    tables = [pd.read_parquet(Path(d) / "candidates.parquet") for d in features_dirs]
    before = first_candidate_weeks(tables[0])
    display = {}
    for t in tables:
        display.update(dict(zip(t["name"], t["display"])))
    names = sorted(display)
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    cache = target / "categories.parquet"
    old = pd.read_parquet(cache) if cache.exists() else None
    meta_path = target / "category_card.json"
    if old is not None and meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta.get("model") != model_id or meta.get("category_version") != CATEGORY_VERSION:
            old = None
    todo = [n for n in names if old is None or n not in set(old["name"])]
    log(f"{len(names)} candidate names, {len(todo)} to categorize")
    if todo:
        contexts = collect_contexts(data, todo, before, params, max_context, cache_dir)
        with gzip.open(target / "contexts.jsonl.gz", "wt" if old is None else "at", encoding="utf-8") as f:
            for n in todo:
                f.write(json.dumps({"name": n, "first_candidate_week": before.get(n), "context": contexts[n]}) + "\n")
        new = classify(contexts, display, scorer or llm_scorer(model_id, log=log))
        table = new if old is None else pd.concat([old, new], ignore_index=True)
    else:
        table = old
    table = table.sort_values("name").reset_index(drop=True)
    table.to_parquet(cache, index=False)
    meta = {"category_version": CATEGORY_VERSION, "model": model_id, "max_context": max_context,
            "context_sources": list(CONTEXT_SOURCES), "names": int(len(table)),
            "real_candidate_names": len(before), "counts": table["category"].value_counts().to_dict(),
            "no_context": int((table["n_context"] == 0).sum()), "features_dirs": features_dirs}
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    log(f"wrote {cache}: {meta['counts']}")
    return meta
