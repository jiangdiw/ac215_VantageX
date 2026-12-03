"""Tests for trends.categorize: unit tests, plus one isolation test of categorize.run with a fake LLM scorer."""
import gzip
import json

import numpy as np
import pandas as pd

from trends import categorize
from trends.config import Params

from .helpers import N_WEEKS, item, write_version

PARAMS = Params(n_weeks=N_WEEKS)


def rows():
    """Synthetic items: GRPOX in earlier arXiv/GitHub items (plus a later one and a Bluesky post), and 8 TabZoo arXiv titles."""
    out = [
        item("arxiv", 1, 3, title="GRPOX: an early method"),
        item("arxiv", 2, 4, title="More GRPOX results"),
        item("arxiv", 3, 12, title="GRPOX after it surfaced"),          # after the first candidate week (10)
        item("bluesky", 4, 2, text="GRPOX is great"),                     # social text is never context
        item("github", 5, 5, title="lab/grpox", text="GRPOX training code", item_id="lab/grpox"),
        item("arxiv", 6, 6, title="Nothing named here"),
    ]
    out += [item("arxiv", 10 + k, 1 + k, title=f"TabZoo benchmark part {k}") for k in range(8)]
    return out


def test_context_comes_only_from_items_before_the_first_candidate_week(tmp_path):
    """Unit test: collect_contexts keeps only arXiv/GitHub items dated before a name's first candidate week, earliest first, at most 5.

    Input: synthetic items around GRPOX, whose first candidate week is 10.
    Why: later items would leak the future into the category feature, and Bluesky post text must never be used as context.
    """
    version = write_version(tmp_path / "v", rows())
    ctx = categorize.collect_contexts(str(version), ["grpox", "tabzoo"], {"grpox": 10}, PARAMS, max_context=5)
    grpox = ctx["grpox"]
    assert len(grpox) == 3
    assert not any("after it surfaced" in c or "great" in c for c in grpox)
    assert grpox[0].startswith("[arXiv paper] GRPOX: an early method")   # earliest first
    assert any(c.startswith("[GitHub] lab/grpox") for c in grpox)
    assert len(ctx["tabzoo"]) == 5 and "part 0" in ctx["tabzoo"][0]      # capped at the earliest five


def fake_scorer(prompts):
    """Puts every name whose context mentions a benchmark in the dataset category, the rest in method."""
    keys = [k for _, k, _ in categorize.CATEGORIES]
    probs = np.full((len(prompts), len(keys)), 0.01)
    for i, p in enumerate(prompts):
        probs[i, keys.index("dataset" if "benchmark part" in p else "method")] = 0.93
    return probs


def test_run_writes_a_text_free_table_and_reuses_the_cache(tmp_path):
    """Isolation test: categorize.run, with the LLM replaced by a fake scorer, writes a text-free category table and reuses its cache.

    Checks: categories.parquet has one category per name and no text columns, contexts.jsonl.gz is written,
    and a rerun categorizes nothing.
    Why: the LLM step is slow, so cached names must not be scored again, and the shared table must not contain collected text.
    """
    version = write_version(tmp_path / "v", rows())
    feats = tmp_path / "features"
    feats.mkdir()
    pd.DataFrame({"name": ["grpox", "tabzoo"], "display": ["GRPOX", "TabZoo"], "week_idx": [10, 12]}).to_parquet(
        feats / "candidates.parquet")
    out = tmp_path / "cat"
    meta = categorize.run(str(version), [str(feats)], str(out), params=PARAMS, scorer=fake_scorer, log=lambda *_: None)
    table = pd.read_parquet(out / "categories.parquet")
    assert dict(zip(table["name"], table["category"])) == {"grpox": "method", "tabzoo": "dataset"}
    assert not any(table[c].dtype == object and table[c].str.len().max() > 20 for c in table)  # no text columns
    assert meta["counts"] == {"method": 1, "dataset": 1}
    with gzip.open(out / "contexts.jsonl.gz", "rt") as f:
        assert len([json.loads(line) for line in f]) == 2

    def must_not_run(prompts):
        """Fake LLM scorer that fails the test if called, proving cached names are not categorized again."""
        raise AssertionError("cached names were categorized again")
    categorize.run(str(version), [str(feats)], str(out), params=PARAMS, scorer=must_not_run, log=lambda *_: None)


def test_category_features_are_one_hot_and_zero_for_unknown_names():
    """Unit test: add_features sets exactly one cat_<category> column to 1 for a categorized name and all zeros for an unknown name.

    An unknown name is one with no category in the table.
    Why: uncategorized names must not get NaN or a fake category when these columns are fed to the model.
    """
    cands = pd.DataFrame({"name": ["a", "b", "c"]})
    cats = pd.DataFrame({"name": ["a", "b"], "category": ["model", "generic"]})
    out = categorize.add_features(cands, cats)
    assert list(out.loc[0, categorize.CATEGORY_COLUMNS]).count(1.0) == 1 and out.loc[0, "cat_model"] == 1
    assert out.loc[1, "cat_generic"] == 1
    assert out.loc[2, categorize.CATEGORY_COLUMNS].sum() == 0


def test_prompt_lists_every_category_letter():
    """Unit test: build_prompt lists every lettered option from categorize.CATEGORIES and includes the given context line.

    Why: a category missing from the prompt could never be chosen by the LLM.
    """
    prompt = categorize.build_prompt("GRPOX", ["[arXiv paper] GRPOX: an early method"])
    for letter, _, _ in categorize.CATEGORIES:
        assert f"\n{letter}. " in prompt
    assert "GRPOX: an early method" in prompt
