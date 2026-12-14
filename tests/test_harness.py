"""harness.py — verdicts, archive, orphans, flags, and an end-to-end run on the mini fixture."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import harness
from profile import load_profile

ROOT = Path(__file__).resolve().parent.parent


def res(sid, ok=True, gate=True):
    return {"id": sid, "ok": ok, "gate": gate}


NO_FLAGS = {"excluded_wells": 0, "sub_min_transfers": 0, "stock_switches": 0, "available": True}


def test_verdict_pass_with_flags_fail_matrix():
    ok = [res("design"), res("dispense")]
    assert harness.decide_verdict(ok, NO_FLAGS, ["design", "dispense"]) == harness.PASS
    flagged = {**NO_FLAGS, "excluded_wells": 2}
    assert harness.decide_verdict(ok, flagged, ["design", "dispense"]) == harness.PASS_WITH_FLAGS
    assert harness.decide_verdict(ok, {**NO_FLAGS, "sub_min_transfers": 1}, ["design"]) == harness.PASS_WITH_FLAGS
    assert harness.decide_verdict([res("design"), res("dispense", ok=False)], NO_FLAGS, ["design", "dispense"]) == harness.FAIL


def test_policy_violation_or_override_changes_verdict():
    ok = [res("dispense")]
    assert harness.decide_verdict(ok, NO_FLAGS, ["dispense"], violations=["control excluded"]) == harness.FAIL
    # a silent greedy→budget override can never be a clean PASS
    assert harness.decide_verdict(ok, NO_FLAGS, ["dispense"], override={"stock_selection": ["greedy", "budget"]}) == harness.PASS_WITH_FLAGS


def test_advisory_failure_does_not_fail_but_missing_gate_does():
    assert harness.decide_verdict([res("design"), res("volumes", ok=False, gate=False)], NO_FLAGS, ["design"]) == harness.PASS
    assert harness.decide_verdict([res("design")], NO_FLAGS, ["design", "dispense"]) == harness.FAIL   # stopped early


def test_exit_codes_distinguish_flags_from_failure():
    assert harness.EXIT == {"PASS": 0, "FAIL": 1, "PASS_WITH_FLAGS": 2}


def test_stage_ids_are_unique_and_ordered_sensibly():
    ids = harness.STAGE_IDS
    assert len(ids) == len(set(ids))
    assert ids.index("config") < ids.index("design") < ids.index("dispense") < ids.index("optimize") < ids.index("validate")


@pytest.fixture
def mini_paths(tmp_path):
    profile = load_profile(ROOT / "profiles" / "media-opt-mini.yaml", root=ROOT)
    p = harness.Paths(profile)
    p.out = tmp_path / "out"
    p.layout = tmp_path / "layout"
    p.archive, p.logs = p.out / "archive", p.out / "logs"
    p.flags, p.summary, p.history = p.out / "flags.csv", p.out / "run_summary.json", p.out / "run_history.jsonl"
    p.out.mkdir()
    p.layout.mkdir()
    return p


def test_collect_flags_counts_by_type(mini_paths):
    assert harness.collect_flags(mini_paths)["available"] is False
    pd.DataFrame({"plate": [1, 1, 2], "well": ["A1", "A2", "B3"],
                  "type": ["excluded_well", "sub_min_transfer", "sub_min_transfer"],
                  "component": ["", "zn", "cu"], "volume_uL": [None, 5, 6], "detail": ["", "", ""]}).to_csv(mini_paths.flags, index=False)
    f = harness.collect_flags(mini_paths)
    assert (f["excluded_wells"], f["sub_min_transfers"], f["stock_switches"]) == (1, 2, 0)


def test_archive_copies_outputs_and_layout_skips_identical_and_prunes(mini_paths, monkeypatch):
    assert harness.archive_outputs(mini_paths, "t") is None                 # nothing to archive yet
    wl = mini_paths.out / "transfer_instructions_plate1.csv"
    wl.write_text("x")
    (mini_paths.out / "run_manifest.json").write_text("{}")
    assigned = mini_paths.layout / "design_assigned.csv"
    assigned.write_text("Plate\n1\n")
    mini_paths.profile["outputs"] = {**mini_paths.profile["outputs"], "design_assigned": assigned,
                                     "plate_maps": mini_paths.layout / "plate_maps.txt"}
    (mini_paths.layout / "plate1.csv").write_text("layout")
    dest = harness.archive_outputs(mini_paths, "unit test")
    assert (dest / "transfer_instructions_plate1.csv").read_text() == "x"
    assert (dest / "layout" / "plate1.csv").read_text() == "layout"          # layout archived too
    assert "unit test" in (dest / "ARCHIVE_NOTE.txt").read_text()
    assert not (dest / "archive").exists()                                  # never nests archives
    assert harness.archive_outputs(mini_paths, "again") is None             # identical worklists: no new slot
    monkeypatch.setattr(harness, "KEEP_ARCHIVES", 3)
    for i in range(6):
        wl.write_text(f"v{i}")
        harness.archive_outputs(mini_paths, "many")
    assert len([d for d in mini_paths.archive.iterdir() if d.is_dir()]) == 3


def test_orphans_detects_plates_not_in_the_design(mini_paths, monkeypatch):
    assigned = mini_paths.layout / "design_assigned.csv"
    pd.DataFrame({"Plate": [1, 2]}).to_csv(assigned, index=False)
    mini_paths.profile["outputs"] = {**mini_paths.profile["outputs"], "design_assigned": assigned}
    for k in (1, 2, 3):
        (mini_paths.layout / f"plate{k}.csv").write_text("x")
    (mini_paths.out / "transfer_instructions_plate3.csv").write_text("x")
    (mini_paths.out / "transfer_instructions_plate3_optimized.xlsx").write_text("x")
    (mini_paths.out / "transfer_instructions_plate1.csv").write_text("x")
    names = sorted(p.name for p in harness.orphan_files(mini_paths))
    assert names == ["plate3.csv", "transfer_instructions_plate3.csv", "transfer_instructions_plate3_optimized.xlsx"]


def test_missing_profile_fails_cleanly(capsys):
    assert harness.main(["status", "--profile", str(ROOT / "profiles" / "nope.yaml")]) == 1
    assert "profile invalid" in capsys.readouterr().out


def test_e2e_mini_design_to_validate():
    """Real subprocess run of design → dispense → optimize → validate on the fixture profile."""
    rc = harness.main(["run", "--profile", str(ROOT / "profiles" / "media-opt-mini.yaml"),
                       "--from", "design", "--to", "validate"])
    assert rc in (0, 2)                                       # PASS or PASS_WITH_FLAGS, never FAIL
    out = ROOT / "tests/fixtures/mini/output"
    summary = json.loads((out / "run_summary.json").read_text())
    assert summary["partial_run"] is True and summary["ready_for_bench_review"] is False
    assert [s["id"] for s in summary["stages"]] == ["design", "dispense", "optimize", "validate"]
    assert all(s["ok"] for s in summary["stages"])
    assert (out / "flags.csv").exists()


def _write_layout(mini_paths, rows, flags_rows, design_rows):
    assigned = mini_paths.layout / "design_assigned.csv"
    pd.DataFrame(rows, columns=["Condition_ID", "Plate", "Well"]).to_csv(assigned, index=False)
    design = mini_paths.layout / "design.csv"
    pd.DataFrame(design_rows, columns=["Condition_ID", "is_control"]).to_csv(design, index=False)
    mini_paths.profile["outputs"] = {**mini_paths.profile["outputs"], "design_assigned": assigned}
    mini_paths.profile["inputs"] = {**mini_paths.profile["inputs"], "design": design}
    pd.DataFrame(flags_rows, columns=["plate", "well", "type", "component", "volume_uL", "detail"]).to_csv(mini_paths.flags, index=False)


def test_policy_violations_excluded_control_and_fraction(mini_paths):
    rows = [(f"C{i}", 1, f"A{i}") for i in range(1, 9)] + [("ctrl", 1, "H1")]
    design = [(f"C{i}", False) for i in range(1, 9)] + [("ctrl", True)]
    _write_layout(mini_paths, rows, [(1, "H1", "excluded_well", "", None, "too big")], design)
    v = harness.policy_violations(mini_paths, {"max_excluded_fraction": 0.5, "fail_if_control_excluded": True})
    assert any("control" in x for x in v)
    _write_layout(mini_paths, rows, [(1, "A1", "excluded_well", "", None, "x"), (1, "A2", "excluded_well", "", None, "x")], design)
    assert harness.policy_violations(mini_paths, {"max_excluded_fraction": 0.5, "fail_if_control_excluded": True}) == []
    v = harness.policy_violations(mini_paths, {"max_excluded_fraction": 0.1, "fail_if_control_excluded": True})
    assert any("exceeds" in x for x in v)


def test_status_reports_stale_inputs_as_failure(mini_paths, monkeypatch, capsys):
    out = mini_paths.out
    summary = {"run_id": "x", "verdict": "PASS", "partial_run": False, "stages": [], "flags": {},
               "inputs": {"input/design.csv": "deadbeef"}, "ready_for_bench_review": True, "blocking_open_questions": []}
    mini_paths.summary.write_text(json.dumps(summary))
    monkeypatch.setattr(harness, "load_paths", lambda arg: (mini_paths, Path("p.yaml")))
    monkeypatch.setattr(harness, "fingerprints", lambda paths: {"input/design.csv": "changed"})
    assert harness.cmd_status(type("A", (), {"profile": None})()) == harness.EXIT[harness.FAIL]   # stale ≠ PASS
    assert "STALE" in capsys.readouterr().out
