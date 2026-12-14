"""End-to-end harness on the mini fixture (FR-004…007, FR-010, FR-014)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

from run_harness import main as harness_main  # noqa: E402


def test_FR_e2e_mini_fixture_all_stages():
    profile = ROOT / "profiles" / "media-opt-mini.yaml"
    rc = harness_main(["--profile", str(profile), "--root", str(ROOT), "--stage", "all"])
    assert rc == 0

    manifest = ROOT / "tests/fixtures/mini/output/run_manifest.json"
    data = json.loads(manifest.read_text())
    assert data["profile"]["id"] == "media-opt-mini-fixture"
    assert all("sha256" in i for i in data["inputs"])

    opt = list((ROOT / "tests/fixtures/mini/output").glob("*_optimized.xlsx"))
    assert len(opt) >= 1
