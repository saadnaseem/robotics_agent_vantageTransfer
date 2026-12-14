"""Manifest profile id + fingerprints (FR-014)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "output" / "run_manifest.json"


@pytest.mark.skipif(not MANIFEST.exists(), reason="Run Stage 2 first")
def test_FR_014_manifest_has_profile_and_fingerprints():
    data = json.loads(MANIFEST.read_text())
    assert "profile" in data
    assert data["profile"]["id"] == __import__("yaml").safe_load(open(ROOT / "profiles" / "media-opt.yaml"))["project"]["id"]
    assert data["inputs"]
    assert all("sha256" in i for i in data["inputs"])
    assert "params" in data
