"""Spec 004 — stock planner. Part 1 ports tests.html from
github.com/saadnaseem/media_optimization_workflow (Stock_concentrations) to prove parity with core.js."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import stock_planner as sp
from media_transfer import load_seed_plate

FIX = Path(__file__).resolve().parent / "fixtures" / "stock_planner"
BASE = {"Vf": 1000, "Vmin": 10, "Vmax": 950}


def approx(a, b, rel=1e-9):
    assert math.isclose(a, b, rel_tol=rel, abs_tol=1e-12), (a, b)


# ---------------- parity: reachableRange / volumeFor ----------------
def test_reachable_range_basic_and_linear():
    lo, hi = sp.reachable_range(1, 1000, 10, 950)
    approx(lo, 0.01), approx(hi, 0.95)
    a, b = sp.reachable_range(1, 1000, 10, 950), sp.reachable_range(10, 1000, 10, 950)
    approx(b[0], a[0] * 10), approx(b[1], a[1] * 10)


@pytest.mark.parametrize("args", [(1, 1000, 0, 100), (1, 1000, 10, 10), (0, 1000, 10, 950)])
def test_reachable_range_rejects_bad_inputs(args):
    with pytest.raises(ValueError):
        sp.reachable_range(*args)


def test_volume_for_round_trips():
    approx(sp.volume_for(0.5, 10, 1000), 50)
    r = sp.reachable_range(5, 1000, 10, 950)
    approx(sp.volume_for(r[0], 5, 1000), 10), approx(sp.volume_for(r[1], 5, 1000), 950)


# ---------------- parity: suggestStocks ----------------
def suggest(**kw):
    return sp.suggest_stocks(**{**BASE, "overlap": 1.2, **kw})


def cover(Cmin, Cmax, r):
    return sp.coverage(Cmin, Cmax, r["CsLow"], r["CsHigh"], **BASE)


def test_single_stock_when_ratio_fits():
    r = suggest(Cmin=1, Cmax=50, CsMax=10000)
    assert r["single_stock"] and r["reach_low"][0] <= 1 + 1e-9 and r["reach_high"][1] >= 50 - 1e-9


def test_two_stocks_for_wide_range_without_gap():
    r = suggest(Cmin=0.01, Cmax=10, CsMax=10000)
    assert not r["single_stock"] and r["CsLow"] < r["CsHigh"]
    assert cover(0.01, 10, r)["gaps"] == []


def test_crossover_is_geometric_mean_and_matches_core_js_formula():
    r = suggest(Cmin=0.01, Cmax=100, CsMax=1e6)
    approx(r["crossover"], math.sqrt(0.01 * 100))
    approx(r["CsLow"], 1 * math.sqrt(1.2) * 1000 / 950)       # (crossover·√ov)·Vf/Vmax
    approx(r["CsHigh"], 1 / math.sqrt(1.2) * 1000 / 10)       # (crossover/√ov)·Vf/Vmin


def test_cap_clip_warns_and_leaves_gap():
    r = suggest(Cmin=0.01, Cmax=100, CsMax=5)
    assert r["clipped_high"] and r["warnings"] and cover(0.01, 100, r)["gaps"]


def test_point_target_uses_middle_volume():
    r = suggest(Cmin=5, Cmax=5, CsMax=100)
    assert r["single_stock"] and 10 <= sp.volume_for(5, r["CsLow"], 1000) <= 950


@pytest.mark.parametrize("kw", [dict(Cmin=0, Cmax=1, CsMax=100), dict(Cmin=10, Cmax=1, CsMax=100),
                                dict(Cmin=1, Cmax=10, CsMax=0), dict(Cmin=1, Cmax=10, CsMax=100, overlap=0.5)])
def test_suggest_rejects_bad_inputs(kw):
    with pytest.raises(ValueError):
        suggest(**kw)


@pytest.mark.parametrize("vols", [dict(Vf=0, Vmin=10, Vmax=950), dict(Vf=1000, Vmin=0, Vmax=950), dict(Vf=1000, Vmin=950, Vmax=950)])
def test_suggest_rejects_bad_volumes(vols):
    with pytest.raises(ValueError):
        sp.suggest_stocks(Cmin=1, Cmax=10, CsMax=100, **vols)


def test_no_cap_no_clipping():
    r = sp.suggest_stocks(Cmin=0.01, Cmax=100, CsMax=None, **BASE)
    assert not r["clipped_high"] and not r["clipped_low"]


# ---------------- parity: coverage ----------------
def test_coverage_cases_from_tests_html():
    c = sp.coverage(0.1, 10, 1, 11, **BASE)
    assert c["gaps"] == []
    c = sp.coverage(0.1, 10, 1, 100, **BASE)
    assert len(c["gaps"]) == 1 and math.isclose(c["gaps"][0][0], 0.95) and math.isclose(c["gaps"][0][1], 1)
    c = sp.coverage(0.02, 0.9, 1, 1, **BASE)
    assert c["gaps"] == [] and len(c["bands"]) == 1
    assert [round(x, 9) for x in sp.coverage(0.01, 5, 1, 1, **BASE)["gaps"][0]] == [0.95, 5]
    assert [round(x, 9) for x in sp.coverage(0.001, 0.5, 1, 1, **BASE)["gaps"][0]] == [0.001, 0.01]
    assert sp.coverage(0.5, 0.5, 1, 1, **BASE)["gaps"] == []
    c = sp.coverage(15000, 15000, 500, 500, **BASE)                 # REE/Succinate regression
    assert c["gaps"] == [[15000, 15000]] and c["covered"] == []


# ---------------- parity: parser ----------------
def test_parser_cases():
    r = sp.parse_components_csv("component,low_final_conc,high_final_conc\nphosphate,0.1,50\n")
    assert r["errors"] == [] and r["rows"][0]["name"] == "phosphate" and r["rows"][0]["units"] == "mM"
    r = sp.parse_components_csv("component,low_final_conc,high_final_conc,units,max_stock_conc\nphos,0.1,50,mM,500\n")
    assert r["rows"][0]["CsMax"] == 500
    r = sp.parse_components_csv("high_final_conc,component,low_final_conc\n50,phos,0.1\n")
    assert (r["rows"][0]["Cmin"], r["rows"][0]["Cmax"]) == (0.1, 50)
    assert len(sp.parse_components_csv("﻿component,low_final_conc,high_final_conc\r\nphos,0.1,50\r\n")["rows"]) == 1
    assert len(sp.parse_components_csv("# c\n\ncomponent,low_final_conc,high_final_conc\n# x\nphos,0.1,50\n")["rows"]) == 1
    with pytest.raises(ValueError, match="Missing required column"):
        sp.parse_components_csv("component,low_final_conc\nphos,0.1\n")
    assert len(sp.parse_components_csv("component,low_final_conc,high_final_conc\nphos,abc,50\n")["errors"]) == 1
    assert len(sp.parse_components_csv("component,low_final_conc,high_final_conc\nphos,50,1\n")["errors"]) == 1
    assert len(sp.parse_components_csv("component,low_final_conc,high_final_conc\nphos,0,50\nbad,-1,10\n")["errors"]) == 2
    assert sp.parse_components_csv('component,low_final_conc,high_final_conc\n"sodium, salt",0.1,50\n')["rows"][0]["name"] == "sodium, salt"
    with pytest.raises(ValueError):
        sp.parse_components_csv("")
    r = sp.parse_components_csv("Component,Low Concentration,High Concentration,Dilution Factor\nPhosphates,0.1,50,1.0\nPQQ,0.001,1,1.0\n")
    assert len(r["rows"]) == 2 and r["rows"][0]["dilution_factor"] == 1.0
    assert [sp.norm_header(h) for h in ("Component", "Low Concentration", "High Concentration", "Dilution Factor",
                                        "Max Stock Conc", "  units  ")] == \
           ["component", "low_final_conc", "high_final_conc", "dilution_factor", "max_stock_conc", "units"]
    assert len(sp.parse_components_csv("Component,Low Concentration,High Concentration,Dilution Factor\nP,1,10,-2\n")["errors"]) == 1


def test_github_example_files_parse():
    for name in ("example_components.csv", "Media_component_concentration_range_REE.csv"):
        r = sp.parse_components_csv((FIX / name).read_text())
        assert r["rows"] and not r["errors"]


# ---------------- parity: plate CSV + fmtNum ----------------
COMPS = [{"name": "Phosphates", "CsLow": 5, "CsHigh": 500}, {"name": "NH4SO4", "CsLow": 10, "CsHigh": 1000},
         {"name": "CoCl2", "CsLow": 0.02, "CsHigh": 0.5}, {"name": "Succinate", "CsLow": 40, "CsHigh": 600},
         {"name": "Methanol", "CsLow": 1500, "CsHigh": 3000}, {"name": "PQQ", "CsLow": 0.0025, "CsHigh": 0.035}]


def test_build_plate_csv_matches_browser_layout():
    hi = sp.build_plate_csv(COMPS, "high").strip().split("\n")
    assert hi == ["Well,Component,Concentration", "A1,Phosphates,500", "A2,NH4SO4,1000", "A3,CoCl2,0.5",
                  "A4,Succinate,600", "A5,Methanol,3000", "A6,PQQ,0.035"]
    lo = sp.build_plate_csv(COMPS, "low").strip().split("\n")
    assert lo[1] == "C1,Phosphates,5" and lo[6] == "C6,PQQ,0.0025"
    big = [{"name": f"c{i}", "CsLow": i + 1, "CsHigh": (i + 1) * 10} for i in range(8)]
    assert sp.build_plate_csv(big, "high").split("\n")[7:9] == ["B1,c6,70", "B2,c7,80"]
    assert sp.build_plate_csv(big, "low").split("\n")[7:9] == ["D1,c6,7", "D2,c7,8"]
    with pytest.raises(ValueError, match="Too many"):
        sp.build_plate_csv([{"name": f"x{i}", "CsLow": 1, "CsHigh": 10} for i in range(13)], "high")
    with pytest.raises(ValueError):
        sp.build_plate_csv(COMPS, "medium")
    assert sp.build_plate_csv([{"name": "salt, NaCl", "CsLow": 1, "CsHigh": 10}], "high").split("\n")[1] == 'A1,"salt, NaCl",10'


def test_fmt_num():
    assert [sp.fmt_num(x) for x in (0.035, 3000, 0, None, float("nan"), 0.00001, 1234567)] == \
           ["0.035", "3000", "0", "", "", "0.00001", "1234570"]


def test_harness_layout_is_one_row_of_twelve():
    comps = [{"name": f"c{i}", "CsLow": 1, "CsHigh": 10} for i in range(12)]
    assert sp.build_plate_csv(comps, "high", wells_per_row=12).split("\n")[12] == "A12,c11,10"
    assert sp.build_plate_csv(comps, "low", wells_per_row=12).split("\n")[1] == "C1,c0,1"


# ---------------- spec 004 additions: shared budget ----------------
def rows(*specs):
    return [{"name": n, "Cmin": a, "Cmax": b, "units": "mM", "CsMax": cap} for n, a, b, cap in specs]


def test_budget_fits_and_every_component_covered():
    rep = sp.plan_stocks(rows(("a", 0.1, 50, None), ("b", 1, 10, None)), 1300, 10, 10, 1000)
    assert rep["status"] == "NEEDS_CAPS"                         # fits; flagged only for unknown caps
    assert rep["worst_case_total_uL"] <= (1300 - 10) * 0.9 + 1e-6
    assert all(c["gaps"] == [] for c in rep["components"])


def test_shared_budget_is_what_the_browser_tool_misses():
    # ten wide ranges: each fine alone with the full Vmax, together they overflow one well
    many = rows(*[(f"c{i}", 0.01, 100, None) for i in range(10)])
    alone = [sp.suggest_stocks(0.01, 100, 1300, 10, 1000) for _ in many]
    browser_worst = sum(sp.worst_case_dose(0.01, 100, s["CsLow"], s["CsHigh"], 1300, 10) for s in alone)
    assert browser_worst > 1290                                   # the browser plan would overflow
    rep = sp.plan_stocks(many, 1300, 10, 10, 1000)
    assert rep["status"] == "BEST_EFFORT" and rep["worst_case_total_uL"] <= 1290
    assert any("sub-minimum" in f for c in rep["components"] for f in c["flags"])


def test_caps_respected_and_infeasible_reports_remedy():
    rep = sp.plan_stocks(rows(("a", 0.1, 50, 400), ("b", 1, 10, 200)), 1300, 10, 10, 1000)
    assert all(c["CsHigh"] <= c["cap"] and c["CsLow"] <= c["cap"] for c in rep["components"])
    rep = sp.plan_stocks(rows(("a", 1, 100, 50)), 1300, 10, 10, 1000)   # cap forces 2600 µL for Cmax
    assert rep["status"] == "INFEASIBLE" and rep["components"] == [] and any("well_volume" in r for r in rep["remedies"])


def test_rounding_keeps_coverage_and_three_sig_figs():
    rep = sp.plan_stocks(rows(("a", 0.1, 50, None)), 1300, 10, 10, 1000, sig_figs=3)
    c = rep["components"][0]
    for v in (c["CsHigh"], c["CsLow"]):
        assert len(f"{v:.6g}".replace(".", "").lstrip("0")) <= 3
    assert c["gaps"] == []


def test_more_than_twelve_components_or_duplicates_rejected():
    with pytest.raises(ValueError):
        sp.plan_stocks(rows(*[(f"c{i}", 1, 10, None) for i in range(13)]), 1300, 10, 10, 1000)
    with pytest.raises(ValueError, match="duplicate"):
        sp.plan_stocks(rows(("a", 1, 10, None), ("a", 1, 10, None)), 1300, 10, 10, 1000)


def test_written_files_load_in_the_engine_and_stale_files_are_removed(tmp_path):
    rep = sp.plan_stocks(rows(("a", 0.1, 50, None), ("b", 1, 10, None)), 1300, 10, 10, 1000)
    sp.write_plan(rep, tmp_path, {"a": {"high": "A7", "low": "C7"}})
    hi = load_seed_plate(tmp_path / "stock_high_S1.csv", "high_S1")
    assert list(hi["Well"]) == ["A7", "A1"] and list(hi["Component"]) == ["a", "b"]   # kept position; new one takes the first free well
    bad = sp.plan_stocks(rows(("a", 1, 100, 50)), 1300, 10, 10, 1000)
    sp.write_plan(bad, tmp_path)
    assert not (tmp_path / "stock_high_S1.csv").exists()          # nothing adoptable from an infeasible plan


def test_plate_csv_never_puts_two_components_in_one_well():
    comps = [{"name": "mgso4", "CsLow": 1, "CsHigh": 10, "well_high": "A2"}, {"name": "new", "CsLow": 1, "CsHigh": 10},
             {"name": "sulfate", "CsLow": 1, "CsHigh": 10, "well_high": "A1"}]
    wells = [l.split(",")[0] for l in sp.build_plate_csv(comps, "high", wells_per_row=12).strip().split("\n")[1:]]
    assert len(set(wells)) == 3 and wells[1] == "A3"
    with pytest.raises(ValueError, match="same"):
        sp.build_plate_csv([{"name": "a", "CsLow": 1, "CsHigh": 2, "well_high": "A1"},
                            {"name": "b", "CsLow": 1, "CsHigh": 2, "well_high": "A1"}], "high", wells_per_row=12)


def test_best_effort_keeps_cap_exactly_and_rounds_met_needs():
    many = rows(*[(f"c{i}", 0.01, 100, None) for i in range(9)], ("capped", 0.1, 50, 101.3))
    rep = sp.plan_stocks(many, 1300, 10, 10, 1000)
    assert rep["status"] == "BEST_EFFORT"
    capped = next(c for c in rep["components"] if c["name"] == "capped")
    assert capped["CsHigh"] <= 101.3 and not any("TOP of range" in f for f in capped["flags"])
    assert all("kept unrounded" not in f for c in rep["components"] for f in c["flags"])
