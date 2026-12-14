#!/usr/bin/env python3
"""CLI entrypoint for the robotics worklist harness.

Usage (from repo root or pipeline/):
  python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage all
  python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage 1
  python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage validate
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_design import run_stage1  # noqa: E402
from optimize_transfers import run_stage3  # noqa: E402
from profile import ProfileError, default_profile_path, load_profile  # noqa: E402
from run_all_plates import run_stage2  # noqa: E402


def run_validate(profile: dict) -> int:
    """Run chemistry validation (test_worklist) against profile outputs."""
    import json

    import test_worklist

    # Prefer params actually used in the last Stage 2 (manifest), else profile.
    import run_all_plates as rap

    params = dict(profile["params"])
    manifest_path = profile["outputs"]["manifest"]
    if manifest_path.exists():
        try:
            man = json.loads(manifest_path.read_text())
            if isinstance(man.get("params"), dict):
                params = {**params, **man["params"]}
        except (json.JSONDecodeError, OSError):
            pass

    rap.PARAMS = params
    test_worklist.PARAMS = params
    test_worklist.WELL_VOLUME = params["well_volume"]
    test_worklist.FIXED_BASE = params["fixed_base_volume"]
    test_worklist.PIPETTED = test_worklist.WELL_VOLUME - test_worklist.FIXED_BASE
    test_worklist.WATER_PLATE = params["water_source"]["plate"]
    test_worklist.MIN_TIP = params["min_transfer_volume"]
    test_worklist.PLATE_GROUPS = profile["layout"].get("plate_groups")
    test_worklist.INPUT = profile["outputs"]["layout_directory"]
    test_worklist.OUTPUT = profile["outputs"]["directory"]
    return test_worklist.main()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Robotics worklist harness")
    parser.add_argument(
        "--profile",
        type=Path,
        default=None,
        help="Path to project YAML (default: profiles/media-opt.yaml)",
    )
    parser.add_argument(
        "--stage",
        choices=["all", "1", "2", "3", "validate", "feasibility"],
        default="all",
        help="Which stage to run",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Project root for resolving relative paths",
    )
    args = parser.parse_args(argv)

    profile_path = args.profile or default_profile_path(args.root)
    if not profile_path.is_absolute():
        profile_path = (Path.cwd() / profile_path).resolve()
        if not profile_path.exists():
            profile_path = (args.root / args.profile).resolve() if args.profile else default_profile_path(args.root)

    try:
        profile = load_profile(profile_path, root=args.root.resolve())
    except ProfileError as e:
        print(f"ERROR [{e.code}] {e}", file=sys.stderr)
        return 1

    print(f"Profile: {profile['project']['id']} ({profile_path})")
    if profile.get("limitations"):
        print("Limitations:")
        for line in profile["limitations"]:
            print(f"  - {line}")

    stages = []
    if args.stage == "all":
        stages = ["1", "2", "3", "validate"]
    else:
        stages = [args.stage]

    for stage in stages:
        print(f"\n=== Stage {stage} ===")
        if stage == "1":
            rc = run_stage1(profile)
        elif stage == "2":
            rc = run_stage2(profile)
        elif stage == "3":
            rc = run_stage3(profile)
        elif stage == "validate":
            rc = run_validate(profile)
        elif stage == "feasibility":
            from feasibility import analyze_profile

            rep = analyze_profile(profile)
            rc = 0 if rep.get("status") != "PARTIAL" else 2
        else:
            rc = 1
        if rc != 0:
            print(f"Stage {stage} failed with exit {rc}", file=sys.stderr)
            return rc

    print("\nHarness finished OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
