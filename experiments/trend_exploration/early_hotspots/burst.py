"""Keyword-free term burst detection (no term list is given to the detector).

For every term (unigram or bigram) and week t, using only data before t:
  obs = documents containing the term in the last RECENT weeks
  exp = the term's document share in the BASE weeks before that x documents in the last RECENT weeks
  z   = (obs - exp) / sqrt(max(exp, 1))      # brand-new terms have exp ~ 0, so z ~ obs
Each week the terms are ranked by z; terms with obs < MIN_OBS are ignored.
"""
import re, numpy as np, pandas as pd
from collections import Counter
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

STOP = set(ENGLISH_STOP_WORDS) | {"using", "based", "via", "use", "new", "paper", "propose", "proposed", "show", "results",
                                  "model", "models", "approach", "method", "methods", "task", "tasks", "data", "work", "hn", "ask", "show hn"}
TOKEN = re.compile(r"[a-z0-9][a-z0-9\-\.]*[a-z0-9]|[a-z0-9]")


def terms(text):
    toks = [t for t in TOKEN.findall(text.lower()) if t not in STOP and not t.isdigit() and len(t) > 1]
    toks = [t[:-1] if t.endswith(".") else t for t in toks]
    return set(toks) | {f"{a} {b}" for a, b in zip(toks, toks[1:])}


def weekly_doc_freq(df, text_col="text", date_col="date", extractor=None):
    """df: one row per document -> (term x week) document counts, and documents per week."""
    week = pd.to_datetime(df[date_col]).dt.to_period("W-SUN").dt.start_time
    per_week = {}
    for w, texts in df.groupby(week)[text_col]:
        c = Counter()
        for t in texts:
            c.update((extractor or terms)(t))
        per_week[w] = c
    vocab = Counter()
    for c in per_week.values():
        vocab.update({k: v for k, v in c.items()})
    keep = [k for k, v in vocab.items() if v >= 10]  # drop terms that never reach 10 documents in total
    weeks = sorted(per_week)
    mat = pd.DataFrame({w: {k: per_week[w].get(k, 0) for k in keep} for w in weeks}).T.fillna(0).astype(np.int32)
    return mat, week.value_counts().sort_index().reindex(weeks)


def burst_z(mat, docs, recent=2, base=8):
    obs = mat.shift(1).rolling(recent).sum()
    share = mat.shift(1 + recent).rolling(base).sum().div(docs.shift(1 + recent).rolling(base).sum(), axis=0)
    exp = share.mul(docs.shift(1).rolling(recent).sum(), axis=0)
    return (obs - exp) / np.sqrt(exp.clip(lower=1)), obs


def top_terms(z, obs, k=20, min_obs=5):
    out = {}
    for w in z.index:
        s = z.loc[w].where(obs.loc[w] >= min_obs).dropna()
        out[w] = s.nlargest(k)
    return out


# ---- "name-like" terms: new things usually get names (o1, DeepSeek-R1, GRPO, MCP, Mamba-2, KANs, LoRA ...)
RAW_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\.]*[A-Za-z0-9]")
COMMON_CAPS = {"AI", "LLM", "LLMS", "NLP", "API", "US", "UK", "EU", "HN", "PDF", "CEO", "IT", "OK", "TV", "PC", "AM", "PM", "USA"}


def name_terms(text):
    out = set()
    for t in RAW_TOKEN.findall(text):
        t = t.rstrip(".")
        has_digit, has_alpha = any(c.isdigit() for c in t), any(c.isalpha() for c in t)
        acronym = len(t) >= 2 and sum(c.isupper() for c in t) >= 2 and t.upper().rstrip("S") not in COMMON_CAPS
        camel = re.search(r"[a-z][A-Z]", t) is not None
        hyphen_name = "-" in t and any(c.isupper() for c in t)
        if (has_digit and has_alpha) or acronym or camel or hyphen_name:
            out.add(t.lower())
    return out
