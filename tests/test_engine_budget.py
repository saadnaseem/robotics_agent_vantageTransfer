"""media_transfer.find_volumes_bulk in budget mode + build_design stale-plate cleanup."""

from __future__ import annotations

import pandas as pd

import build_design
import media_transfer as mt


def lookup(**tiers):
    """{comp: (high_conc, low_conc)} -> stock_lookup in the engine's shape."""
    out = {}
    for comp, (h, l) in tiers.items():
        out[comp] = {"high": [{"plate": "high_S1", "well": "A1", "conc": h}] if h else None,
                     "low": [{"plate": "low_S1", "well": "C1", "conc": l}] if l else None}
    return out


def run(targets: dict, allow_sub_min=True, add_culture=False, **kw):
    df = pd.DataFrame(targets, index=["W1"])
    flags: list[dict] = []
    vols, levels, errs, warns = mt.find_volumes_bulk(
        df, 1300, 10.0, 100, lookup(a=(100, 10), b=(100, 10)), 1e-6, add_culture, 10.0,
        selection="budget", allow_sub_min=allow_sub_min, hard_min=1.0, flags=flags, **kw)
    return vols, levels, errs, flags


def test_fitting_well_is_dispensed_with_water_and_no_flags():
    vols, levels, errs, flags = run({"a": 1.0, "b": 0.5})
    assert not errs and not [f for f in flags if f["type"] != "stock_switched"]
    assert abs(vols.loc["W1"].sum() - 1300) < 1e-6          # doses + FixedBase + Water == well volume


def test_infeasible_well_is_excluded_zeroed_and_flagged():
    vols, levels, errs, flags = run({"a": 90.0, "b": 90.0})  # 1170 + 1170 uL on HIGH: cannot fit 1290
    assert [f["type"] for f in flags] == ["excluded_well"]
    assert (vols.loc["W1"] == 0).all()                       # no doses, no FixedBase, no Water
    assert not errs                                          # exclusion is not an overfill error
    assert vols.attrs["excluded"] == ["W1"]


def test_sub_min_is_used_and_flagged_only_when_allowed():
    # a=95 -> 1235 uL (HIGH). b=0.6 -> 78 uL on LOW (total 1313 > 1290) or 7.8 uL on HIGH (sub-min, total 1242.8)
    vols, levels, errs, flags = run({"a": 95.0, "b": 0.6}, allow_sub_min=True)
    sub = [f for f in flags if f["type"] == "sub_min_transfer" and f["component"] == "b"]
    assert len(sub) == 1 and sub[0]["volume_uL"] == 7.8 and levels.loc["W1", "b"] == "high"
    _, _, _, flags2 = run({"a": 95.0, "b": 0.6}, allow_sub_min=False)
    assert [f["type"] for f in flags2] == ["excluded_well"]   # same well, sub-min forbidden -> excluded


def test_water_below_minimum_is_flagged():
    # a: 1.0 -> 13 uL, b: 0 ; budget leaves a large water volume, so craft a tiny residual instead:
    # a = 99.0 -> 1287 uL on HIGH => water = 1290 - 1287 = 3 uL (< 10) must be flagged
    _, _, errs, flags = run({"a": 99.0})
    assert not errs
    water = [f for f in flags if f["type"] == "sub_min_transfer" and f["component"] == "Water"]
    assert len(water) == 1 and water[0]["volume_uL"] == 3.0


def test_culture_added_to_all_wells_reduces_the_budget():
    # without culture 1287 uL fits; with a 13 uL culture the 1290 budget is exceeded -> excluded, not an overfill
    _, _, errs, flags = run({"a": 99.0}, add_culture=True)
    assert [f["type"] for f in flags] == ["excluded_well"] and not errs


def test_build_design_removes_plates_from_an_older_larger_design(tmp_path):
    master = pd.DataFrame({"Condition_ID": ["x", "y"], "Plate": [1, 2], "Well": ["A1", "A1"], "a": [1.0, 2.0]})
    (tmp_path / "input").mkdir()
    for k in (1, 2, 3, 4):
        (tmp_path / "input" / f"plate{k}.csv").write_text("old")
    build_design.write_plate_files(master, ["a"], 2, "input/plate{k}.csv", tmp_path)
    left = sorted(p.name for p in (tmp_path / "input").glob("plate*.csv"))
    assert left == ["plate1.csv", "plate2.csv"]
    assert "old" not in (tmp_path / "input" / "plate1.csv").read_text()
