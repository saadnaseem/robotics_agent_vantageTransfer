"""
harness.py — the operator CLI: one command from design to validated Hamilton worklists, with gates.

    python harness.py check                      # config + feasibility preflight (writes reports only)
    python harness.py run                        # full cycle: config → feasibility → design → dispense
                                                 #   → optimize → validate → volumes → dashboard
    python harness.py run --from dispense        # resume at a stage (stages overwrite their outputs)
    python harness.py run --to design            # stop after a stage
    python harness.py status                     # last verdict + whether inputs changed since
    python harness.py archive                    # snapshot outputs → <outputs>/archive/<timestamp>/
    python harness.py orphans [--delete]         # generated plate files that are not in the design
    python harness.py plan-stocks                # stocks from components + ranges + caps (spec 004) → output/stock_plan/
    python harness.py suggest-stocks             # stocks that make THIS design fit (spec 003) → output/stock_proposal/
    python harness.py adopt-stocks --from DIR [--yes]   # diff; with --yes archive + replace input stock CSVs
    (all commands accept --profile <yaml>; default profiles/media-opt.yaml)

Relationship to the other entrypoints
    run_harness.py   low-level stage runner from spec 001 (`--stage 1|2|3|validate|feasibility`)
    harness.py       this file: gating, archiving, verdict, history, dashboard — it CALLS run_harness.py

Verdicts (process exit codes)
    PASS             0  every stage ok and nothing flagged
    PASS_WITH_FLAGS  2  every stage ok, but wells were EXCLUDED and/or transfers are below the
                        minimum. Expected on tight designs. Review <outputs>/flags.csv and
                        design_repair_report.md before the bench; excluded wells are NOT dispensed.
    FAIL             1  a gating stage failed or never ran. Stop and triage
                        (experiment.yaml › failure_triage). Never hand-edit outputs.

Guarantees: never edits inputs; never deletes your files without --delete (only the oldest archives
beyond the last 50 are pruned); archives the previous dispense outputs AND the plate layout before
overwriting them (no git history exists); logs every stage to <outputs>/logs/; appends every run to
<outputs>/run_history.jsonl. A run is FAIL if a control well is excluded or too large a share of wells
is excluded (experiment.yaml › flag_policy, default 25 %).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from profile import ProfileError, default_profile_path, load_profile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
KEEP_ARCHIVES = 50
DEFAULT_FLAG_POLICY = {"max_excluded_fraction": 0.25, "fail_if_control_excluded": True}

PASS, PASS_WITH_FLAGS, FAIL = "PASS", "PASS_WITH_FLAGS", "FAIL"
EXIT = {PASS: 0, FAIL: 1, PASS_WITH_FLAGS: 2}

# id, name, argv builder (profile path -> argv for `python`), gating?, accepted exit codes
STAGES = [
    {"id": "config", "name": "Validate experiment.yaml against the profile", "gate": True,
     "argv": lambda p: ["validate_config.py", "--profile", p]},
    {"id": "feasibility", "name": "Design feasibility (bounded repair iterations)", "gate": False, "ok_codes": (0, 2),
     "argv": lambda p: ["run_harness.py", "--profile", p, "--stage", "feasibility"]},
    {"id": "design", "name": "Stage 1 — design → plate layout", "gate": True,
     "argv": lambda p: ["run_harness.py", "--profile", p, "--stage", "1"]},
    {"id": "dispense", "name": "Stage 2 — worklists + deck maps", "gate": True,
     "argv": lambda p: ["run_harness.py", "--profile", p, "--stage", "2"]},
    {"id": "optimize", "name": "Stage 3 — 8-channel optimization", "gate": True,
     "argv": lambda p: ["run_harness.py", "--profile", p, "--stage", "3"]},
    {"id": "validate", "name": "Validate worklists", "gate": True,
     "argv": lambda p: ["run_harness.py", "--profile", p, "--stage", "validate"]},
    {"id": "volumes", "name": "Volume / depletion audit", "gate": False,
     "argv": lambda p: ["check_volumes.py"]},
    {"id": "dashboard", "name": "Build dashboard", "gate": False,
     "argv": lambda p: ["dashboard.py"]},
]
STAGE_IDS = [s["id"] for s in STAGES]
DEFAULT_LAYOUT_ONLY = ("config", "volumes", "dashboard")


class Paths:
    """Everything the harness reads/writes, derived from the profile."""

    def __init__(self, profile: dict):
        self.profile = profile
        self.root: Path = profile["_root"]
        self.out: Path = profile["outputs"]["directory"]
        self.layout: Path = profile["outputs"]["layout_directory"]
        self.logs = self.out / "logs"
        self.archive = self.out / "archive"
        self.summary = self.out / "run_summary.json"
        self.history = self.out / "run_history.jsonl"
        self.flags = self.out / "flags.csv"
        self.yaml = self.root / "experiment.yaml"

    def inputs(self) -> list[Path]:
        p = self.profile
        return [p["inputs"]["design"], p["inputs"]["stock_high"], p["inputs"]["stock_low"],
                p["_path"], self.yaml]

    def layout_files(self) -> list[Path]:
        """Generated Stage-1 layout (needed to map an archived worklist back to its conditions)."""
        o = self.profile["outputs"]
        return [o["design_assigned"], o["plate_maps"], *sorted(self.layout.glob("plate*.csv"))]


# --------------------------------------------------------------------------- #
def now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")


def say(msg: str = "") -> None:
    print(msg, flush=True)


def fingerprints(paths: Paths) -> dict:
    """sha256 of everything a result depends on: inputs, config, generated layout and pipeline code."""
    out = {}
    outputs = sorted(paths.out.glob("transfer_instructions_plate*")) + [paths.flags]
    for p in [*paths.inputs(), *paths.layout_files(), *sorted(HERE.glob("*.py")), *outputs]:
        if p.exists():
            try:
                key = str(p.relative_to(paths.root))
            except ValueError:
                key = str(p)
            out[key] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def plate_numbers(paths: Paths) -> list[int]:
    return sorted(int(p.stem[5:]) for p in paths.layout.glob("plate*.csv") if p.stem[5:].isdigit())


def collect_flags(paths: Paths) -> dict:
    if not paths.flags.exists():
        return {"excluded_wells": 0, "sub_min_transfers": 0, "stock_switches": 0, "available": False}
    df = pd.read_csv(paths.flags)
    count = lambda t: int((df["type"] == t).sum()) if "type" in df else 0  # noqa: E731
    return {"excluded_wells": count("excluded_well"), "sub_min_transfers": count("sub_min_transfer"),
            "overfilled_wells": count("overfilled_well"),
            "stock_switches": count("stock_switched"), "available": True}


def _worklist_digest(paths: Paths) -> str:
    h = hashlib.sha256()
    for f in sorted(paths.out.glob("transfer_instructions_plate*.csv")) + [paths.flags]:   # xlsx bytes differ per write
        if f.exists():
            h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()


def archive_outputs(paths: Paths, reason: str) -> Path | None:
    """Copy outputs + the plate layout aside (no git ⇒ protects worklists that may have gone to the robot).

    Skipped when there is nothing to protect, or when the newest archive already holds identical worklists
    (so failed re-runs do not burn slots). Only archives beyond KEEP_ARCHIVES are pruned.
    """
    if not paths.out.exists():
        return None
    items = [p for p in paths.out.iterdir() if p.name not in ("archive", "archive_inputs", "logs")]
    if not any(p.name.startswith("transfer_instructions") for p in items):
        return None
    digest = _worklist_digest(paths)
    existing = sorted(d for d in paths.archive.iterdir() if d.is_dir()) if paths.archive.exists() else []
    if existing and (existing[-1] / "ARCHIVE_NOTE.txt").exists() and f"digest: {digest}" in (existing[-1] / "ARCHIVE_NOTE.txt").read_text():
        return None
    dest = paths.archive / datetime.now().strftime("%Y%m%d-%H%M%S")
    n = 1
    while dest.exists():                       # two archives in the same second
        dest = dest.with_name(f"{dest.name.split('-x')[0]}-x{n}")
        n += 1
    dest.mkdir(parents=True)
    for p in items:
        shutil.copytree(p, dest / p.name) if p.is_dir() else shutil.copy2(p, dest / p.name)
    (dest / "layout").mkdir()
    for f in paths.layout_files():
        if f.exists():
            shutil.copy2(f, dest / "layout" / f.name)
    (dest / "ARCHIVE_NOTE.txt").write_text(f"reason: {reason}\ncreated: {now_iso()}\ndigest: {digest}\n")
    for old in sorted(d for d in paths.archive.iterdir() if d.is_dir())[:-KEEP_ARCHIVES]:
        shutil.rmtree(old)
    return dest


def run_stage(stage: dict, paths: Paths, profile_path: Path) -> dict:
    t0 = time.time()
    argv = stage["argv"](str(profile_path))
    proc = subprocess.run([sys.executable, *argv], cwd=HERE, capture_output=True, text=True)
    text = proc.stdout + (("\n--- stderr ---\n" + proc.stderr) if proc.stderr.strip() else "")
    paths.logs.mkdir(parents=True, exist_ok=True)
    (paths.logs / f"{stage['id']}.log").write_text(text)
    ok = proc.returncode in stage.get("ok_codes", (0,))
    boilerplate = ("Harness finished OK.",)
    lines = [l.strip() for l in (proc.stdout if ok else text).strip().splitlines()
             if l.strip() and l.strip() not in boilerplate]
    informative = [l for l in lines if not l.startswith("Wrote")]       # "Wrote …" lines say nothing
    lines = informative or lines
    if not ok:                                  # surface the actual failing check, not stderr boilerplate
        failing = [l for l in lines if "FAIL" in l or "ERROR" in l or "error" in l.lower()]
        lines = failing or lines
    if stage["id"] == "feasibility" and ok:
        try:
            rep = json.loads((paths.out / "design_repair_report.json").read_text())
            lines = [f"{rep['status']}: {rep['remaining_infeasible']}/{rep['conditions']} condition(s) cannot be "
                     f"dispensed (wells excluded + flagged); {len(rep.get('sub_min_conditions', {}))} with sub-min doses"]
        except (OSError, KeyError, json.JSONDecodeError):
            pass
    if stage["id"] == "dispense" and ok:
        try:
            man = json.loads((paths.out / "run_manifest.json").read_text())
            n = len(man["summaries"])
            lines = [f"{sum(1 for x in man['summaries'] if x.get('clean'))}/{n} plates clean"]
        except (OSError, KeyError, json.JSONDecodeError):
            pass
    if stage["id"] == "dashboard" and ok:
        lines = ["dashboard rebuilt"]
    level = "ok" if ok else ("fail" if stage["gate"] else "warn")      # advisory stages only warn
    return {"id": stage["id"], "name": stage["name"], "exit_code": proc.returncode, "ok": ok, "level": level,
            "seconds": round(time.time() - t0, 1), "gate": stage["gate"],
            "last_line": (lines[-1] if lines else "")[:200],
            "log": str((paths.logs / f"{stage['id']}.log").relative_to(paths.root))}


def flag_policy(paths: Paths) -> dict:
    try:
        cfg = yaml.safe_load(paths.yaml.read_text()) or {}
    except (OSError, yaml.YAMLError):
        cfg = {}
    return {**DEFAULT_FLAG_POLICY, **(cfg.get("flag_policy") or {})}


def policy_violations(paths: Paths, policy: dict | None = None) -> list[str]:
    """Reasons a flagged run must be a FAIL rather than a partial pass (excluded controls / too many exclusions)."""
    policy = policy or flag_policy(paths)
    assigned = paths.profile["outputs"]["design_assigned"]
    if not paths.flags.exists() or not assigned.exists():
        return []
    flags = pd.read_csv(paths.flags)
    ex = flags[flags["type"] == "excluded_well"] if "type" in flags else flags.iloc[0:0]
    if ex.empty:
        return []
    layout = pd.read_csv(assigned)
    out = []
    if policy.get("fail_if_control_excluded"):
        design = pd.read_csv(paths.profile["inputs"]["design"])
        design.columns = [c.strip() for c in design.columns]
        controls = set()
        if "is_control" in design:
            from build_design import is_control_value
            controls = set(design.loc[design["is_control"].map(is_control_value), "Condition_ID"].astype(str))
        key = layout.assign(Condition_ID=layout["Condition_ID"].astype(str)).set_index(["Plate", "Well"])["Condition_ID"]
        hit = sorted({key.get((int(r.plate), str(r.well))) for r in ex.itertuples()} & controls)
        if hit:
            out.append(f"control condition(s) excluded: {hit}")
    frac = len(ex) / max(len(layout), 1)
    if frac > float(policy.get("max_excluded_fraction", 1.0)):
        out.append(f"{len(ex)}/{len(layout)} wells excluded ({frac:.0%}) exceeds flag_policy.max_excluded_fraction "
                   f"{float(policy['max_excluded_fraction']):.0%}")
    return out


def decide_verdict(results: list[dict], flags: dict, expected_gates: list[str],
                   violations: list[str] | None = None, override: dict | None = None) -> str:
    ran = {r["id"]: r for r in results}
    if any(r["gate"] and not r["ok"] for r in results):
        return FAIL
    if any(g not in ran for g in expected_gates):      # a gating stage never ran (e.g. stopped early)
        return FAIL
    if violations:
        return FAIL
    if flags["excluded_wells"] or flags["sub_min_transfers"] or flags.get("overfilled_wells") or override:
        return PASS_WITH_FLAGS
    return PASS


def blocking_questions(paths: Paths) -> list[str]:
    try:
        cfg = yaml.safe_load(paths.yaml.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    return [q["id"] for q in cfg.get("open_questions", []) if q.get("blocks_run")]


# --------------------------------------------------------------------------- #
def load_paths(profile_arg: Path | None) -> tuple[Paths, Path] | None:
    path = (profile_arg or default_profile_path(ROOT)).resolve()
    try:
        return Paths(load_profile(path, root=ROOT)), path
    except ProfileError as e:
        say(f"FAIL  profile invalid [{e.code}]: {e}")
        return None


def cmd_run(args) -> int:
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, profile_path = loaded
    start, end = STAGE_IDS.index(args.from_stage), STAGE_IDS.index(args.to_stage)
    if start > end:
        say("FAIL  --from must not come after --to")
        return EXIT[FAIL]
    selected = [s for s in STAGES[start:end + 1] if not (args.skip_volumes and s["id"] == "volumes")]
    is_default = profile_path == default_profile_path(ROOT).resolve()
    if not is_default:
        # validate_config / check_volumes / dashboard assume experiment.yaml + the default layout (Phase 2).
        skipped = [s["id"] for s in selected if s["id"] in DEFAULT_LAYOUT_ONLY]
        selected = [s for s in selected if s["id"] not in DEFAULT_LAYOUT_ONLY]
        if skipped:
            say(f"   note: non-default profile — skipping {', '.join(skipped)} (default-layout only)")
    if start > STAGE_IDS.index("design") and not plate_numbers(paths):
        say("FAIL  no plate*.csv layout found — start from the 'design' stage.")
        return EXIT[FAIL]

    say(f"== harness run {now_iso()}  profile={paths.profile['project']['id']}")
    say(f"   stages: {' → '.join(s['id'] for s in selected)}")
    if any(s["id"] in ("design", "dispense") for s in selected):      # design rewrites the layout the worklists map to
        arc = archive_outputs(paths, "auto, before design/dispense")
        if arc:
            say(f"   archived previous outputs + layout → {arc.relative_to(paths.root)}")

    results = []
    for stage in selected:
        if stage["id"] == "dashboard":
            continue                                                  # built after the summary is written
        if stage["id"] == "dispense":                                 # generated leftovers of an older design
            for orphan in orphan_files(paths):
                orphan.unlink()
                say(f"   removed stale generated file {orphan.relative_to(paths.root)} (archived)")
        r = run_stage(stage, paths, profile_path)
        results.append(r)
        say(f"  [{r['level']:<4}] {stage['id']:<12} {r['seconds']:>5}s  {r['last_line']}")
        if not r["ok"] and stage["gate"]:
            say(f"         ↳ stopped. Log: {r['log']}  — triage: experiment.yaml › failure_triage")
            break

    flags = collect_flags(paths)
    ran_dispense = any(r["id"] == "dispense" for r in results)
    gates = [s["id"] for s in selected if s["gate"]]
    violations = policy_violations(paths)          # evaluated on whatever flags are reported, even if carried over
    override = None
    try:
        override = json.loads((paths.out / "run_manifest.json").read_text()).get("policy_override")
    except (OSError, json.JSONDecodeError):
        pass
    verdict = decide_verdict(results, flags, gates, violations, override)
    blocking = blocking_questions(paths)
    # Partial = some gating stage did not run. (--skip-volumes only drops an advisory stage; see docs.)
    partial = any(s["gate"] and s["id"] not in [r["id"] for r in results] for s in STAGES)
    summary = {
        "run_id": datetime.now().strftime("%Y%m%d-%H%M%S"), "finished_at": now_iso(),
        "profile": str(profile_path.relative_to(ROOT)) if ROOT in profile_path.parents else str(profile_path),
        "verdict": verdict, "stages": results, "flags": flags, "inputs": fingerprints(paths),
        "flags_from_previous_dispense": not ran_dispense, "flag_policy_violations": violations,
        "policy_override": override,
        "blocking_open_questions": blocking,
        "ready_for_bench_review": verdict != FAIL and not blocking and not partial,
        "partial_run": partial,
    }
    paths.out.mkdir(parents=True, exist_ok=True)
    paths.summary.write_text(json.dumps(summary, indent=2) + "\n")
    with paths.history.open("a") as fh:
        fh.write(json.dumps({k: summary[k] for k in ("run_id", "finished_at", "verdict", "flags", "inputs")}) + "\n")
    dash_built = False
    if is_default:                                         # after the summary, so it shows THIS run
        run_stage(next(s for s in STAGES if s["id"] == "dashboard"), paths, profile_path)
        dash_built = True

    say("")
    say(f"== VERDICT: {verdict}")
    for v in violations:
        say(f"   ✗ FLAG POLICY VIOLATION: {v}")
    if override:
        say(f"   ⚠ POLICY OVERRIDE: Stage 2 ran with different settings than the profile ({override}).")
    if not ran_dispense:
        say("   note: flags shown are from the previous dispense run.")
    if verdict == PASS_WITH_FLAGS:
        say(f"   ⚠ FLAGGED: {flags['excluded_wells']} well(s) EXCLUDED (not dispensed), "
            f"{flags['sub_min_transfers']} sub-minimum transfer(s), "
            f"{flags.get('overfilled_wells', 0)} approved OVERFILLED well(s).")
        say("   Review flags.csv and design_repair_report.md before the bench.")
    if partial:
        say("   PARTIAL RUN: stages outside the selected range did not run — this verdict is not final.")
    if verdict != FAIL and blocking:
        say(f"   NOT READY FOR BENCH: blocking open questions {', '.join(blocking)} (experiment.yaml)")
    if dash_built:
        say(f"   Dashboard: {(paths.out / 'dashboard.html').relative_to(paths.root)}")
    return EXIT[verdict]


def cmd_check(args) -> int:
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, profile_path = loaded
    say("== preflight (reports only; no worklists touched)")
    rc = 0
    is_default = profile_path == default_profile_path(ROOT).resolve()
    if not is_default:
        say("   note: non-default profile — skipping config (default-layout only)")
    for sid in ("config", "feasibility") if is_default else ("feasibility",):
        r = run_stage(next(s for s in STAGES if s["id"] == sid), paths, profile_path)
        say(f"  [{'ok  ' if r['ok'] else 'FAIL'}] {sid:<12} {r['last_line']}")
        rc = rc or (0 if r["ok"] else 1)
    return rc


def cmd_status(args) -> int:
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, _ = loaded
    if not paths.summary.exists():
        say("No run yet — `python harness.py run`.")
        return EXIT[FAIL]
    s = json.loads(paths.summary.read_text())
    say(f"last run {s['run_id']}: {s['verdict']}  (partial run: {s['partial_run']})")
    for r in s["stages"]:
        say(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['id']:<12} {r['last_line']}")
    say(f"flags: {s['flags']}")
    now = fingerprints(paths)
    stale = [k for k, v in now.items() if s["inputs"].get(k) != v]
    say(f"ready_for_bench_review: {s.get('ready_for_bench_review')}  blocking questions: {s.get('blocking_open_questions')}")
    if stale:
        say(f"STALE — inputs/code changed since this run: {', '.join(stale)}  → rerun `harness.py run`")
        return EXIT[FAIL]                      # a stale result must never read as good
    return EXIT[s["verdict"]]


def cmd_archive(args) -> int:
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, _ = loaded
    dest = archive_outputs(paths, "manual")
    say(f"archived → {dest.relative_to(paths.root)}" if dest else "nothing to archive")
    return 0


def orphan_files(paths: Paths) -> list[Path]:
    assigned = paths.profile["outputs"]["design_assigned"]
    if not assigned.exists():
        return []
    wanted = set(pd.read_csv(assigned)["Plate"].astype(int))
    found = [p for p in paths.layout.glob("plate*.csv") if p.stem[5:].isdigit() and int(p.stem[5:]) not in wanted]
    for p in paths.out.glob("transfer_instructions_plate*"):
        digits = p.stem.removeprefix("transfer_instructions_plate").split("_")[0]
        if digits.isdigit() and int(digits) not in wanted:
            found.append(p)
    return sorted(found)


def cmd_orphans(args) -> int:
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, _ = loaded
    orphans = orphan_files(paths)
    if not orphans:
        say("no orphan generated files")
        return 0
    for p in orphans:
        say(f"  orphan: {p.relative_to(paths.root)}")
        if args.delete:
            p.unlink()
    say("deleted (inputs untouched)." if args.delete else "re-run with --delete to remove them (ask the user first).")
    return 0


def cmd_plan_stocks(args) -> int:
    import stock_planner
    argv = ["--components", str(args.components)] + (["--profile", str(args.profile)] if args.profile else [])
    return stock_planner.main(argv)


def cmd_suggest_stocks(args) -> int:
    import suggest_stocks
    argv = ["--components", str(args.components)] + (["--profile", str(args.profile)] if args.profile else [])
    return suggest_stocks.main(argv)


def _read_stock(path: Path) -> dict:
    if not path.exists():
        return {}
    df = pd.read_csv(path)
    return {str(r.Component).strip(): (str(r.Well).strip(), float(r.Concentration)) for r in df.itertuples()}


def _check_stock_file(path: Path) -> list[str]:
    """Problems that make a proposed stock CSV unsafe to adopt (empty list = OK)."""
    if not path.exists():
        return [f"{path.name} missing"]
    try:
        df = pd.read_csv(path)
    except Exception as e:  # noqa: BLE001
        return [f"{path.name} unreadable: {e}"]
    errs = []
    if list(df.columns[:3]) != ["Well", "Component", "Concentration"]:
        errs.append(f"{path.name}: header must be Well,Component,Concentration")
        return errs
    conc = pd.to_numeric(df["Concentration"], errors="coerce")
    if conc.isna().any() or (conc <= 0).any():
        errs.append(f"{path.name}: every Concentration must be a positive number")
    if df["Well"].duplicated().any():
        errs.append(f"{path.name}: duplicate wells {sorted(df.loc[df['Well'].duplicated(), 'Well'])}")
    if df["Component"].duplicated().any():
        errs.append(f"{path.name}: duplicate components {sorted(df.loc[df['Component'].duplicated(), 'Component'])}")
    return errs


def _fmt_conc(x: float) -> str:
    import stock_planner
    return stock_planner.fmt_num(x)            # plain decimal (YAML would read '1e-05' as a string)


def _sync_experiment_yaml(yaml_path: Path, high: dict, low: dict) -> list[str]:
    """Mirror adopted concentrations into experiment.yaml › components, editing only the two values per line."""
    import re
    if not yaml_path.exists():
        return []
    lines, changed = yaml_path.read_text().splitlines(keepends=True), []
    for i, line in enumerate(lines):
        m = re.match(r"\s*-\s*\{\s*name:\s*['\"]?([^,'\"}]+)['\"]?\s*,", line)
        if not m:
            continue
        comp, new = m.group(1).strip(), line
        for key, src in (("stock_high", high), ("stock_low", low)):
            if comp in src:
                new = re.sub(r"(\b" + key + r":\s*)([^,}]+)", lambda mm, v=_fmt_conc(src[comp][1]): mm.group(1) + v, new, count=1)
        if new != line:
            lines[i] = new
            changed.append(comp)
    yaml_path.write_text("".join(lines))
    return changed


def cmd_adopt_stocks(args) -> int:
    """Replace input/stock_{high,low}_S1.csv with a reviewed proposal. Dry run unless --yes. All-or-nothing."""
    loaded = load_paths(args.profile)
    if not loaded:
        return EXIT[FAIL]
    paths, profile_path = loaded
    src = args.from_dir.resolve()
    targets = {"high": paths.profile["inputs"]["stock_high"], "low": paths.profile["inputs"]["stock_low"]}
    problems = [e for t in targets for e in _check_stock_file(src / f"stock_{t}_S1.csv")]
    if problems:
        for e in problems:
            say(f"FAIL  {e}")
        say("FAIL  nothing adopted (a proposal needs BOTH stock_high_S1.csv and stock_low_S1.csv, valid and unique)")
        return EXIT[FAIL]
    new = {t: _read_stock(src / f"stock_{t}_S1.csv") for t in targets}
    if set(new["high"]) != set(new["low"]):
        say(f"FAIL  HIGH and LOW proposals list different components: {sorted(set(new['high']) ^ set(new['low']))}")
        return EXIT[FAIL]
    say(f"== adopt stocks from {src}")
    n_diff = 0
    for t, dest in targets.items():
        old = _read_stock(dest)
        for comp in sorted(set(old) | set(new[t])):
            a, b = old.get(comp), new[t].get(comp)
            if a != b:
                n_diff += 1
                say(f"  {t.upper():<4} {comp:<18} {('%s %g' % a) if a else '—':>16}  →  {('%s %g' % b) if b else '— (removed)'}")
    if not n_diff:
        say("  no differences — nothing to adopt")
        return 0
    if not args.yes:
        say("  dry run: nothing changed. Re-run with --yes to archive the current stock files and adopt these.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest_dir = paths.out / "archive_inputs" / stamp
    n = 1
    while dest_dir.exists():
        dest_dir = dest_dir.with_name(f"{stamp}-x{n}")
        n += 1
    dest_dir.mkdir(parents=True)
    backups = {}
    for f in [*targets.values(), paths.yaml]:
        if f.exists():
            shutil.copy2(f, dest_dir / f.name)
            backups[f] = dest_dir / f.name

    def rollback(reason: str) -> int:
        for orig, bak in backups.items():
            shutil.copy2(bak, orig)
        say(f"FAIL  {reason} — rolled back; inputs and experiment.yaml restored")
        return EXIT[FAIL]

    try:
        for t, dest in targets.items():
            tmp = dest.with_suffix(".csv.adopting")
            shutil.copy2(src / f"stock_{t}_S1.csv", tmp)
            tmp.replace(dest)                                    # atomic per file
        synced = _sync_experiment_yaml(paths.yaml, new["high"], new["low"])
    except Exception as e:  # noqa: BLE001
        return rollback(f"adoption failed: {e}")
    check = subprocess.run([sys.executable, "validate_config.py", "--profile", str(profile_path)],
                           cwd=HERE, capture_output=True, text=True)
    if check.returncode != 0:
        errs = [l.strip() for l in check.stdout.splitlines() if l.strip().startswith("FAIL")]
        return rollback("config no longer consistent after adoption: " + ("; ".join(errs[:3]) or "see validate_config.py"))
    (dest_dir / "ARCHIVE_NOTE.txt").write_text(f"reason: adopt-stocks from {src}\ncreated: {now_iso()}\n")
    say(f"  adopted. Previous stock files + experiment.yaml archived → {dest_dir.relative_to(paths.root)}")
    say(f"  experiment.yaml › components updated for: {', '.join(synced) or 'none'}")
    say("  config check passed. next: python harness.py run")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Gated cycle runner for the robotics worklist harness",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", type=Path, default=None, help="profile YAML (default profiles/media-opt.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", parents=[common], help="run the cycle (all stages by default)")
    r.add_argument("--from", dest="from_stage", choices=STAGE_IDS, default=STAGE_IDS[0])
    r.add_argument("--to", dest="to_stage", choices=STAGE_IDS, default=STAGE_IDS[-1])
    r.add_argument("--skip-volumes", action="store_true")
    r.set_defaults(fn=cmd_run)
    sub.add_parser("check", parents=[common], help="config + feasibility preflight").set_defaults(fn=cmd_check)
    sub.add_parser("status", parents=[common], help="last verdict").set_defaults(fn=cmd_status)
    sub.add_parser("archive", parents=[common], help="snapshot outputs").set_defaults(fn=cmd_archive)
    o = sub.add_parser("orphans", parents=[common], help="list/delete generated files not in the design")
    o.add_argument("--delete", action="store_true")
    o.set_defaults(fn=cmd_orphans)
    import stock_planner
    comps_default = ROOT / stock_planner.planner_settings()["components_file"]
    ps = sub.add_parser("plan-stocks", parents=[common], help="recommend stocks from ranges + caps (spec 004)")
    ps.add_argument("--components", type=Path, default=comps_default)
    ps.set_defaults(fn=cmd_plan_stocks)
    ss = sub.add_parser("suggest-stocks", parents=[common], help="propose stocks that fit the current design (spec 003)")
    ss.add_argument("--components", type=Path, default=comps_default)
    ss.set_defaults(fn=cmd_suggest_stocks)
    ad = sub.add_parser("adopt-stocks", parents=[common], help="replace input stock CSVs with a reviewed proposal")
    ad.add_argument("--from", dest="from_dir", type=Path, required=True)
    ad.add_argument("--yes", action="store_true", help="actually replace (otherwise dry run)")
    ad.set_defaults(fn=cmd_adopt_stocks)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
