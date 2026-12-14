"""harness.py adopt-stocks — all-or-nothing, validated, rolled back on failure (review M1/M3)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

import harness
from profile import load_profile

ROOT = Path(__file__).resolve().parent.parent
STOCK = "Well,Component,Concentration\nA1,sulfate,540\nA2,mgso4,4.12\n"
LOW = "Well,Component,Concentration\nC1,sulfate,9.5\nC2,mgso4,0.39\n"
YAML = ("components:\n  - {name: sulfate,  min: 0.1, max: 60, stock_high: 270, stock_low: 9.5, units: mM}\n"
        "  - {name: mgso4, min: 0.004, max: 0.5, stock_high: 3.3, stock_low: 0.39}\n")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    prof = load_profile(ROOT / "profiles" / "media-opt-mini.yaml", root=ROOT)
    inp = tmp_path / "input"
    inp.mkdir()
    (inp / "stock_high_S1.csv").write_text("Well,Component,Concentration\nA1,sulfate,270\nA2,mgso4,3.3\n")
    (inp / "stock_low_S1.csv").write_text(LOW)
    prof["inputs"] = {**prof["inputs"], "stock_high": inp / "stock_high_S1.csv", "stock_low": inp / "stock_low_S1.csv"}
    paths = harness.Paths(prof)
    paths.out, paths.root, paths.yaml = tmp_path / "output", tmp_path, tmp_path / "experiment.yaml"
    paths.archive = paths.out / "archive"
    paths.yaml.write_text(YAML)
    monkeypatch.setattr(harness, "load_paths", lambda arg: (paths, Path("p.yaml")))
    return tmp_path, paths


def args(src, yes):
    return type("A", (), {"profile": None, "from_dir": src, "yes": yes})()


def make_proposal(tmp, high=STOCK, low=LOW):
    d = tmp / "proposal"
    d.mkdir(exist_ok=True)
    if high is not None:
        (d / "stock_high_S1.csv").write_text(high)
    if low is not None:
        (d / "stock_low_S1.csv").write_text(low)
    return d


def fake_check(rc):
    real = subprocess.run
    def run(cmd, *a, **k):
        if "validate_config.py" in cmd:
            return subprocess.CompletedProcess(cmd, rc, stdout="  FAIL  something drifted\n" if rc else "CONFIG OK", stderr="")
        return real(cmd, *a, **k)
    return run


def test_partial_proposal_is_refused_and_nothing_changes(proj):
    tmp, paths = proj
    before = (tmp / "input" / "stock_high_S1.csv").read_text()
    assert harness.cmd_adopt_stocks(args(make_proposal(tmp, low=None), True)) == 1
    assert (tmp / "input" / "stock_high_S1.csv").read_text() == before


def test_duplicate_wells_are_refused(proj):
    tmp, _ = proj
    dup = "Well,Component,Concentration\nA1,sulfate,540\nA1,mgso4,4.12\n"
    assert harness.cmd_adopt_stocks(args(make_proposal(tmp, high=dup), True)) == 1


def test_dry_run_changes_nothing(proj, monkeypatch):
    tmp, _ = proj
    before = (tmp / "input" / "stock_high_S1.csv").read_text()
    assert harness.cmd_adopt_stocks(args(make_proposal(tmp), False)) == 0
    assert (tmp / "input" / "stock_high_S1.csv").read_text() == before


def test_adopt_syncs_yaml_keeps_other_keys_and_archives(proj, monkeypatch):
    tmp, paths = proj
    monkeypatch.setattr(harness.subprocess, "run", fake_check(0))
    assert harness.cmd_adopt_stocks(args(make_proposal(tmp), True)) == 0
    assert (tmp / "input" / "stock_high_S1.csv").read_text() == STOCK
    y = paths.yaml.read_text()
    assert "stock_high: 540, stock_low: 9.5, units: mM}" in y and "stock_high: 4.12" in y   # trailing keys survive
    arch = list((tmp / "output" / "archive_inputs").iterdir())
    assert arch and (arch[0] / "experiment.yaml").exists() and (arch[0] / "stock_high_S1.csv").exists()


def test_failed_config_check_rolls_everything_back(proj, monkeypatch):
    tmp, paths = proj
    before = {f: f.read_text() for f in (tmp / "input" / "stock_high_S1.csv", paths.yaml)}
    monkeypatch.setattr(harness.subprocess, "run", fake_check(1))
    assert harness.cmd_adopt_stocks(args(make_proposal(tmp), True)) == 1
    assert all(f.read_text() == txt for f, txt in before.items())


def test_yaml_numbers_are_plain_decimals():
    assert harness._fmt_conc(0.00001) == "0.00001" and harness._fmt_conc(540) == "540"
