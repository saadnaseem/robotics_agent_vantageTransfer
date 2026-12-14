"""feasibility.plan_well / run_iterations — budget-aware stock selection (OQ-7, OQ-9)."""

from __future__ import annotations

import pandas as pd

from feasibility import greedy_total, plan_well, run_iterations

V, BUDGET, VMIN, HMIN = 1300, 1290, 10.0, 1.0
TIERS = {
    "a": {"high": 100.0, "low": 10.0},     # 1 unit target -> 13 uL high / 130 uL low
    "b": {"high": 100.0, "low": 10.0},
    "c": {"high": 100.0, "low": None},     # no low tier
}


def plan(targets, allow_sub_min=True, budget=BUDGET):
    return plan_well(targets, TIERS, V, budget, VMIN, HMIN, allow_sub_min)


def test_fitting_well_keeps_greedy_choice_and_is_unflagged():
    p = plan({"a": 1.0, "b": 0.5})              # a: 13 uL high; b: 6.5 uL high < min -> greedy picks low (65 uL)
    assert p.feasible and not p.sub_min
    assert p.levels == {"a": "high", "b": "low"} and not p.switched
    assert p.total == round(13 + 65, 2)


def test_tier_switch_to_make_the_well_fit():
    # all-low would need 13*10 + ... > budget; high for the big one makes it fit without sub-min
    p = plan({"a": 9.0, "b": 0.6}, budget=200)   # a: 117 uL high / 1170 low; b: 7.8 high / 78 low
    assert p.feasible
    assert p.levels["a"] == "high" and p.levels["b"] == "low"
    assert p.total <= 200 and not p.sub_min


def test_sub_min_used_only_when_needed_and_reported():
    # b low = 78 uL, a high = 117 -> 195 fits 190? no: budget 150 forces b to high (7.8 uL, sub-min)
    p = plan({"a": 9.0, "b": 0.6}, budget=130)
    assert p.feasible and p.sub_min == ["b"]
    assert p.volumes["b"] == 7.8 and p.levels["b"] == "high"


def test_sub_min_disallowed_makes_the_same_well_infeasible():
    p = plan({"a": 9.0, "b": 0.6}, allow_sub_min=False, budget=130)
    assert not p.feasible and "uL" in p.reason


def test_hard_minimum_is_never_violated():
    p = plan({"c": 0.05})                       # 0.65 uL on the only (high) stock < hard_min 1.0
    assert not p.feasible and "no stock gives a dose" in p.reason


def test_infeasible_well_reports_how_far_over():
    p = plan({"a": 9.0, "b": 9.0}, budget=200)  # smallest doses: 117 + 117 = 234 > 200
    assert not p.feasible and p.needed_min_total == 234.0


def test_zero_and_nan_targets_are_skipped_and_unknown_component_fails():
    assert plan({"a": 0.0, "b": float("nan")}).feasible
    assert not plan({"zzz": 1.0}).feasible


def test_run_iterations_never_gets_worse_and_never_edits_design():
    design = pd.DataFrame({"Condition_ID": ["ok", "tight", "hopeless"],
                           "a": [1.0, 9.0, 12.0], "b": [0.5, 0.6, 12.0], "is_control": [False] * 3})
    before = design.copy()
    rep = run_iterations(design, TIERS, V, 1300 - 130, VMIN, HMIN)     # budget 130
    inf = [it["infeasible_conditions"] for it in rep["iterations"][:3]]
    assert inf == sorted(inf, reverse=True)                              # monotone non-increasing
    assert rep["status"] == "PARTIAL" and rep["remaining_infeasible_ids"] == ["hopeless"]
    assert rep["advice"][0]["condition"] == "hopeless"
    pd.testing.assert_frame_equal(design, before)


def test_greedy_total_matches_legacy_rule():
    assert greedy_total({"a": 1.0, "b": 0.5}, TIERS, V, VMIN) == round(13 + 65, 2)
