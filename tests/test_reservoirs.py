"""reservoir_per_stock: numbered reservoirs, overflow, source well = dest well, approved overfill."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import media_transfer as mt

PARAMS = {**mt.DEFAULT_PARAMS, "source_layout": "reservoir_per_stock",
          "source_well_volume": 1000.0, "dead_volume": 300.0}          # 700 µL usable, to force overflow


def _setup(tmp_path):
    hi = pd.DataFrame({"Plate": ["high_A", "high_B"], "Well": "A1", "Component": ["A", "B"], "Concentration": [10.0, 5.0]})
    lo = pd.DataFrame({"Plate": ["low_A", "low_B"], "Well": "A1", "Component": ["A", "B"], "Concentration": [1.0, 0.5]})
    rows = [("high_A", "A1", 400.0), ("high_A", "B1", 400.0), ("s_water", "A1", 600.0),
            ("low_B", "C2", 50.0), ("s_water", "B1", 600.0)]
    wl = pd.DataFrame([{"Source_Plate": s, "Source_Well": "x", "Dest_Plate": "dest_1", "Dest_Well": w, "Transfer_Vol": v}
                       for s, w, v in rows])
    path = tmp_path / "transfer_instructions_plate1.csv"
    wl.to_csv(path, index=False)
    return hi, lo, [{"plate": 1, "out_worklist": str(path)}], path


def test_ids_overflow_and_well_alignment(tmp_path):
    hi, lo, plates, path = _setup(tmp_path)
    rep = mt.assign_reservoirs(plates, hi, lo, PARAMS, tmp_path, verbose=False)
    names = sorted((r["reservoir"] for r in rep), key=lambda n: int(n[1:].split("_")[0]))
    # S1–S2 HIGH, S3–S4 LOW, S5 water, then overflow continues the numbering
    assert names[:5] == ["S1_high_A", "S2_high_B", "S3_low_A", "S4_low_B", "S5_water"]
    assert [r["reservoir"] for r in rep][:2] == ["S1_high_A", "S6_high_A"]   # report groups a stock's reservoirs
    out = pd.read_csv(path)
    assert (out["Source_Well"] == out["Dest_Well"]).all()
    assert list(out["Source_Plate"]) == ["S1_high_A", "S6_high_A", "S5_water", "S4_low_B", "S7_water"]
    by = {r["reservoir"]: r for r in rep}
    assert by["S6_high_A"]["used_uL"] == 400 and by["S1_high_A"]["prepare_uL"] == 700
    assert all(r["used_uL"] <= 700 for r in rep)                                    # never into dead volume
    assert by["S2_high_B"]["prepare_uL"] == 0                                       # unused → nothing to prepare
    deck = pd.read_csv(tmp_path / "stock_all_final.csv")
    assert set(deck["Plate"]) == set(names) and (tmp_path / "reservoir_volumes.csv").exists()


def test_load_seed_plate_names_reservoirs(tmp_path):
    p = tmp_path / "s.csv"
    pd.DataFrame({"Well": ["A1", "A2"], "Component": ["Phosphates", "PQQ"], "Concentration": [500, 0.035]}).to_csv(p, index=False)
    df = mt.load_seed_plate(p, "high_S1", PARAMS, "high")
    assert list(df["Plate"]) == ["high_Phosphates", "high_PQQ"] and set(df["Well"]) == {"A1"}
    assert list(mt.load_seed_plate(p, "high_S1")["Plate"]) == ["high_S1", "high_S1"]   # legacy unchanged


def test_overfill_only_for_approved_wells():
    lookup = {"a": {"high": [{"plate": "h", "well": "A1", "conc": 100.0}], "low": None}}
    df = pd.DataFrame({"a": [90.0, 90.0]}, index=["W1", "W2"])                       # 1170 µL > 1050 budget
    flags = []
    vols, *_ = mt.find_volumes_bulk(df, 1300, 10, 100, lookup, 1e-6, False, 250, selection="budget",
                                    allow_sub_min=True, hard_min=1, flags=flags,
                                    overfill_wells={"W1"}, max_overfill_pct=12.0)
    kinds = {f["well"]: f["type"] for f in flags}
    assert kinds == {"W1": "overfilled_well", "W2": "excluded_well"}
    assert vols.loc["W1", "a"] == 1170 and vols.loc["W1", "Water"] == 0 and (vols.loc["W2"] == 0).all()
