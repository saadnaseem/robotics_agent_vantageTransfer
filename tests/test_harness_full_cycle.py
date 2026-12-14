"""Full gated cycle on a throw-away COPY of the real project (never touches the real output/)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    dst = tmp_path_factory.mktemp("proj")
    for name in ("pipeline", "profiles"):
        shutil.copytree(ROOT / name, dst / name, ignore=shutil.ignore_patterns("__pycache__"))
    (dst / "input").mkdir()
    for f in ("design.csv", "stock_high_S1.csv", "stock_low_S1.csv"):
        shutil.copy2(ROOT / "input" / f, dst / "input" / f)
    shutil.copy2(ROOT / "experiment.yaml", dst / "experiment.yaml")
    return dst


def harness(project, *args):
    return subprocess.run([sys.executable, "harness.py", *args], cwd=project / "pipeline",
                          capture_output=True, text=True)


def test_full_cycle_verdict_dashboard_and_status(project):
    r = harness(project, "run")
    assert r.returncode in (0, 2), r.stdout + r.stderr
    summary = json.loads((project / "output" / "run_summary.json").read_text())
    assert summary["verdict"] in ("PASS", "PASS_WITH_FLAGS") and not summary["partial_run"]
    html = (project / "output" / "dashboard.html").read_text()
    assert f"Last harness verdict: <b>{summary['verdict']}</b>" in html          # dashboard shows THIS run
    assert (project / "output" / "flags.csv").exists() and (project / "output" / "run_history.jsonl").exists()
    st = harness(project, "status")
    assert st.returncode == r.returncode and "STALE" not in st.stdout             # fresh run is not stale


def test_stale_generated_files_from_an_older_design_are_removed_and_status_goes_stale(project):
    out, inp = project / "output", project / "input"
    (inp / "plate9.csv").write_text("old")
    (out / "transfer_instructions_plate9.csv").write_text("old")
    (out / "transfer_instructions_plate9_optimized.xlsx").write_text("old")
    r = harness(project, "run")
    assert r.returncode in (0, 2), r.stdout + r.stderr
    assert not (inp / "plate9.csv").exists()
    assert not list(out.glob("transfer_instructions_plate9*"))
    assert "removed stale generated file" in r.stdout
    (project / "input" / "design.csv").write_text((project / "input" / "design.csv").read_text() + "\n")
    st = harness(project, "status")
    assert st.returncode == 1 and "STALE" in st.stdout                           # edited input ⇒ never reads as good
