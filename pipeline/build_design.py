"""
build_design.py — Stage 1: ONE design file -> plate layout with recipes attached

Prefer:  python run_harness.py --profile ../profiles/media-opt.yaml --stage 1
Legacy:  python build_design.py   (loads default profiles/media-opt.yaml)
"""

from __future__ import annotations

import math
import random
import re
import sys
from pathlib import Path

import pandas as pd

from profile import ProfileError, default_profile_path, load_profile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

ID_COL = "Condition_ID"
IS_CONTROL_COL = "is_control"
ROWS_ALL = list("ABCDEFGH")
COLS = list(range(1, 13))

_TRUTHY = {"true", "t", "1", "yes", "y", "control", "ctrl"}


def generate_wells(rows_available: list[str]) -> list[str]:
    return [f"{r}{c}" for r in rows_available for c in COLS]


def split_evenly(items: list, n_bins: int) -> list[list]:
    base, extra = divmod(len(items), n_bins)
    sizes = [base + 1 if i < extra else base for i in range(n_bins)]
    out, idx = [], 0
    for size in sizes:
        out.append(items[idx:idx + size])
        idx += size
    return out


def is_control_value(v) -> bool:
    if pd.isna(v):
        return False
    return str(v).strip().lower() in _TRUTHY


def load_design(path: Path):
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    if ID_COL not in df.columns:
        raise ValueError(f"{path.name} missing required column '{ID_COL}'")
    if IS_CONTROL_COL not in df.columns:
        print(f"  ! '{IS_CONTROL_COL}' column not found — treating ALL conditions as samples.")
        df[IS_CONTROL_COL] = False

    if df[ID_COL].duplicated().any():
        dups = df.loc[df[ID_COL].duplicated(), ID_COL].tolist()
        raise ValueError(f"Duplicate {ID_COL}s in {path.name}: {dups}")

    components = [c for c in df.columns if c not in (ID_COL, IS_CONTROL_COL)]
    if not components:
        raise ValueError("No component columns found (only Condition_ID / is_control present).")

    df["_is_control"] = df[IS_CONTROL_COL].apply(is_control_value)
    samples = df.loc[~df["_is_control"], ID_COL].tolist()
    controls = df.loc[df["_is_control"], ID_COL].tolist()

    print(f"Loaded {len(df)} conditions from {path.name}: "
          f"{len(samples)} samples + {len(controls)} controls")
    print(f"  components ({len(components)}): {components}")
    print(f"  controls: {controls if controls else '(none)'}")
    return df, components, samples, controls


def validate_components_in_stock(components: list[str], stock_high: Path, stock_low: Path) -> None:
    stock_comps: set[str] = set()
    for path in (stock_high, stock_low):
        if not path.exists():
            raise FileNotFoundError(f"Stock file missing: {path} — required before layout.")
        df = pd.read_csv(path)
        if "Component" not in df.columns:
            raise ValueError(f"{path.name} missing required column 'Component'")
        stock_comps.update(df["Component"].dropna().astype(str).str.strip())

    missing = [c for c in components if c not in stock_comps]
    if missing:
        raise ValueError(
            f"Design component(s) not in {stock_high.name} or {stock_low.name}: {missing}\n"
            f"  design: {components}\n"
            f"  stock:  {sorted(stock_comps)}")


def validate_dilution_feasible(
    design: pd.DataFrame, components: list[str], stock_high: Path, stock_low: Path
) -> None:
    max_stock: dict[str, float] = {}
    for path in (stock_high, stock_low):
        df = pd.read_csv(path)
        if "Concentration" not in df.columns:
            raise ValueError(f"{path.name} missing required column 'Concentration'")
        df["Component"] = df["Component"].astype(str).str.strip()
        for comp, conc in df.groupby("Component")["Concentration"].max().items():
            max_stock[comp] = max(max_stock.get(comp, 0.0), float(conc))

    problems = []
    for comp in components:
        max_target = pd.to_numeric(design[comp], errors="coerce").max()
        strongest = max_stock.get(comp, 0.0)
        if pd.notna(max_target) and max_target >= strongest:
            problems.append((comp, round(float(max_target), 4), round(strongest, 4)))
    if problems:
        lines = [f"  {c}: max target {t} >= strongest stock {s} (cannot dilute)"
                 for c, t, s in problems]
        raise ValueError(
            "Impossible dilution — target meets/exceeds available stock:\n"
            + "\n".join(lines)
            + "\n  Fix the design targets, or provide a more concentrated stock."
        )


def decide_n_plates(
    n_samples: int,
    n_controls: int,
    replicates: int,
    wells_per_plate: int,
    n_plates_cfg: int | None,
) -> int:
    control_wells = n_controls * replicates
    sample_slots = wells_per_plate - control_wells
    if sample_slots < replicates:
        raise ValueError(
            f"Controls take {control_wells} wells/plate, leaving {sample_slots} for samples "
            f"(< {replicates}). Too many controls for a {wells_per_plate}-well usable plate.")
    conds_per_plate = sample_slots // replicates
    auto = math.ceil(n_samples / conds_per_plate) if n_samples else 1

    if n_plates_cfg is None:
        n = auto
        print(f"  auto-computed plates: {n} "
              f"(<= {conds_per_plate} sample conditions/plate, {control_wells} control wells/plate)")
    else:
        n = int(n_plates_cfg)
        if n < auto:
            raise ValueError(f"n_plates={n} too few; need at least {auto} to fit {n_samples} samples.")
        print(f"  using configured n_plates={n} (minimum needed = {auto})")
    return n


def group_samples(samples: list[str], groups: list[str]) -> dict[str, list[str]]:
    """Samples by Condition_ID prefix (`<prefix>_…` or starting with `<prefix>`), in group order.
    Every sample must match exactly one group (longest prefix wins)."""
    out: dict[str, list[str]] = {g: [] for g in groups}
    unmatched = []
    for s in samples:
        hits = [g for g in groups if s == g or s.startswith(g + "_") or s.startswith(g)]
        if not hits:
            unmatched.append(s)
            continue
        out[max(hits, key=len)].append(s)
    if unmatched:
        raise ValueError(f"{len(unmatched)} design(s) match no plate group {groups}: {unmatched[:5]}")
    empty = [g for g, v in out.items() if not v]
    if empty:
        raise ValueError(f"plate group(s) with no designs: {empty}")
    return out


def assign(
    samples: list[str],
    controls: list[str],
    n_plates: int,
    replicates: int,
    rows_available: list[str],
    plate_samples: list[list[str]] | None = None,
) -> list[dict]:
    """plate_samples: optional pre-split samples per plate (plate groups); else shuffled and split evenly."""
    if plate_samples is None:
        shuffled = samples.copy()
        random.shuffle(shuffled)
        plate_samples = split_evenly(shuffled, n_plates)
    wells_pool = generate_wells(rows_available)

    records: list[dict] = []
    for p in range(1, n_plates + 1):
        entries = [(c, r) for c in plate_samples[p - 1] for r in range(1, replicates + 1)]
        entries += [(c, r) for c in controls for r in range(1, replicates + 1)]
        random.shuffle(entries)

        wells = wells_pool.copy()
        random.shuffle(wells)
        if len(entries) > len(wells):
            raise ValueError(f"Plate {p} overflow: {len(entries)} entries > {len(wells)} wells.")

        for (cond, rep), well in zip(entries, wells):
            records.append({"Condition_ID": cond, "Plate": p, "Well": well, "Replicate": rep})
    return records


def validate_layout(
    records: list[dict],
    samples: list[str],
    controls: list[str],
    n_plates: int,
    replicates: int,
    rows_reserved: list[str],
) -> None:
    df = pd.DataFrame(records)
    assert df["Well"].notna().all() and df["Plate"].notna().all(), "missing Plate/Well"
    in_reserved = df["Well"].str[0].isin(rows_reserved).sum()
    assert in_reserved == 0, f"{in_reserved} wells landed in reserved row(s) {rows_reserved}"
    dups = df.duplicated(["Plate", "Well"]).sum()
    assert dups == 0, f"{dups} duplicate (Plate, Well) assignments"

    s = df[df["Condition_ID"].isin(samples)]
    assert (s.groupby("Condition_ID")["Plate"].nunique() == 1).all(), "a sample spans >1 plate"
    assert (s.groupby("Condition_ID").size() == replicates).all(), "a sample != REPLICATES reps"

    for ctrl in controls:
        per_plate = df[df["Condition_ID"] == ctrl].groupby("Plate").size()
        assert len(per_plate) == n_plates and (per_plate == replicates).all(), \
            f"control {ctrl} not {replicates}/plate on all {n_plates} plates: {per_plate.to_dict()}"


def write_master(records, design, components, master_csv: Path) -> pd.DataFrame:
    layout = pd.DataFrame(records)
    master = layout.merge(design[[ID_COL] + components], on=ID_COL, how="left",
                          validate="many_to_one")
    master = master[[ID_COL, "Plate", "Well", "Replicate"] + components]
    master = master.sort_values(["Plate", "Well"]).reset_index(drop=True)
    master_csv.parent.mkdir(parents=True, exist_ok=True)
    master.to_csv(master_csv, index=False)
    print(f"Wrote {master_csv.name}: {len(master)} wells")
    return master


def write_plate_files(master, components, n_plates, plate_pattern: str, root: Path) -> None:
    for k in range(1, n_plates + 1):
        sub = master[master["Plate"] == k][["Well"] + components].sort_values("Well")
        path = (root / plate_pattern.format(k=k)).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        sub.to_csv(path, index=False)
    # Generated files only: drop leftovers from an earlier, larger design so later stages (which glob
    # plate*.csv) never dispense plates that are no longer in the design.
    sample = (root / plate_pattern.format(k=1)).resolve()
    name_re = re.compile("^" + re.escape(Path(plate_pattern).name).replace(re.escape("{k}"), r"(\d+)") + "$")
    stale = [p for p in sample.parent.iterdir()
             if (m := name_re.match(p.name)) and int(m.group(1)) > n_plates]
    for p in stale:
        p.unlink()
    if stale:
        print(f"Removed {len(stale)} stale plate file(s) from an earlier design: {sorted(p.name for p in stale)}")
    print(f"Wrote plate1.csv .. plate{n_plates}.csv ({len(components)} components each)")


def write_plate_maps(
    master,
    controls,
    n_plates,
    seed: int,
    rows_reserved: list[str],
    plate_maps: Path,
) -> None:
    ctrl_set = set(controls)

    def short(cond, rep):
        tag = cond if cond in ctrl_set else cond.split("_")[-1]
        return f"{tag[:6]}.{rep}"

    label = {(int(r.Plate), r.Well): short(r.Condition_ID, int(r.Replicate))
             for r in master.itertuples()}
    cw = 9
    lines = [
        f"Plate layout — seed={seed}, {n_plates} plates, reserved row(s): {','.join(rows_reserved)}",
        "",
    ]
    for p in range(1, n_plates + 1):
        lines.append(f"=== Plate {p} ===")
        lines.append(" " * 3 + "".join(f"{c:>{cw}}" for c in COLS))
        for r in ROWS_ALL:
            cells = []
            for c in COLS:
                if r in rows_reserved:
                    cells.append(f"{'B*':>{cw}}")
                else:
                    cells.append(f"{label.get((p, f'{r}{c}'), '.'):>{cw}}")
            lines.append(f"{r}  " + "".join(cells))
        lines.append("")
    lines.append(
        "Legend: <id6>.r = condition (sample: number suffix; control: name) replicate r; "
        "B* = reserved; . = empty"
    )
    plate_maps.parent.mkdir(parents=True, exist_ok=True)
    plate_maps.write_text("\n".join(lines))
    print(f"Wrote {plate_maps.name}")


def run_stage1(profile: dict) -> int:
    """Execute Stage 1 from a loaded profile. Returns 0 on success."""
    layout = profile["layout"]
    seed = int(layout["seed"])
    replicates = int(layout["replicates"])
    rows_reserved = list(layout["rows_reserved"])
    rows_available = [r for r in ROWS_ALL if r not in rows_reserved]
    wells_per_plate = len(rows_available) * len(COLS)
    n_plates_cfg = layout.get("n_plates")

    design_path = profile["inputs"]["design"]
    stock_high = profile["inputs"]["stock_high"]
    stock_low = profile["inputs"]["stock_low"]
    master_csv = profile["outputs"]["design_assigned"]
    plate_maps = profile["outputs"]["plate_maps"]
    plate_pattern = profile["outputs"]["plate_pattern"]  # relative string
    root = profile["_root"]

    random.seed(seed)
    design, components, samples, controls = load_design(design_path)
    validate_components_in_stock(components, stock_high, stock_low)
    validate_dilution_feasible(design, components, stock_high, stock_low)
    groups = layout.get("plate_groups")
    plate_samples, plate_group = None, {}
    if groups:
        # Each group gets its own consecutive plates (group order = plate order); designs are shuffled
        # within their group and split evenly over the group's plates. Controls still go on every plate.
        by_group = group_samples(samples, list(groups))
        plate_samples = []
        for g in groups:
            n_g = decide_n_plates(len(by_group[g]), len(controls), replicates, wells_per_plate, None)
            members = by_group[g].copy()
            random.shuffle(members)
            first = len(plate_samples) + 1
            plate_samples += split_evenly(members, n_g)
            for k in range(first, len(plate_samples) + 1):
                plate_group[k] = g
            print(f"  plate group {g}: {len(members)} designs → plates {first}–{len(plate_samples)}")
        n_plates = len(plate_samples)
    else:
        n_plates = decide_n_plates(len(samples), len(controls), replicates, wells_per_plate, n_plates_cfg)

    records = assign(samples, controls, n_plates, replicates, rows_available, plate_samples)
    validate_layout(records, samples, controls, n_plates, replicates, rows_reserved)
    if groups:
        rec = pd.DataFrame(records)
        rec = rec[rec["Condition_ID"].isin(samples)]
        member = {s: g for g, ss in by_group.items() for s in ss}
        wrong = [(r.Condition_ID, int(r.Plate)) for r in rec.itertuples() if member[r.Condition_ID] != plate_group[int(r.Plate)]]
        assert not wrong, f"designs on a plate of another group: {wrong[:5]}"

    master = write_master(records, design, components, master_csv)
    write_plate_files(master, components, n_plates, plate_pattern, root)
    write_plate_maps(master, controls, n_plates, seed, rows_reserved, plate_maps)

    print("\nPer-plate usage:")
    for p in range(1, n_plates + 1):
        used = (master["Plate"] == p).sum()
        print(f"  Plate {p}: {used}/{wells_per_plate} wells "
              f"({wells_per_plate - used} empty; reserved rows {rows_reserved})")
    print("\nAll checks passed.")
    return 0


def main(profile_path: Path | None = None) -> int:
    path = profile_path or default_profile_path(ROOT)
    try:
        profile = load_profile(path, root=ROOT)
        return run_stage1(profile)
    except (ProfileError, ValueError, FileNotFoundError, KeyError, AssertionError) as e:
        print(f"\nERROR — design rejected (nothing written):\n{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
