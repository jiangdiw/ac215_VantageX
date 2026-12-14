"""Tests for load, features and labels: unit tests of single functions, and integration tests that run the real
load, features and build steps together on synthetic data."""
import json
import random

import numpy as np
import pandas as pd
import pytest

from trends import build, features, load as load_mod
from trends.config import Params

from .helpers import N_WEEKS, item, story, write_version

# Small windows so that 20 synthetic weeks leave room for history and labels.
PARAMS = Params(n_weeks=N_WEEKS, min_total_docs=5, top_k=5, min_obs=3, label_skip=2, label_span=4)


@pytest.fixture()
def version(tmp_path):
    """Fixture: a synthetic data version (manifest + per-source jsonl.gz) built from the seeded `story` rows."""
    return write_version(tmp_path / "v", story(random.Random(0)))


def test_week_grid_uses_complete_weeks_before_cutoff():
    """Unit test: load.week_grid returns only the complete Monday weeks before a mid-week cutoff, not the partial cutoff week.

    Input: a Wednesday cutoff, 2026-11-04. Checks: the grid is the 3 complete Monday weeks before it.
    Why: a partial week would look like a sudden drop in counts and distort burst scores and labels.
    """
    from datetime import date
    weeks = load_mod.week_grid(date(2026, 11, 4), 3)          # a Wednesday
    assert [w.isoformat() for w in weeks] == ["2026-10-12", "2026-10-19", "2026-10-26"]


def test_week_grid_monday_cutoff_keeps_the_week_just_ended():
    """Unit test: a Monday cutoff (the scheduled freeze day) keeps the Monday-to-Sunday week that just ended.

    Input: cutoffs on Sunday 2026-12-13 and Monday 2026-12-14. Checks: the Monday grid ends with the week of
    2026-12-07 (through Sunday 12-13); the Sunday grid ends a week earlier, with 2026-11-30.
    Why: the freeze runs on Mondays so that each data version's newest week is the one that just ended; with a
    Sunday freeze that week was still partial, was dropped, and every version ran a week behind.
    """
    from datetime import date
    assert load_mod.week_grid(date(2026, 12, 14), 2)[-1].isoformat() == "2026-12-07"   # Monday
    assert load_mod.week_grid(date(2026, 12, 13), 2)[-1].isoformat() == "2026-11-30"   # Sunday


def test_lasting_and_fading_names_get_opposite_labels(version, tmp_path):
    """Integration test: on the synthetic story, build.run labels the lasting name SparseRL y=1 and the fading name WMT26 y=0.

    SparseRL keeps going and also shows up on GitHub; WMT26 fades. Also checks that the data card is written.
    The real load, features and label code run together.
    Why: end-to-end check that the 'lasting' label and the cross-platform feature n_sources_cross behave as designed.
    """
    build.run(str(version), str(tmp_path / "out"), PARAMS, log=lambda *_: None)
    cands = pd.read_parquet(tmp_path / "out" / "candidates.parquet")
    arxiv = cands[cands.source == "arxiv"].set_index("name")
    assert arxiv.loc["sparserl", "y"] == 1
    assert arxiv.loc["wmt26", "y"] == 0
    # SparseRL is also on GitHub, WMT26 is not: the cross-platform feature sees the difference
    assert arxiv.loc["sparserl", "n_sources_cross"] >= 2
    assert arxiv.loc["wmt26", "n_sources_cross"] == 1
    assert arxiv.loc["sparserl", "display"] == "SparseRL"
    card = json.loads((tmp_path / "out" / "data_card.json").read_text())
    assert card["data_version"] == "test0001" and card["candidates"]["total"] == len(cands)


def test_features_never_read_the_future(version):
    """Integration test: randomizing all weeks >= t leaves the burst score z and every feature of a candidate judged at week t unchanged.

    Setup: the real load, count, candidates, burst and features_at steps run together on the synthetic story.
    Why: guards against look-ahead leakage, which would make the evaluation AUC look better than it really is.
    """
    corpus = load_mod.load(str(version), PARAMS)
    counts = features.count(corpus, PARAMS)
    cands = features.candidates(counts, corpus, PARAMS)
    rng = np.random.default_rng(1)
    for _, cand in cands.iterrows():
        i, j = int(cand.week_idx), counts.vocab.index(cand["name"])
        before = features.features_at(counts, cand.source, j, i, cand.z, PARAMS)
        changed = features.Counts(**{**counts.__dict__,
                                     "mats": {s: m.copy() for s, m in counts.mats.items()},
                                     "docs": {s: d.copy() for s, d in counts.docs.items()}})
        for s in changed.mats:
            changed.mats[s][i:] = rng.integers(0, 50, size=changed.mats[s][i:].shape)
            changed.docs[s][i:] = rng.integers(50, 500, size=changed.docs[s][i:].shape)
        z, _ = features.burst(changed.mats[cand.source], changed.docs[cand.source], i, PARAMS)
        assert z[j] == pytest.approx(cand.z)
        after = features.features_at(changed, cand.source, j, i, z[j], PARAMS)
        assert before == after, cand["name"]


def test_recent_candidates_are_unlabeled(version, tmp_path):
    """Integration test: after build.run, candidates in the last future_weeks weeks have labelable=False and a missing y.

    Why: their label window lies after the cutoff, so any label would be invented; these are exactly the rows that get scored.
    """
    build.run(str(version), str(tmp_path / "out"), PARAMS, log=lambda *_: None)
    cands = pd.read_parquet(tmp_path / "out" / "candidates.parquet")
    late = cands[cands.week_idx > N_WEEKS - PARAMS.future_weeks]
    assert not late["labelable"].any() and late["y"].isna().all()


def test_null_test_keeps_documents_but_moves_weeks(version):
    """Unit test: with null_seed set, load shuffles which week each document sits in but keeps weekly totals and document counts.

    Totals and counts are compared per source.
    Why: the null test must destroy only the timing signal, so the gate compares the model with a fair chance baseline.
    """
    real = load_mod.load(str(version), PARAMS)
    null = load_mod.load(str(version), Params(**{**PARAMS.__dict__, "null_seed": 0}))
    for source in real.week_idx:
        # all documents are shuffled together, so weekly totals stay and only which document sits where changes
        assert np.array_equal(real.docs_per_week[source], null.docs_per_week[source])
        assert len(real.week_idx[source]) == len(null.week_idx[source])
        assert not np.array_equal(real.week_idx[source], null.week_idx[source])


def test_uncleaned_version_applies_collector_rules(tmp_path):
    """Integration test: loading a version marked not cleaned makes load apply the clean.v1 collector rules.

    Checks: the Spanish Bluesky post is dropped as non_english and the English one is kept.
    Why: raw snapshots must get the same filtering as pre-cleaned ones, or features would depend on which version was loaded.
    """
    rows = [item("bluesky", 1, 3, text="Trying the new GPT-5 model for coding, the results are great"),
            item("bluesky", 2, 3, text="Hoy probamos el modelo GPT-5 y la verdad es que nos gusta mucho para todo",
                 extra={"langs": ["es"]})]
    folder = write_version(tmp_path / "raw", rows, cleaned=False)
    corpus = load_mod.load(str(folder), PARAMS)
    assert corpus.stats["bluesky"]["kept"] == 1
    assert corpus.stats["bluesky"]["non_english"] == 1
    assert corpus.cleaning["applied_here"] == "clean.v1"


def test_items_outside_the_window_are_dropped(tmp_path):
    """Unit test: load drops an item dated 1970 (outside the week grid) and counts it in stats['bluesky']['outside_window'].

    Why: bad or out-of-range timestamps must not be put into a week, where they could create fake bursts.
    """
    rows = [item("bluesky", 1, 3, text="GPT-5 is out"),
            {**item("bluesky", 2, 3, text="GPT-5 is out"), "created_at": "1970-01-01T00:00:00Z"}]
    corpus = load_mod.load(str(write_version(tmp_path / "v", rows)), PARAMS)
    assert corpus.stats["bluesky"]["outside_window"] == 1


def test_label_uses_shares_so_a_growing_source_does_not_make_names_last(tmp_path):
    """Integration test: build.run labels FlatNet y=0 because its share falls while arXiv grows 4x, although it keeps 6 docs a week.

    FlatNet keeps those 6 docs a week after its burst.
    Why: the label must use shares, not raw counts, or a growing source would make every name look lasting.
    """
    rows, n = [], 0
    for week in range(N_WEEKS):
        for _ in range(30 if week < 10 else 120):
            n += 1
            rows.append(item("arxiv", n, week, title="Notes on encoders", text="We study a method."))
        if week >= 8:
            for _ in range(6):
                n += 1
                rows.append(item("arxiv", n, week, title="FlatNet results", text="FlatNet."))
    build.run(str(write_version(tmp_path / "v", rows)), str(tmp_path / "out"), PARAMS, log=lambda *_: None)
    cands = pd.read_parquet(tmp_path / "out" / "candidates.parquet").set_index("name")
    assert cands.loc["flatnet", "label_later_docs"] >= 6
    assert cands.loc["flatnet", "y"] == 0
