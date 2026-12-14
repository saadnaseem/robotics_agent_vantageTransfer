"""validate_config.py — experiment.yaml must agree with the runtime profile and the CSVs."""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

import validate_config as vc

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "profiles" / "media-opt.yaml"


def test_repo_experiment_yaml_is_consistent_with_the_profile():
    rep = vc.run_checks(PROFILE)
    assert rep["ok"], rep["errors"]
    assert rep["generated_at"]
    # blocking questions are surfaced, not hidden
    assert rep["ready_for_bench"] == (not rep["blocking_open_questions"])


def _mutated_yaml(tmp_path, mutate):
    cfg = yaml.safe_load((ROOT / "experiment.yaml").read_text())
    mutate(cfg)
    p = tmp_path / "experiment.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def test_limit_drift_is_an_error(tmp_path):
    p = _mutated_yaml(tmp_path, lambda c: c["limits"].__setitem__("well_volume_uL", 999))
    rep = vc.run_checks(PROFILE, yaml_path=p)
    assert not rep["ok"] and any("well_volume" in e for e in rep["errors"])


def test_component_range_drift_is_an_error(tmp_path):
    p = _mutated_yaml(tmp_path, lambda c: c["components"][0].__setitem__("max", 12345))
    rep = vc.run_checks(PROFILE, yaml_path=p)
    first = yaml.safe_load((ROOT / "experiment.yaml").read_text())["components"][0]["name"]
    assert not rep["ok"] and any(first in e for e in rep["errors"])


def test_stage_list_drift_is_an_error(tmp_path):
    p = _mutated_yaml(tmp_path, lambda c: c["pipeline"]["stages"].pop())
    assert not vc.run_checks(PROFILE, yaml_path=p)["ok"]


def test_blocking_open_question_marks_not_ready(tmp_path):
    def add(c):
        c["open_questions"].append({"id": "OQ-X", "blocks_run": True, "question": "?", "blocks": "run", "owner": "user"})
    rep = vc.run_checks(PROFILE, yaml_path=_mutated_yaml(tmp_path, add))
    assert rep["ok"] and not rep["ready_for_bench"] and "OQ-X" in rep["blocking_open_questions"]


def test_missing_yaml_is_reported_not_raised(tmp_path):
    rep = vc.run_checks(PROFILE, yaml_path=tmp_path / "missing.yaml")
    assert not rep["ok"] and any("cannot read" in e for e in rep["errors"])


def test_bad_profile_is_reported_not_raised(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("project: {id: x}\n")
    rep = vc.run_checks(bad)
    assert not rep["ok"] and any("profile invalid" in e for e in rep["errors"])
