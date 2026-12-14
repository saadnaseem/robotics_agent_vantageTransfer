"""FR-001 / FR-002 / FR-003 — profile schema load and reject."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from profile import ProfileError, load_profile, validate_raw

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "profiles" / "media-opt.yaml"


def test_FR_001_loads_default_profile():
    p = load_profile(PROFILE, root=ROOT)
    assert p["project"]["id"] == __import__("yaml").safe_load(open(ROOT / "profiles" / "media-opt.yaml"))["project"]["id"]
    assert p["inputs"]["design"].name == "design.csv"
    assert p["inputs"]["design"].exists()
    assert isinstance(p["limitations"], list) and len(p["limitations"]) >= 1
    assert p["params"]["well_volume"] == yaml.safe_load(PROFILE.read_text())["params"]["well_volume"]


def test_FR_002_declares_required_sections():
    raw = yaml.safe_load(PROFILE.read_text())
    for key in ("project", "inputs", "outputs", "params", "layout", "limitations"):
        assert key in raw


def test_FR_003_reject_missing_field():
    raw = yaml.safe_load(PROFILE.read_text())
    del raw["project"]["id"]
    with pytest.raises(ProfileError) as ei:
        validate_raw(raw)
    assert ei.value.field == "project.id"
    assert "project.id" in str(ei.value)


def test_FR_003_reject_unknown_field():
    raw = yaml.safe_load(PROFILE.read_text())
    raw["unexpected_top"] = True
    with pytest.raises(ProfileError) as ei:
        validate_raw(raw)
    assert ei.value.field == "unexpected_top"


def test_FR_003_reject_unknown_param():
    raw = yaml.safe_load(PROFILE.read_text())
    raw["params"]["not_a_real_param"] = 1
    with pytest.raises(ProfileError) as ei:
        validate_raw(raw)
    assert ei.value.field == "params.not_a_real_param"
