"""Spec 003 — suggest_stocks: vectorised scorer == engine rule, bounded search, adoption round-trip."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import feasibility
import suggest_stocks as ss
from profile import default_profile_path, load_profile

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def real():
    prof = load_profile(default_profile_path(ROOT), root=ROOT)
    design, comps, tiers, caps, units, wells = ss.load_inputs(prof, ROOT / "input" / "components.csv")
    p = prof["params"]
    scorer = ss.Scorer(design[comps].to_numpy(), comps, wells, p["well_volume"], p["fixed_base_volume"],
                       p["min_transfer_volume"], p["hard_min_transfer_volume"], p["allow_sub_min_transfers"])
    return prof, design, comps, tiers, scorer


def _compare(scorer, design, comps, tiers, p):
    P = scorer.plan_many(tiers)
    for i, row in design.iterrows():
        tg = {c: float(row[c]) for c in comps}
        w = feasibility.plan_well(tg, tiers, p["well_volume"], p["well_volume"] - p["fixed_base_volume"],
                                  p["min_transfer_volume"], p["hard_min_transfer_volume"], p["allow_sub_min_transfers"])
        assert w.feasible == bool(P.feasible[i]), i
        if w.feasible:
            assert {c: lvl == "low" for c, lvl in w.levels.items()} == {c: bool(P.low[i, j]) for j, c in enumerate(comps) if tg[c] > 1e-6}
            assert len(w.sub_min) == P.n_sub[i] and abs(w.total - P.total[i]) < 1e-6


def test_vectorised_scorer_equals_engine_rule_on_real_design(real):
    prof, design, comps, tiers, scorer = real
    _compare(scorer, design, comps, tiers, prof["params"])


def test_vectorised_scorer_equals_engine_rule_on_random_stocks(real):
    prof, design, comps, tiers, scorer = real
    rng = np.random.default_rng(0)
    for _ in range(5):
        t2 = {c: {"high": v["high"] * float(rng.choice([0.5, 1, 2])), "low": v["low"] * float(rng.choice([0.5, 1, 2]))}
              for c, v in tiers.items()}
        _compare(scorer, design, comps, t2, prof["params"])


def test_bounds_and_determinism_and_never_worse(real):
    prof, *_ = real
    a = ss.suggest(prof, ROOT / "input" / "components.csv")
    b = ss.suggest(prof, ROOT / "input" / "components.csv")
    assert a["proposed_stocks"] == b["proposed_stocks"]                           # deterministic
    assert (a["proposal"]["excluded_wells"], a["proposal"]["sub_min_transfers"]) <= \
           (a["baseline"]["excluded_wells"], a["baseline"]["sub_min_transfers"])   # never worse
    design = pd.read_csv(ROOT / "input" / "design.csv")
    for c, v in a["proposed_stocks"].items():
        assert v["high"] > design[c].max()                                        # HIGH stronger than every target
        assert v["low"] is None or v["low"] < v["high"]
    assert len([r for r in a["rounds"] if r.get("move")]) <= a["settings"]["max_rounds"]


def test_caps_are_respected(real):
    prof, design, comps, tiers, scorer = real
    caps = {c: v["high"] for c, v in tiers.items()}                               # cap = today's HIGH stock
    best, score, log = ss.search(scorer, tiers, tiers, {c: float(design[c].max()) for c in comps}, caps, 5, [1.25, 1.5, 2, 3], 3)
    assert all(best[c]["high"] <= caps[c] * (1 + 1e-12) for c in comps)


def test_adoption_round_trip_matches_prediction(tmp_path):
    """suggest → adopt --yes → harness run: the run's flags equal the proposal's prediction."""
    for name in ("pipeline", "profiles"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "input").mkdir()
    for f in ("design.csv", "stock_high_S1.csv", "stock_low_S1.csv", "components.csv"):
        shutil.copy2(ROOT / "input" / f, tmp_path / "input" / f)
    shutil.copy2(ROOT / "experiment.yaml", tmp_path / "experiment.yaml")
    run = lambda *a: subprocess.run([sys.executable, "harness.py", *a], cwd=tmp_path / "pipeline",  # noqa: E731
                                    capture_output=True, text=True)
    assert run("run").returncode in (0, 2)                                         # creates the layout
    r = run("suggest-stocks")
    pred = json.loads((tmp_path / "output" / "stock_proposal" / "stock_proposal.json").read_text())["proposal"]
    if pred["stocks_changed"] == 0:                                                # nothing to adopt for this design
        import pytest                                                              # (no stock CSVs are written then)
        pytest.skip("suggest-stocks proposes no change for this project's design")
    before = (tmp_path / "input" / "stock_high_S1.csv").read_text()
    assert run("adopt-stocks", "--from", "../output/stock_proposal").returncode == 0
    assert (tmp_path / "input" / "stock_high_S1.csv").read_text() == before        # dry run changes nothing
    assert run("adopt-stocks", "--from", "../output/stock_proposal", "--yes").returncode == 0
    assert list((tmp_path / "output" / "archive_inputs").iterdir())                # old stocks archived
    after = run("run")
    assert after.returncode in (0, 2), after.stdout + after.stderr                 # config still consistent
    summary = json.loads((tmp_path / "output" / "run_summary.json").read_text())
    assert summary["flags"]["excluded_wells"] == pred["excluded_wells"]
    assert summary["flags"]["sub_min_transfers"] == pred["sub_min_transfers"]


def test_missing_tier_does_not_poison_the_score():
    """Regression (review B1): a component with only one stock tier made every condition look infeasible."""
    sc = ss.Scorer(np.array([[1.0, 1.0]]), ["a", "b"], np.array([4]), 1300, 10, 10, 1, True)
    for tiers in ({"a": {"high": 100.0, "low": None}, "b": {"high": 100.0, "low": 10.0}},
                  {"a": {"high": None, "low": 100.0}, "b": {"high": 100.0, "low": 10.0}}):
        P = sc.plan_many(tiers)
        w = feasibility.plan_well({"a": 1.0, "b": 1.0}, tiers, 1300, 1290, 10, 1, True)
        assert bool(P.feasible[0]) == w.feasible is True
        assert abs(P.total[0] - w.total) < 1e-9


def test_scorer_equals_engine_with_sub_min_disallowed(real):
    prof, design, comps, tiers, _ = real
    p = {**prof["params"], "allow_sub_min_transfers": False}
    wells = np.ones(len(design))
    sc = ss.Scorer(design[comps].to_numpy(), comps, wells, p["well_volume"], p["fixed_base_volume"],
                   p["min_transfer_volume"], p["hard_min_transfer_volume"], False)
    _compare(sc, design, comps, tiers, p)


def test_excluded_control_ranks_worst():
    sc = ss.Scorer(np.array([[120.0], [1.0]]), ["a"], np.array([4, 4]), 1300, 10, 10, 1, True, is_control=[True, False])
    s = sc.score({"a": {"high": 100.0, "low": 10.0}})
    assert s["key"][0] == 4                                   # the control's wells come first in the key
