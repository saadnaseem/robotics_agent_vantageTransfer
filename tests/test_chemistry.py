"""Chemistry validation — prefers mini fixture outputs (FR-010, NFR-003)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MINI_OPT = ROOT / "tests/fixtures/mini/output/transfer_instructions_plate1_optimized.xlsx"
MAIN_OPT = ROOT / "output/transfer_instructions_plate1_optimized.xlsx"


def test_FR_010_chemistry_all_checks_passed():
    sys.path.insert(0, str(ROOT / "pipeline"))
    import test_worklist

    if MINI_OPT.exists():                # validate the mini fixture with ITS OWN profile params
        from run_harness import main as harness_main
        assert harness_main(["--profile", str(ROOT / "profiles" / "media-opt-mini.yaml"),
                             "--root", str(ROOT), "--stage", "validate"]) == 0
        return
    elif MAIN_OPT.exists():
        test_worklist.INPUT = ROOT / "input"
        test_worklist.OUTPUT = ROOT / "output"
    else:
        import pytest
        pytest.skip("No optimized worklists — run e2e mini or full harness first")

    rc = test_worklist.main()
    assert rc == 0
