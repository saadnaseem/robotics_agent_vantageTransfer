"""
run_all_plates.py — Stage 2: generate every plate worklist + final stock deck.

Prefer:  python run_harness.py --profile ../profiles/media-opt.yaml --stage 2
Legacy:  python run_all_plates.py  (loads default profile)
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from media_transfer import DEFAULT_PARAMS, run_all
from profile import ProfileError, default_profile_path, load_profile, resolve_pattern

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# Module-level PARAMS (imported by test_worklist.py / check_volumes.py) = the default profile's params,
# so standalone runs of those scripts use the same limits as the harness. run_stage2 overwrites it
# with the params actually used.
def _default_params() -> dict:
    try:
        return dict(load_profile(default_profile_path(ROOT), root=ROOT)["params"])
    except (ProfileError, OSError):
        return dict(DEFAULT_PARAMS)


PARAMS = _default_params()


def discover_plate_numbers(layout_dir: Path) -> list[int]:
    nums = []
    for p in layout_dir.glob("plate*.csv"):
        m = re.fullmatch(r"plate(\d+)", p.stem)
        if m:
            nums.append(int(m.group(1)))
    if not nums:
        raise FileNotFoundError(
            f"No plate*.csv found in {layout_dir} — run Stage 1 (build_design) first."
        )
    return sorted(nums)


def overfill_wells_by_plate(profile: dict) -> dict:
    """{plate k: set of wells} for conditions listed in params.overfill_conditions (approved overfill)."""
    allowed = set(map(str, profile["params"].get("overfill_conditions") or []))
    path = profile["outputs"]["design_assigned"]
    if not allowed or not Path(path).exists():
        return {}
    a = pd.read_csv(path)
    a = a[a["Condition_ID"].astype(str).isin(allowed)]
    out: dict = {}
    for r in a.itertuples():
        out.setdefault(int(r.Plate), set()).add(str(r.Well))
    return out


def build_plate_list(profile: dict, plate_nums: list[int]) -> list[dict]:
    over = overfill_wells_by_plate(profile)
    return [
        {
            "plate": k,
            "overfill_wells": over.get(k, set()),
            "target_file": str(resolve_pattern(profile, "plate_pattern", k)),
            "out_worklist": str(resolve_pattern(profile, "worklist_pattern", k)),
        }
        for k in plate_nums
    ]


def file_fingerprint(path: Path, root: Path) -> dict:
    data = path.read_bytes()
    stat = path.stat()
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        rel = str(path)
    return {
        "path": rel,
        "size_bytes": stat.st_size,
        "mtime_iso": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def git_info(root: Path) -> dict | None:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root, capture_output=True, text=True, check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root, capture_output=True, text=True, check=True,
        ).stdout.strip()
        return {"commit": commit, "dirty": bool(dirty)}
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def write_flags_csv(profile: dict, summaries: list[dict]) -> Path:
    """Write flags.csv expected by test_worklist (may be empty)."""
    rows = []
    for s in summaries:
        for f in s.get("flags") or []:
            rows.append({
                "plate": f.get("plate"),
                "well": f.get("well", ""),
                "type": f.get("type", ""),
                "component": f.get("component", ""),
                "volume_uL": f.get("volume_uL", ""),
                "detail": f.get("detail", f.get("message", "")),
            })
    out = profile["outputs"]["directory"] / "flags.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        rows,
        columns=["plate", "well", "type", "component", "volume_uL", "detail"],
    ).to_csv(out, index=False)
    return out


def write_reservoir_report(profile: dict, summaries: list[dict]) -> Path:
    """output/reservoir_volumes.csv — µL drawn from every source reservoir, per destination plate and in total.

    Use it to know how much of each stock (and water) to prepare. Capacity applies per destination plate
    (reservoirs are refilled between plates); `max_per_plate_uL` must stay <= source_well_volume - dead_volume.
    """
    params = profile["params"]
    usable = params["source_well_volume"] - params["dead_volume"]
    rows: dict = {}
    for k, s in enumerate(summaries, 1):
        use = dict(s.get("source_use_uL", {}))
        use[f"{params['water_source']['plate']}:water"] = s.get("water_uL") or 0.0
        for key, v in use.items():
            rows.setdefault(key, {})[f"plate{k}_uL"] = v
    out = []
    for key, per in sorted(rows.items()):
        vals = list(per.values())
        out.append({"source": key, **per, "total_uL": round(sum(vals), 1), "max_per_plate_uL": round(max(vals), 1),
                    "usable_uL": usable, "ok": max(vals) <= usable})
    df = pd.DataFrame(out)
    path = profile["outputs"]["directory"] / "reservoir_volumes.csv"
    df.to_csv(path, index=False)
    print(f"Wrote {path.name}: volume to prepare per source reservoir (max per plate {df['max_per_plate_uL'].max():.0f} µL of {usable:.0f} usable)")
    return path


def write_run_manifest(
    profile: dict,
    summaries: list[dict],
    plate_nums: list[int],
) -> Path:
    root = profile["_root"]
    seed_high = profile["inputs"]["stock_high"]
    seed_low = profile["inputs"]["stock_low"]
    manifest_path = profile["outputs"]["manifest"]
    out_dir = profile["outputs"]["directory"]

    inputs = [file_fingerprint(seed_high, root), file_fingerprint(seed_low, root)]
    for k in plate_nums:
        inputs.append(file_fingerprint(resolve_pattern(profile, "plate_pattern", k), root))

    try:
        rel_profile = str(profile["_path"].relative_to(root))
    except ValueError:
        rel_profile = str(profile["_path"])

    manifest = {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "stage": "run_all_plates",
        "profile": {
            "id": profile["project"]["id"],
            "path": rel_profile,
        },
        "params": profile["params"],
        # Set when Stage 2 ran with different policy than the profile declares (greedy→budget retry).
        # The harness turns this into PASS_WITH_FLAGS so an override is never silent.
        "policy_override": profile.get("_override"),
        "inputs": inputs,
        "destination_plates": plate_nums,
        "git": git_info(root),
        "summaries": [
            {
                "target_file": s["target_file"],
                "worklist": s["worklist"],
                "dest_wells": s["dest_wells"],
                "transfers": s["transfers"],
                "source_wells_used": s["source_wells_used"],
                "new_wells": s["new_wells"],
                "stock_fallbacks": s["stock_fallbacks"],
                "failed_transfers": s["failed_transfers"],
                "over_capacity": s["over_capacity"],
                "errors": s["errors"],
                "warnings": s["warnings"],
                "water_uL": s.get("water_uL"),
                "source_use_uL": s.get("source_use_uL", {}),
                "clean": not (s["errors"] or s["failed_transfers"] or s["over_capacity"]),
            }
            for s in summaries
        ],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote {manifest_path.relative_to(root)}")
    return manifest_path


def _is_dirty(summaries: list[dict]) -> list[dict]:
    return [s for s in summaries if s["errors"] or s["failed_transfers"] or s["over_capacity"]]


def _run_dispense(profile: dict, params: dict) -> tuple[list[dict], list[int]]:
    layout_dir = profile["outputs"]["layout_directory"]
    plate_nums = discover_plate_numbers(layout_dir)
    summaries = run_all(
        build_plate_list(profile, plate_nums),
        seed_high=str(profile["inputs"]["stock_high"]),
        seed_low=str(profile["inputs"]["stock_low"]),
        deck_dir=str(profile["outputs"]["directory"]),
        params=params,
    )
    return summaries, plate_nums


def run_stage2(profile: dict) -> int:
    """Stage 2 with 002 triage: budget retry (constrained), then feasibility report + ask ladder."""
    global PARAMS
    params = dict(profile["params"])
    PARAMS = params

    summaries, plate_nums = _run_dispense(profile, params)
    dirty = _is_dirty(summaries)

    # Constrained repair (no ask): if greedy failed, retry once with budget + flagged sub-min (OQ-7/OQ-9).
    override = None
    if dirty and params.get("stock_selection", "greedy") != "budget":
        print(
            "\n--- Constrained repair: retry Stage 2 with stock_selection=budget, "
            "allow_sub_min_transfers=True ---"
        )
        override = {"stock_selection": [params.get("stock_selection"), "budget"],
                    "allow_sub_min_transfers": [params.get("allow_sub_min_transfers"), True]}
        params = {
            **params,
            "stock_selection": "budget",
            "allow_sub_min_transfers": True,
        }
        PARAMS = params
        summaries, plate_nums = _run_dispense(profile, params)
        dirty = _is_dirty(summaries)

    write_flags_csv(profile, summaries)
    if params.get("source_layout") != "reservoir_per_stock":     # reservoir mode writes its own (per physical plate)
        write_reservoir_report(profile, summaries)
    # Manifest records the params actually used for the last dispense attempt.
    profile_for_manifest = {**profile, "params": params, "_override": override}
    write_run_manifest(profile_for_manifest, summaries, plate_nums)

    n = len(plate_nums)
    clean = n - len(dirty)
    print(f"Done. {clean}/{n} plates clean.")

    excluded = sum(s.get("excluded_wells", 0) for s in summaries)
    sub_min = sum(s.get("sub_min_transfers", 0) for s in summaries)
    if excluded or sub_min:
        print(
            f"NOTE — constrained repair used: EXCLUDED_wells={excluded}, "
            f"sub_min_transfers={sub_min}. Review flags.csv / design_repair_report before bench.",
            file=sys.stderr,
        )

    if not dirty:
        if excluded:
            # Still succeed (OQ-9 partial pass) but leave a feasibility report for Round A context.
            try:
                from feasibility import analyze_profile

                analyze_profile(profile)
            except Exception as e:  # noqa: BLE001
                print(f"(feasibility report skipped: {e})", file=sys.stderr)
        return 0

    print(
        f"ERROR — {len(dirty)} plate(s) not clean "
        f"(volume/capacity/transfer failures).",
        file=sys.stderr,
    )
    print("\n=== Feasibility analysis (002 Step 1) ===", file=sys.stderr)
    try:
        from feasibility import analyze_profile

        rep = analyze_profile(profile)
        status = rep.get("status", "?")
        n_inf = rep.get("remaining_infeasible", "?")
    except Exception as e:  # noqa: BLE001 — triage must not hide Stage 2 failure
        print(f"Feasibility analysis failed: {e}", file=sys.stderr)
        status, n_inf = "ERROR", "?"

    print(
        f"\nTRIAGE (002-infeasibility-triage) — feasibility status={status}, "
        f"remaining_infeasible={n_inf}\n"
        "  Round A (ASK — lead): repair targets/stocks in design.csv or stock_*.csv\n"
        "  Round B (ASK only if Round A still fails): raise well_volume / profile params\n"
        "  Else: FAIL LOUD (this exit). Do not hand-edit worklists.\n"
        f"  Report: {profile['outputs']['directory'] / 'design_repair_report.md'}\n"
        "  See CLAUDE.md / experiment.yaml › failure_triage",
        file=sys.stderr,
    )
    return 1


def main(profile_path: Path | None = None) -> int:
    path = profile_path or default_profile_path(ROOT)
    try:
        profile = load_profile(path, root=ROOT)
        return run_stage2(profile)
    except (ProfileError, FileNotFoundError, ValueError) as e:
        print(f"\nERROR — Stage 2 failed:\n{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
