"""dashboard.py — status derivation must never show green for work that has not been done."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

import dashboard as db

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    out, inp = tmp_path / "output", tmp_path / "input"
    out.mkdir()
    inp.mkdir()
    for name, val in {"INPUT": inp, "OUTPUT": out, "MANIFEST": out / "run_manifest.json",
                      "CONFIG_CHECK": out / "config_check.json", "TEST_REPORT": out / "test_report.json",
                      "SUMMARY": out / "run_summary.json", "FLAGS": out / "flags.csv",
                      "REPAIR": out / "design_repair_report.json", "DASHBOARD": out / "dashboard.html",
                      "YAML_PATH": ROOT / "experiment.yaml", "ROOT": tmp_path}.items():
        monkeypatch.setattr(db, name, val)
    return tmp_path


def cfg():
    return yaml.safe_load((ROOT / "experiment.yaml").read_text())


def status(rows):
    return {r["id"]: r["status"] for r in rows}


def test_empty_project_is_all_pending_never_green(sandbox):
    rows = db.stage_statuses(cfg(), None, None, None)
    st = status(rows)
    assert all(st[s] == db.PENDING for s in ("config", "feasibility", "design", "dispense", "optimize", "validate"))


def test_failed_config_blocks_everything_downstream(sandbox):
    (sandbox / "output" / "config_check.json").write_text(json.dumps({"ok": False, "errors": ["boom"], "warnings": [], "todos": []}))
    # a leftover optimized file must not look green when config failed
    (sandbox / "output" / "transfer_instructions_plate1_optimized.xlsx").write_text("x")
    st = status(db.stage_statuses(cfg(), None, json.loads((sandbox / "output" / "config_check.json").read_text()), None))
    assert st["config"] == db.FAIL
    assert st["optimize"] != db.DONE


def test_badge_and_escape_helpers():
    assert db.esc("<b>&") == "&lt;b&gt;&amp;"
    assert 'class="b fail"' in db.badge(db.FAIL)


def test_html_builds_with_flags_and_no_manifest(sandbox):
    flags = pd.DataFrame({"plate": [1, 2], "well": ["A1", "B2"], "type": ["excluded_well", "sub_min_transfer"],
                          "component": ["", "zn"], "volume_uL": [None, 5.0], "detail": ["too big <x>", ""]})
    stages = db.stage_statuses(cfg(), None, None, None, None, flags)
    html = db.build_html(cfg(), stages, None, None, None, None, flags)
    assert "EXCLUDED well" in html and "too big &lt;x&gt;" in html       # reasons are escaped
    assert "NOT READY" in html
