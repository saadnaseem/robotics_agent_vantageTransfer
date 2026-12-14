"""
validate_config.py — check experiment.yaml (facts for agents/humans) against the runtime profile
(profiles/*.yaml) and the real input files.

    experiment.yaml  = what we know about the experiment, limits, file contracts, open questions
    profile (YAML)   = what the pipeline actually runs with (paths, params, layout)

They overlap on purpose (one is for reading, one for running); this script fails on any drift so
they cannot diverge silently. Errors exit 1. Warnings (feasibility flags, TODOs, open questions)
do not — a design that needs excluded wells or sub-minimum transfers is an expected PASS_WITH_FLAGS.

Checks
  1. experiment.yaml parses, has the required sections; the profile loads
  2. `limits` == profile params (incl. selection policy), `design_rules` == profile layout
  3. `components` == design.csv columns, observed min/max, and stock CSV concentrations
  4. `current_design` snapshot == design.csv / design_assigned.csv; no orphan plate*.csv
  5. declared input files exist; fixed_base == sum of fixed_additions flagged as counted
  6. `pipeline.stages` == harness.STAGES; tolerances/labware names == test_worklist / params
  7. feasibility preview (same logic as the engine): excluded wells / sub-minimum transfers → warnings
  8. TODO / open-question inventory; open questions with blocks_run=true ⇒ NOT READY FOR BENCH

Writes output/config_check.json (read by dashboard.py).

Run:  cd pipeline && python validate_config.py [--profile ../profiles/media-opt.yaml]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

import build_design
import feasibility
import media_transfer
import test_worklist
from harness import STAGE_IDS
from profile import ProfileError, default_profile_path, load_profile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
YAML_PATH = ROOT / "experiment.yaml"

REQUIRED_SECTIONS = [
    "schema_version", "experiment", "components", "design_rules", "instrument", "limits",
    "labware", "files", "pipeline", "validation", "failure_triage", "autonomy",
    "provenance", "bench_checklist", "dashboard", "open_questions",
]

# experiment.yaml `limits` key -> profile params key
LIMIT_MAP = {
    "well_volume_uL": "well_volume",
    "fixed_base_volume_uL": "fixed_base_volume",
    "culture_factor": "culture_factor",
    "min_transfer_volume_uL": "min_transfer_volume",
    "hard_min_transfer_volume_uL": "hard_min_transfer_volume",
    "allow_sub_min_transfers": "allow_sub_min_transfers",
    "stock_selection": "stock_selection",
    "max_tip_volume_uL": "max_tip_volume",
    "source_well_volume_uL": "source_well_volume",
    "dead_volume_uL": "dead_volume",
    "epsilon": "epsilon",
    "wells_per_plate": "wells_per_plate",
    "source_columns": "source_columns",
    "add_culture_to_all_wells": "add_culture_to_all_wells",
}


class Checker:
    """Collects results; one instance per run (keeps the module free of globals)."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.passes: list[str] = []

    def err(self, msg: str) -> None:
        self.errors.append(msg)
        print(f"  FAIL  {msg}")

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        print(f"  WARN  {msg}")

    def ok(self, msg: str) -> None:
        self.passes.append(msg)
        print(f"  ok    {msg}")


def close(a, b, rel=1e-6) -> bool:
    try:
        return abs(float(a) - float(b)) <= rel * max(1.0, abs(float(a)), abs(float(b)))
    except (TypeError, ValueError):
        return a == b


def find_todos(node, path="") -> list[str]:
    found = []
    if isinstance(node, dict):
        for k, v in node.items():
            found += find_todos(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found += find_todos(v, f"{path}[{i}]")
    elif isinstance(node, str) and "TODO" in node:
        found.append(path)
    return found


def read_stock(c: Checker, path: Path) -> dict[str, float]:
    df = pd.read_csv(path)
    df["Component"] = df["Component"].astype(str).str.strip()
    nun = df.groupby("Component")["Concentration"].nunique()
    if (nun > 1).any():
        c.err(f"{path.name}: component(s) with conflicting concentrations: {sorted(nun[nun > 1].index)}")
    return dict(zip(df["Component"], df["Concentration"].astype(float)))


# --------------------------------------------------------------------------- #
def check_sections(c: Checker, cfg: dict) -> None:
    missing = [s for s in REQUIRED_SECTIONS if s not in cfg]
    if missing:
        c.err(f"experiment.yaml missing sections: {missing}")
    else:
        c.ok(f"all {len(REQUIRED_SECTIONS)} required sections present")


def check_limits(c: Checker, cfg: dict, profile: dict) -> None:
    params, limits, bad = profile["params"], cfg.get("limits", {}), False
    for ykey, pkey in LIMIT_MAP.items():
        if ykey not in limits:
            c.err(f"limits.{ykey} missing from experiment.yaml")
            bad = True
        elif not close(limits[ykey], params.get(pkey)):
            c.err(f"limits.{ykey}={limits[ykey]!r} but profile params.{pkey}={params.get(pkey)!r}")
            bad = True
    usable = params["source_well_volume"] - params["dead_volume"]
    if "usable_per_source_column_uL" in limits and not close(limits["usable_per_source_column_uL"], usable):
        c.err(f"limits.usable_per_source_column_uL={limits['usable_per_source_column_uL']} != {usable}")
        bad = True
    if params["stock_selection"] not in ("budget", "greedy"):
        c.err(f"params.stock_selection must be 'budget' or 'greedy', got {params['stock_selection']!r}")
        bad = True
    if params["hard_min_transfer_volume"] > params["min_transfer_volume"]:
        c.err("hard_min_transfer_volume must be <= min_transfer_volume")
        bad = True
    if not bad:
        c.ok("experiment.yaml › limits == profile params")


def check_design_rules(c: Checker, cfg: dict, profile: dict) -> None:
    dr, lay, bad = cfg.get("design_rules", {}), profile["layout"], False
    pairs = [
        ("design_rules.replicates", dr.get("replicates"), lay["replicates"]),
        ("design_rules.randomization.seed", dr.get("randomization", {}).get("seed"), lay["seed"]),
        ("design_rules.reserved_rows", dr.get("reserved_rows"), lay["rows_reserved"]),
        ("provenance.seed", cfg.get("provenance", {}).get("seed"), lay["seed"]),
        ("design_rules.rows", dr.get("rows"), build_design.ROWS_ALL),
        ("design_rules.plate_groups", dr.get("plate_groups"), lay.get("plate_groups")),
    ]
    tol = cfg.get("validation", {}).get("tolerances", {})
    pairs += [("validation.tolerances.volume_uL", tol.get("volume_uL"), test_worklist.VOL_TOL),
              ("validation.tolerances.concentration_relative", tol.get("concentration_relative"), test_worklist.RTOL),
              ("validation.tolerances.absolute", tol.get("absolute"), test_worklist.ATOL)]
    for name, y, code in pairs:
        if y is None and code is None:
            continue
        same = list(y) == list(code) if isinstance(code, list) and y is not None else close(y, code)
        if not same:
            c.err(f"{name}={y!r} but profile/code has {code!r}")
            bad = True
    n_reserved = len(dr.get("reserved_rows", []))
    expected = (len(dr.get("rows", [])) - n_reserved) * dr.get("columns", 0)
    if dr.get("usable_wells_per_plate") != expected:
        c.err(f"design_rules.usable_wells_per_plate={dr.get('usable_wells_per_plate')} != {expected}")
        bad = True
    names = {sp["name"]: sp for sp in cfg.get("labware", {}).get("source_plates", [])}
    for key, pkey in (("high", "high_plate_name"), ("low", "low_plate_name")):
        if profile["params"][pkey] not in names:
            c.err(f"labware source plate '{profile['params'][pkey]}' (params.{pkey}) missing from experiment.yaml")
            bad = True
    water = profile["params"]["water_source"]["plate"]
    if water not in names:
        c.err(f"labware missing water source '{water}'")
        bad = True
    if not bad:
        c.ok("design rules, tolerances and labware names match the profile / code")


def check_components(c: Checker, cfg: dict, design: pd.DataFrame, high: dict, low: dict) -> None:
    comps = {x["name"]: x for x in cfg.get("components", [])}
    cols = [k for k in design.columns if k not in ("Condition_ID", "is_control")]
    if set(comps) != set(cols):
        c.err(f"components differ from design.csv columns: yaml-only={sorted(set(comps) - set(cols))}, "
              f"design-only={sorted(set(cols) - set(comps))}")
        return
    bad = False
    for name, comp in comps.items():
        lo, hi = float(design[name].min()), float(design[name].max())
        if not close(comp["min"], lo) or not close(comp["max"], hi):
            c.err(f"{name}: yaml range [{comp['min']}, {comp['max']}] != design.csv observed [{lo}, {hi}]")
            bad = True
        for tier, stock in (("stock_high", high), ("stock_low", low)):
            if name not in stock:
                c.err(f"{name}: not present in {tier} CSV")
                bad = True
            elif not close(comp[tier], stock[name]):
                c.err(f"{name}: yaml {tier}={comp[tier]} but CSV has {stock[name]}")
                bad = True
    if not bad:
        c.ok(f"{len(comps)} components: names, ranges and stock concentrations match the CSVs")


def check_design(c: Checker, cfg: dict, design: pd.DataFrame, profile: dict) -> None:
    cur = cfg.get("design_rules", {}).get("current_design", {})
    warned = False
    is_ctrl = design["is_control"].map(build_design.is_control_value)
    n_ctrl, n_samp = int(is_ctrl.sum()), int((~is_ctrl).sum())
    ctrl_ids = sorted(design.loc[is_ctrl, "Condition_ID"].astype(str))
    bad = False
    for key, got in (("samples", n_samp), ("controls", n_ctrl)):
        if cur.get(key) != got:
            c.err(f"current_design.{key}={cur.get(key)} but design.csv has {got}")
            bad = True
    if sorted(cur.get("control_ids", [])) != ctrl_ids:
        c.err(f"current_design.control_ids={cur.get('control_ids')} but design.csv has {ctrl_ids}")
        bad = True

    assigned = profile["outputs"]["design_assigned"]
    if not assigned.exists():
        c.warn("design_assigned.csv not found — run the design stage (plate/well counts unchecked)")
    else:
        a = pd.read_csv(assigned)
        plates = set(a["Plate"].astype(int))
        for key, got in (("plates", len(plates)), ("assigned_wells", len(a))):
            if cur.get(key) != got:
                # The config gate runs BEFORE the design stage regenerates the layout, so a snapshot that
                # disagrees with the old layout is only a warning; test_worklist checks the final layout.
                c.warn(f"current_design.{key}={cur.get(key)} but the existing design_assigned.csv has {got} "
                       f"(stale layout is regenerated by the design stage; update the snapshot if the design changed)")
                warned = True
        layout_dir = profile["outputs"]["layout_directory"]
        files = {int(p.stem[5:]) for p in layout_dir.glob("plate*.csv") if p.stem[5:].isdigit()}
        if files - plates:
            c.warn(f"plate*.csv not in design_assigned.csv: {sorted(files - plates)} — the design stage removes them; "
                   f"until then do not run later stages")
            warned = True
        if plates - files:
            c.warn(f"design_assigned.csv plates without plate{{k}}.csv: {sorted(plates - files)} — rerun the design stage")
            warned = True
    if not bad and not warned:
        c.ok("current_design snapshot matches design.csv / design_assigned.csv; no orphan plate files")


def check_inputs_and_fixed_base(c: Checker, cfg: dict, profile: dict) -> None:
    missing = [k for k, p in profile["inputs"].items() if not Path(p).exists()]
    for k in missing:
        c.err(f"profile input '{k}' missing: {profile['inputs'][k]}")
    if not missing:
        c.ok("all profile input files exist")
    fb = float(profile["params"]["fixed_base_volume"])
    declared = cfg.get("fixed_base", {}).get("volume_uL")
    counted = sum(float(a["volume_uL"]) for a in cfg.get("fixed_additions", []) if a.get("counted_in_fixed_base"))
    if declared is None or not close(declared, fb) or not close(counted, fb):
        c.err(f"fixed_base: yaml={declared}, counted fixed_additions={counted:g}, profile={fb:g} must all agree")
    else:
        c.ok(f"fixed_base_volume = {fb:g} µL consistent")


def check_stage_ids(c: Checker, cfg: dict) -> None:
    ids = [s["id"] for s in cfg.get("pipeline", {}).get("stages", [])]
    if ids != STAGE_IDS:
        c.err(f"experiment.yaml pipeline stages {ids} != harness.py STAGES {STAGE_IDS}")
    else:
        c.ok("pipeline stages match harness.py")


def feasibility_preview(c: Checker, profile: dict, design: pd.DataFrame) -> dict:
    p = profile["params"]
    high = media_transfer.load_seed_plate(profile["inputs"]["stock_high"], p["high_plate_name"], p, "high")
    low = media_transfer.load_seed_plate(profile["inputs"]["stock_low"], p["low_plate_name"], p, "low")
    tiers = feasibility.tiers_from_lookup(media_transfer.build_stock_lookup(
        high, low, p["high_plate_name"], p["low_plate_name"]))
    rep = feasibility.run_iterations(design, tiers, p["well_volume"], p["fixed_base_volume"],
                                     p["min_transfer_volume"], p.get("hard_min_transfer_volume", 1.0))
    sub = rep["iterations"][2]["sub_min_transfers"] if len(rep["iterations"]) > 2 else 0
    if rep["remaining_infeasible"]:
        c.warn(f"feasibility: {rep['remaining_infeasible']}/{rep['conditions']} condition(s) cannot be dispensed even "
               f"after repair iterations → wells EXCLUDED and FLAGGED {rep['remaining_infeasible_ids']}")
    if sub:
        c.warn(f"feasibility: {sub} sub-minimum transfer(s) will be used and FLAGGED")
    if not rep["remaining_infeasible"] and not sub:
        c.ok("feasibility: every condition fits with no sub-minimum transfers")
    return {k: rep[k] for k in ("status", "conditions", "remaining_infeasible", "remaining_infeasible_ids")}


def check_stock_planner(c: Checker, cfg: dict, design_cols: list[str] | None, root: Path) -> None:
    """stock_planner settings are sane; components.csv (if present) parses and names the design's components."""
    sp_cfg = cfg.get("stock_planner")
    if sp_cfg is None:
        c.warn("experiment.yaml has no stock_planner block (plan-stocks / suggest-stocks use defaults)")
        return
    bad = False
    if not float(sp_cfg.get("overlap", 1.2)) >= 1:
        c.err("stock_planner.overlap must be >= 1")
        bad = True
    if not 0 < float(sp_cfg.get("headroom", 0.9)) <= 1:
        c.err("stock_planner.headroom must be in (0, 1]")
        bad = True
    if int(sp_cfg.get("max_rounds", 5)) < 1 or int(sp_cfg.get("sig_figs", 3)) < 1:
        c.err("stock_planner.max_rounds and sig_figs must be >= 1")
        bad = True
    path = root / sp_cfg.get("components_file", "input/components.csv")
    if path.exists():
        import stock_planner
        try:
            parsed = stock_planner.parse_components_csv(path.read_text())
        except ValueError as e:
            c.err(f"{path.name}: {e}")
            return
        for e in parsed["errors"]:
            c.err(f"{path.name} line {e['line']} ({e['name'] or '?'}): {'; '.join(e['errors'])}")
            bad = True
        names = {r["name"] for r in parsed["rows"]}
        if design_cols is not None and names != set(design_cols):
            c.warn(f"{path.name} components differ from design.csv: only-in-file={sorted(names - set(design_cols))}, "
                   f"missing={sorted(set(design_cols) - names)}")
        uncapped = sorted(r["name"] for r in parsed["rows"] if r["CsMax"] is None)
        if uncapped:
            c.warn(f"{len(uncapped)} component(s) without a solubility cap (placeholder) in {path.name}: stock proposals are unconstrained")
    if not bad:
        c.ok("stock_planner settings valid" + (f"; {path.name} parses" if path.exists() else ""))


# --------------------------------------------------------------------------- #
def run_checks(profile_path: Path, yaml_path: Path = YAML_PATH, root: Path = ROOT) -> dict:
    c = Checker()
    print("Validating experiment.yaml against the profile …")
    cfg, profile, screen = None, None, None
    try:
        cfg = yaml.safe_load(yaml_path.read_text())
        if not isinstance(cfg, dict):
            raise yaml.YAMLError("root is not a mapping")
    except (OSError, yaml.YAMLError) as e:
        c.err(f"cannot read {yaml_path.name}: {e}")
    try:
        profile = load_profile(profile_path, root=root)
    except ProfileError as e:
        c.err(f"profile invalid [{e.code}]: {e}")

    todos, oqs = [], []
    if cfg and profile:
        check_sections(c, cfg)
        check_limits(c, cfg, profile)
        check_design_rules(c, cfg, profile)
        check_inputs_and_fixed_base(c, cfg, profile)
        check_stage_ids(c, cfg)
        inp = profile["inputs"]
        if all(Path(inp[k]).exists() for k in ("design", "stock_high", "stock_low")):
            design = pd.read_csv(inp["design"])
            design.columns = [x.strip() for x in design.columns]
            high, low = read_stock(c, inp["stock_high"]), read_stock(c, inp["stock_low"])
            check_components(c, cfg, design, high, low)
            check_stock_planner(c, cfg, [x for x in design.columns if x not in ("Condition_ID", "is_control")], root)
            check_design(c, cfg, design, profile)
            screen = feasibility_preview(c, profile, design)
        todos = find_todos({k: v for k, v in cfg.items() if k != "dashboard"})
        oqs = cfg.get("open_questions", [])
    blocking = [q["id"] for q in oqs if q.get("blocks_run")]
    infos = [f"{len(todos)} TODO placeholder(s) in experiment.yaml",
             f"{len(oqs)} open question(s): " + ", ".join(q["id"] for q in oqs)]
    for i in infos:
        print(f"  info  {i}")
    if blocking:
        print(f"  NOT READY FOR BENCH — open questions that block the run: {', '.join(blocking)}")

    report = {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "ok": not c.errors, "ready_for_bench": not c.errors and not blocking,
        "blocking_open_questions": blocking, "errors": c.errors, "warnings": c.warnings,
        "info": infos, "passes": c.passes, "todos": todos, "open_questions": oqs, "feasibility": screen,
    }
    print(f"\n{len(c.passes)} ok, {len(c.warnings)} warning(s), {len(c.errors)} error(s).")
    print("CONFIG OK ✓" if not c.errors else "CONFIG CHECK FAILED — fix before running (experiment.yaml › failure_triage)")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check experiment.yaml against the runtime profile")
    ap.add_argument("--profile", type=Path, default=None)
    args = ap.parse_args(argv)
    path = args.profile or default_profile_path(ROOT)
    report = run_checks(path.resolve())
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    (out / "config_check.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
