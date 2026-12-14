"""Stage 1 abort behaviour (FR-008, FR-009)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from build_design import validate_components_in_stock, validate_dilution_feasible
from profile import load_profile

ROOT = Path(__file__).resolve().parent.parent


def test_FR_008_missing_component_aborts(tmp_path: Path):
    profile = load_profile(ROOT / "profiles" / "media-opt.yaml", root=ROOT)
    stock_high = profile["inputs"]["stock_high"]
    stock_low = profile["inputs"]["stock_low"]
    with pytest.raises(ValueError, match="not in"):
        validate_components_in_stock(["not_a_real_component"], stock_high, stock_low)


def test_FR_009_infeasible_dilution_aborts():
    profile = load_profile(ROOT / "profiles" / "media-opt.yaml", root=ROOT)
    stock_high = profile["inputs"]["stock_high"]
    stock_low = profile["inputs"]["stock_low"]
    # sulfate high stock is 270 — target 9999 is impossible
    design = pd.DataFrame({"Condition_ID": ["x"], "sulfate": [9999.0]})
    with pytest.raises(ValueError, match="Impossible dilution"):
        validate_dilution_feasible(design, ["sulfate"], stock_high, stock_low)
