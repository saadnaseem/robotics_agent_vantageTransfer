"""002 — feasibility analyze_profile + triage wiring."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_FR_002_analyze_profile_writes_report():
    import sys

    sys.path.insert(0, str(ROOT / "pipeline"))
    from feasibility import analyze_profile
    from profile import load_profile

    profile = load_profile(ROOT / "profiles" / "media-opt-mini.yaml", root=ROOT)
    rep = analyze_profile(profile)
    assert "status" in rep
    report = profile["outputs"]["directory"] / "design_repair_report.md"
    assert report.exists()
    assert "Design feasibility report" in report.read_text()
