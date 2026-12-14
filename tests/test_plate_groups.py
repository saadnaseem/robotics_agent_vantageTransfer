"""layout.plate_groups: each design group gets its own consecutive plates; controls on every plate."""

from __future__ import annotations

import random
from pathlib import Path

import pandas as pd
import pytest

import build_design as bd
from profile import ProfileError, validate_raw

ROOT = Path(__file__).resolve().parent.parent


def test_group_samples_by_prefix_and_rejects_strays():
    g = bd.group_samples(["MPOB_1", "ART2_1", "MPOB_2"], ["MPOB", "ART2"])
    assert g == {"MPOB": ["MPOB_1", "MPOB_2"], "ART2": ["ART2_1"]}
    with pytest.raises(ValueError, match="match no plate group"):
        bd.group_samples(["MPOB_1", "LHS_1"], ["MPOB", "ART2"])
    with pytest.raises(ValueError, match="no designs"):
        bd.group_samples(["MPOB_1"], ["MPOB", "ART2"])


def _profile(tmp_path, n_mpob, n_art, groups):
    ids = [f"MPOB_{i:03d}" for i in range(n_mpob)] + [f"ART2_{i:02d}" for i in range(n_art)]
    d = pd.DataFrame({"Condition_ID": ids + ["ctrl_media", "MP_succinate"], "a": 1.0,
                      "is_control": [False] * len(ids) + [True, True]})
    (tmp_path / "in").mkdir()
    d.to_csv(tmp_path / "in" / "design.csv", index=False)
    stock = pd.DataFrame({"Well": ["A1"], "Component": ["a"], "Concentration": [100.0]})
    stock.to_csv(tmp_path / "in" / "hi.csv", index=False)
    stock.assign(Well="C1", Concentration=10.0).to_csv(tmp_path / "in" / "lo.csv", index=False)
    return {"layout": {"seed": 1, "replicates": 4, "rows_reserved": ["B"], "plate_groups": groups},
            "inputs": {"design": tmp_path / "in" / "design.csv", "stock_high": tmp_path / "in" / "hi.csv",
                       "stock_low": tmp_path / "in" / "lo.csv"},
            "outputs": {"design_assigned": tmp_path / "out" / "a.csv", "plate_maps": tmp_path / "out" / "m.txt",
                        "plate_pattern": "out/plate{k}.csv"}, "_root": tmp_path}


def test_groups_get_their_own_consecutive_plates(tmp_path):
    prof = _profile(tmp_path, 69, 70, ["MPOB", "ART2"])
    assert bd.run_stage1(prof) == 0
    a = pd.read_csv(tmp_path / "out" / "a.csv")
    a["g"] = a["Condition_ID"].str.extract(r"^(MPOB|ART2)")[0]
    s = a.dropna(subset=["g"])
    plates = s.groupby("g")["Plate"].agg(["min", "max", "nunique"])
    assert plates.loc["MPOB"].tolist() == [1, 4, 4] and plates.loc["ART2"].tolist() == [5, 8, 4]
    assert (s.groupby("Plate")["g"].nunique() == 1).all()                   # never mixed on a plate
    assert (s.groupby("Condition_ID")["Plate"].nunique() == 1).all()        # replicates together
    ctrl = a[a["Condition_ID"].isin(["ctrl_media", "MP_succinate"])].groupby(["Condition_ID", "Plate"]).size()
    assert len(ctrl) == 16 and (ctrl == 4).all()                            # both controls ×4 on all 8 plates
    assert not a["Well"].str.startswith("B").any()


def test_profile_validates_plate_groups():
    base = {"project": {"id": "x", "description": "d"},
            "inputs": {"design": "a", "stock_high": "b", "stock_low": "c"},
            "outputs": {k: "x" for k in ("directory", "layout_directory", "design_assigned", "plate_pattern",
                                         "plate_maps", "worklist_pattern", "optimized_pattern", "manifest")},
            "params": {}, "limitations": [], "layout": {"replicates": 4, "seed": 1, "rows_reserved": ["B"]}}
    validate_raw({**base, "layout": {**base["layout"], "plate_groups": ["MPOB", "ART2"]}})
    for bad in ([], ["MPOB", "MPOB"], "MPOB", [1]):
        with pytest.raises(ProfileError):
            validate_raw({**base, "layout": {**base["layout"], "plate_groups": bad}})
    with pytest.raises(ProfileError):
        validate_raw({**base, "layout": {**base["layout"], "plate_groups": ["MPOB"], "n_plates": 3}})
