"""
test_worklist.py — extensive end-to-end validation of the generated worklists.

For every plate it independently RECONSTRUCTS the chemistry from the worklist and
checks it against the design targets, with full awareness of:
  - the high (high_S1, high_S2, …) and low (low_S1, low_S2, …) source-plate chains,
  - which source COLUMN on which physical plate holds which component/concentration,
  - destination wells and plates,
  - the optimizer's source-row relabeling.

Checks (per plate, original AND optimized worklists):
  1. Source integrity   — every (plate,col) maps to one component; only known stock plates / water appear.
  2. Dilution feasible   — every transfer draws from a stock MORE concentrated than the well target.
  3. Volume conservation — pipetted volume per well == well_volume - fixed_base_volume.
  4. Back-calculation    — achieved conc = Σ(vol·stock_conc)/well_volume matches the target conc (<=1%).
  5. Zero-target wells    — components with target 0 receive no transfer.
  6. Relabel invariance  — optimized vs original identical per (dest well, source plate, source COLUMN): volumes unchanged.
  7. Column-move legality — in optimized, every plate-source row has source row == dest row;
                            each action has unique dest rows, <=8 channels, one source column.
  8. Layout sanity       — sample reps share a plate (n=4); controls 4x on every plate; row B empty.

Run:  cd pipeline && python test_worklist.py
Exit code 0 = all pass.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from run_all_plates import PARAMS

HERE = Path(__file__).resolve().parent
INPUT = HERE.parent / "input"
OUTPUT = HERE.parent / "output"

MIN_TIP = PARAMS["min_transfer_volume"]
WELL_VOLUME = PARAMS["well_volume"]
FIXED_BASE = PARAMS["fixed_base_volume"]
PIPETTED = WELL_VOLUME - FIXED_BASE            # volume the robot actually dispenses per well
HIGH_PLATE = PARAMS["high_plate_name"]         # high_S1
LOW_PLATE = PARAMS["low_plate_name"]           # low_S1
WATER_PLATE = PARAMS["water_source"]["plate"]  # s_water
META = {"Condition_ID", "Plate", "Well", "Replicate"}

VOL_TOL = 0.5      # uL, rounding from 2-decimal splits
RTOL = 0.01        # 1% relative on concentrations (matches engine back-calc)
ATOL = 1e-6

results: list[tuple[str, bool, str]] = []


def load_flags() -> pd.DataFrame:
    """output/flags.csv written by run_all_plates.py (excluded wells, sub-min transfers, stock switches)."""
    path = OUTPUT / "flags.csv"
    if not path.exists():
        check("flags.csv exists (rerun run_all_plates.py)", False, str(path))
        return pd.DataFrame(columns=["plate", "well", "type", "component", "volume_uL", "detail"])
    df = pd.read_csv(path)
    df["plate"] = pd.to_numeric(df["plate"], errors="coerce")
    return df


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))


def col_of(well) -> int:
    return int(re.search(r"(\d+)", str(well)).group(1))


def row_of(well):
    m = re.match(r"\s*([A-Ha-h])", str(well))
    return m.group(1).upper() if m else None


def load_worklist(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path) if path.suffix.lower() in (".xlsx", ".xls") else pd.read_csv(path)
    vcol = next(c for c in df.columns if str(c).lower().replace(" ", "_") in
                ("transfer_volume", "transfer_vol", "transfervol", "volume"))
    df = df.rename(columns={vcol: "Vol"}).dropna(subset=["Source_Plate", "Source_Well",
                                                         "Dest_Well", "Vol"])
    return df.reset_index(drop=True)


def load_deck():
    """Combined final deck -> {(plate, col): (component, conc)}; assert 1 component/col.

    Reads stock_all_final.csv (one row per physical-plate well, with a Plate column),
    so high_S1 / high_S2 / low_S1 / … never collide.
    """
    m = pd.read_csv(OUTPUT / "stock_all_final.csv")
    m = m[~m["Plate"].astype(str).map(is_water)]
    m["col"] = m["Well"].apply(col_of)
    deck = {}
    for (plate, c), g in m.groupby(["Plate", "col"]):
        comps = g["Component"].unique()
        check(f"deck {plate} col {c} holds one component", len(comps) == 1, f"got {list(comps)}")
        deck[(str(plate), int(c))] = (g["Component"].iloc[0], float(g["Concentration"].iloc[0]))
    return deck, set(m["Plate"].astype(str))


def is_water(plate) -> bool:
    """Logical water source (s_water) or a physical water reservoir (S<id>_water)."""
    return str(plate) == WATER_PLATE or bool(re.fullmatch(r"S\d+_water", str(plate)))


def source_lookup(plate, well, deck):
    """Return (component, conc) for a worklist source, or None for water.

    A single-component reservoir plate (reservoir_per_stock) is the same liquid at every position,
    so any well of it resolves to that component."""
    if is_water(plate):
        return None
    hit = deck.get((str(plate), col_of(well)))
    if hit is None:
        one = {v for (p, _), v in deck.items() if p == str(plate)}
        if len(one) == 1:
            hit = next(iter(one))
    return hit or ("__UNKNOWN__", None)


# --------------------------------------------------------------------------- #
# Layout sanity (design_assigned)
# --------------------------------------------------------------------------- #
def _profile_plate_groups():
    try:
        from profile import default_profile_path, load_profile
        return load_profile(default_profile_path(HERE.parent), root=HERE.parent)["layout"].get("plate_groups")
    except Exception:  # noqa: BLE001
        return None


PLATE_GROUPS = _profile_plate_groups()     # run_harness.run_validate overrides this with the active profile's


def check_layout():
    design = pd.read_csv(INPUT / "design.csv")
    design.columns = [c.strip() for c in design.columns]
    controls = set(design.loc[design["is_control"].astype(str).str.lower()
                              .isin(["true", "1", "yes", "y"]), "Condition_ID"])
    master = pd.read_csv(INPUT / "design_assigned.csv")
    n_plates = master["Plate"].nunique()

    samp = master[~master["Condition_ID"].isin(controls)]
    check("samples: all 4 reps on one plate",
          (samp.groupby("Condition_ID")["Plate"].nunique() == 1).all())
    check("samples: exactly 4 reps each",
          (samp.groupby("Condition_ID").size() == 4).all())
    for ctrl in controls:
        pp = master[master["Condition_ID"] == ctrl].groupby("Plate").size()
        check(f"control {ctrl}: 4x on every plate",
              len(pp) == n_plates and (pp == 4).all(), f"{pp.to_dict()}")
    check("row B empty (no dest well in row B)",
          (~master["Well"].astype(str).str.upper().str.startswith("B")).all())
    check("no duplicate (Plate,Well)", not master.duplicated(["Plate", "Well"]).any())
    groups = PLATE_GROUPS
    if groups:
        def grp(cid):
            hits = [g for g in groups if cid == g or cid.startswith(g)]
            return max(hits, key=len) if hits else None
        g = samp.assign(G=samp["Condition_ID"].astype(str).map(grp))
        per_plate = g.groupby("Plate")["G"].nunique()
        check(f"plate groups {groups}: each plate holds one group", (per_plate == 1).all(), f"{per_plate.to_dict()}")
        first = g.groupby("G")["Plate"].min().reindex(groups)
        check("plate groups occupy plates in the declared order", first.is_monotonic_increasing, f"{first.to_dict()}")
    return master, controls, n_plates


# --------------------------------------------------------------------------- #
# Per-plate chemistry checks (back-calculation)
# --------------------------------------------------------------------------- #
def check_plate(k, master, deck, deck_plates, flags):
    tgt = master[master["Plate"] == k].set_index("Well")
    comps = [c for c in master.columns if c not in META]
    pf = flags[flags["plate"] == k]
    excluded = set(pf.loc[pf["type"] == "excluded_well", "well"])
    overfilled = set(pf.loc[pf["type"] == "overfilled_well", "well"])
    sub_min = {(r.well, r.component) for r in pf[pf["type"] == "sub_min_transfer"].itertuples()}

    wl = load_worklist(OUTPUT / f"transfer_instructions_plate{k}.csv")

    # only known stock plates / water appear
    bad = {p for p in set(wl["Source_Plate"].astype(str)) - deck_plates if not is_water(p)}
    check(f"p{k}: only known stock plates / water as sources", not bad, f"unexpected {bad}")

    achieved = defaultdict(lambda: defaultdict(float))   # well -> comp -> substance (vol*conc)
    pipetted = defaultdict(float)                          # well -> total vol
    feas_bad = []
    for _, r in wl.iterrows():
        well, vol = r["Dest_Well"], float(r["Vol"])
        pipetted[well] += vol
        info = source_lookup(r["Source_Plate"], r["Source_Well"], deck)
        if info is None:
            continue  # water
        comp, conc = info
        if conc is None:
            check(f"p{k}: source resolvable {r['Source_Plate']}:{r['Source_Well']}", False, comp)
            continue
        achieved[well][comp] += vol * conc
        # dilution feasibility: stock must be stronger than the target it serves
        t = float(tgt.loc[well, comp]) if well in tgt.index else 0.0
        if not (conc > t):
            feas_bad.append((well, comp, conc, t))
    check(f"p{k}: every transfer dilutes (stock_conc > target)", not feas_bad,
          f"{feas_bad[:3]}")

    # flagged items must be consistent with what is actually in the worklist
    check(f"p{k}: excluded wells receive no transfers", not (excluded & set(pipetted)),
          f"{sorted(excluded & set(pipetted))[:3]}")
    hard_min = PARAMS["hard_min_transfer_volume"]
    unflagged_small, below_hard = [], []
    for _, r in wl.iterrows():
        info = source_lookup(r["Source_Plate"], r["Source_Well"], deck)
        vol = float(r["Vol"])
        if info is None:                      # water top-up: flagged when < min, no hard-floor rule (residual)
            if vol < MIN_TIP - 1e-9 and (r["Dest_Well"], "Water") not in sub_min:
                unflagged_small.append((r["Dest_Well"], "Water", vol))
            continue
        if info[1] is None:
            continue
        if vol < hard_min - 1e-9:
            below_hard.append((r["Dest_Well"], info[0], vol))
        if vol < MIN_TIP - 1e-9 and (r["Dest_Well"], info[0]) not in sub_min:
            unflagged_small.append((r["Dest_Well"], info[0], vol))
    check(f"p{k}: no transfer below hard minimum ({hard_min:g} uL)", not below_hard, f"{below_hard[:3]}")
    check(f"p{k}: every sub-minimum transfer (<{MIN_TIP:g} uL) is flagged", not unflagged_small,
          f"{unflagged_small[:3]}")
    if not PARAMS["allow_sub_min_transfers"]:
        real = sorted(x for x in sub_min if x[1] != "Water")      # residual water below min is not a choice
        check(f"p{k}: sub-minimum transfers are disallowed by config", not real, f"{real[:3]}")

    # volume conservation
    max_over = PIPETTED * (1 + float(PARAMS.get("max_overfill_pct", 0.0)) / 100)
    vbad = {w: round(v, 3) for w, v in pipetted.items()
            if (abs(v - PIPETTED) > VOL_TOL if w not in overfilled else not (PIPETTED - VOL_TOL < v <= max_over + VOL_TOL))}
    check(f"p{k}: only approved conditions are overfilled", overfilled <= set(
        master[(master["Plate"] == k) & master["Condition_ID"].astype(str).isin(
            set(map(str, PARAMS.get("overfill_conditions") or [])))]["Well"]), f"{sorted(overfilled)[:3]}")
    check(f"p{k}: pipetted/well == {PIPETTED} uL (well_volume-fixed_base)", not vbad,
          f"{dict(list(vbad.items())[:3])}")

    # back-calculation of concentrations + zero-target wells
    conc_bad, zero_bad, dropped = [], [], []
    for well in tgt.index:
        if well in excluded:
            continue
        for comp in comps:
            target = float(tgt.loc[well, comp]) if pd.notna(tgt.loc[well, comp]) else 0.0
            got = achieved[well].get(comp, 0.0) / WELL_VOLUME
            if target <= ATOL:
                if got > 1e-6:
                    zero_bad.append((well, comp, round(got, 6)))
            elif got == 0.0:
                dropped.append((well, comp, target))
            elif not np.isclose(got, target, rtol=RTOL, atol=ATOL):
                conc_bad.append((well, comp, round(got, 6), round(target, 6)))
    check(f"p{k}: back-calculated conc matches target (<=1%)", not conc_bad,
          f"{conc_bad[:3]}")
    check(f"p{k}: zero-target components get no transfer", not zero_bad,
          f"{zero_bad[:3]}")
    check(f"p{k}: no non-zero target was dropped", not dropped, f"{dropped[:3]}")

    return wl


# --------------------------------------------------------------------------- #
# Optimized-worklist checks (relabel invariance + column-move legality)
# --------------------------------------------------------------------------- #
def grouped_volumes(df):
    """(dest_plate, dest_well, source_plate, source_col) -> sorted tuple of volumes."""
    g = defaultdict(list)
    for _, r in df.iterrows():
        sp = str(r["Source_Plate"])
        scol = "water" if is_water(sp) else col_of(r["Source_Well"])
        g[(str(r["Dest_Plate"]), str(r["Dest_Well"]), sp, scol)].append(round(float(r["Vol"]), 4))
    return {key: tuple(sorted(v)) for key, v in g.items()}


def check_optimized(k, orig):
    opt = load_worklist(OUTPUT / f"transfer_instructions_plate{k}_optimized.xlsx")

    check(f"p{k}: optimized row count == original", len(opt) == len(orig),
          f"{len(opt)} vs {len(orig)}")
    check(f"p{k}: optimized total volume == original",
          np.isclose(opt["Vol"].sum(), orig["Vol"].sum(), atol=1e-3),
          f"{opt['Vol'].sum():.3f} vs {orig['Vol'].sum():.3f}")

    # 6. relabel invariance: same volumes per (dest well, source plate, source COLUMN)
    check(f"p{k}: optimized preserves volumes per (well, source column)",
          grouped_volumes(orig) == grouped_volumes(opt),
          "grouping mismatch — relabel changed more than source row")

    # 7. column-move legality: plate sources have source row == dest row
    row_bad = []
    for _, r in opt.iterrows():
        if is_water(r["Source_Plate"]):
            continue
        if row_of(r["Source_Well"]) != row_of(r["Dest_Well"]):
            row_bad.append((r["Source_Well"], r["Dest_Well"]))
    check(f"p{k}: optimized plate-source row == dest row (channel aligned)", not row_bad,
          f"{row_bad[:3]}")

    # each contiguous action: one (src plate, src col, dst plate, dst col), unique dest rows <=8
    act_bad = []
    cur, rows_seen = None, set()
    for _, r in opt.iterrows():
        sp = str(r["Source_Plate"])
        scol = "water" if is_water(sp) else col_of(r["Source_Well"])
        keyt = (sp, scol, str(r["Dest_Plate"]), col_of(r["Dest_Well"]))
        dr = row_of(r["Dest_Well"])
        if keyt != cur:
            cur, rows_seen = keyt, set()
        if dr in rows_seen or len(rows_seen) >= 8:
            act_bad.append((keyt, dr))
        rows_seen.add(dr)
    check(f"p{k}: optimized actions have unique dest rows, <=8 channels", not act_bad,
          f"{act_bad[:3]}")


def check_combined(n_plates: int) -> None:
    """The combined worklist must be exactly the per-plate optimized files, with dest_1 → dest_k."""
    path = OUTPUT / "transfer_instructions_all_optimized.csv"
    if not path.exists():
        check("combined worklist exists (transfer_instructions_all_optimized.csv)", False, str(path))
        return
    comb = pd.read_csv(path)
    parts = []
    for k in range(1, n_plates + 1):
        df = load_worklist(OUTPUT / f"transfer_instructions_plate{k}_optimized.xlsx")
        df["Dest_Plate"] = f"dest_{k}"
        parts.append(df)
    exp = pd.concat(parts, ignore_index=True)
    got = comb.rename(columns={comb.columns[4]: "Vol"})
    cols = ["Source_Plate", "Source_Well", "Dest_Plate", "Dest_Well"]
    same = (len(got) == len(exp) and (got[cols].astype(str).values == exp[cols].astype(str).values).all()
            and np.allclose(got["Vol"].to_numpy(float), exp["Vol"].to_numpy(float)))
    check("combined worklist == plate files in order (dest_1 → dest_k), volumes unchanged", same,
          f"{len(got)} vs {len(exp)} rows")
    check("combined worklist: destination plates are dest_1 … dest_N",
          sorted(comb["Dest_Plate"].unique()) == sorted(f"dest_{k}" for k in range(1, n_plates + 1)))

    # tip-class files: together exactly the combined file; each row in its range; legal 8-channel actions
    ranges = [tuple(map(float, r)) for r in (PARAMS.get("tip_ranges_uL") or [])]
    if not ranges:
        return
    key = lambda d: sorted(map(tuple, d[cols + ["Vol"]].astype(str).values.tolist()))  # noqa: E731
    pieces = []
    for i, (lo, hi) in enumerate(ranges):
        f = OUTPUT / f"transfer_instructions_all_{lo:g}-{hi:g}uL_optimized.csv"
        if not f.exists():
            check(f"tip-class file {f.name} exists", False)
            return
        d = pd.read_csv(f)
        d = d.rename(columns={d.columns[4]: "Vol"})
        v = d["Vol"].astype(float)
        inside = ((v > lo) | ((v >= lo) & (i == 0))) & (v <= hi)
        check(f"{f.name}: every volume in ({lo:g}, {hi:g}] µL", inside.all(), f"{sorted(v[~inside])[:3]}")
        bad_rows = [(r.Source_Well, r.Dest_Well) for r in d.itertuples()
                    if not is_water(r.Source_Plate) and row_of(r.Source_Well) != row_of(r.Dest_Well)]
        check(f"{f.name}: source row == dest row (channel aligned)", not bad_rows, f"{bad_rows[:3]}")
        act_bad, cur, seen = [], None, set()
        for r in d.itertuples():
            k = (str(r.Source_Plate), "water" if is_water(r.Source_Plate) else col_of(r.Source_Well),
                 str(r.Dest_Plate), col_of(r.Dest_Well))
            if k != cur:
                cur, seen = k, set()
            if row_of(r.Dest_Well) in seen or len(seen) >= 8:
                act_bad.append((k, r.Dest_Well))
            seen.add(row_of(r.Dest_Well))
        check(f"{f.name}: actions = one source + one dest column, unique rows, <=8 tips", not act_bad, f"{act_bad[:3]}")
        pieces.append(d)
    union = pd.concat(pieces, ignore_index=True)
    check("tip-class files together == combined worklist (no transfer lost or duplicated)",
          len(union) == len(got) and key(union) == key(got.rename(columns={})), f"{len(union)} vs {len(got)}")


def main() -> int:
    results.clear()                      # one report per call (main() may run several times in one process)
    master, controls, n_plates = check_layout()
    deck, deck_plates = load_deck()
    print(f"Config: well_volume={WELL_VOLUME}, fixed_base={FIXED_BASE}, "
          f"pipetted/well={PIPETTED} uL | plates={n_plates} | controls={sorted(controls)} | "
          f"stock plates={sorted(deck_plates)}\n")
    flags = load_flags()
    # The worklists on disk must be exactly the plates of the CURRENT design (no leftovers from an earlier one).
    wanted = set(range(1, n_plates + 1))
    for label, pattern, strip in (("worklist", "transfer_instructions_plate*.csv", ".csv"),
                                  ("optimized", "transfer_instructions_plate*_optimized.xlsx", "_optimized.xlsx")):
        found = {int(m.group(1)) for f in OUTPUT.glob(pattern)
                 if (m := re.fullmatch(r"transfer_instructions_plate(\d+)" + re.escape(strip), f.name))}
        check(f"{label} files == design plates {sorted(wanted)}", found == wanted,
              f"extra={sorted(found - wanted)} missing={sorted(wanted - found)}")
    n_ex = int((flags["type"] == "excluded_well").sum())
    n_sub = int((flags["type"] == "sub_min_transfer").sum())
    if n_ex or n_sub:
        print(f"NOTE: flagged by the engine — {n_ex} excluded well(s), {n_sub} sub-minimum transfer(s) "
              f"(checked for consistency below; they are NOT hidden failures).\n")
    for k in range(1, n_plates + 1):
        orig = check_plate(k, master, deck, deck_plates, flags)
        check_optimized(k, orig)

    check_combined(n_plates)

    npass = sum(1 for _, ok, _ in results if ok)
    fails = [(n, d) for n, ok, d in results if not ok]
    for name, ok, detail in results:
        if not ok:
            print(f"  FAIL  {name}  -> {detail}")
    print(f"\n{npass}/{len(results)} checks passed.")
    if fails:
        print(f"{len(fails)} FAILED.")
        return 1
    print("ALL CHECKS PASSED ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
