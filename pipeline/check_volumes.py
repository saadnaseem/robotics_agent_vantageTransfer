"""
check_volumes.py — per-well pipette volume audit + source-column depletion report.

Uses PARAMS from run_all_plates.py (well_volume, fixed_base_volume, source capacity).
Reads output/transfer_instructions_plate*.csv and output/stock_all_final.csv.

Run:  cd pipeline && python check_volumes.py
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

from run_all_plates import PARAMS

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parent / "output"

WELL_VOLUME = PARAMS["well_volume"]
FIXED_BASE = PARAMS["fixed_base_volume"]
PIPETTED = WELL_VOLUME - FIXED_BASE
SOURCE_USABLE = PARAMS["source_well_volume"] - PARAMS["dead_volume"]
MIN_TIP = PARAMS["min_transfer_volume"]
WATER_PLATE = PARAMS["water_source"]["plate"]


def col_of(well: str) -> int:
    return int(re.search(r"(\d+)", str(well)).group(1))


def load_worklists() -> pd.DataFrame:
    frames = []
    for path in sorted(OUTPUT.glob("transfer_instructions_plate*.csv")):
        if "_optimized" in path.stem:
            continue
        df = pd.read_csv(path)
        plate_num = int(re.search(r"plate(\d+)", path.stem).group(1))
        vol_col = next(
            c for c in df.columns
            if str(c).lower().replace(" ", "_") in ("transfer_vol", "transfer_volume", "volume")
        )
        df = df.rename(columns={vol_col: "Vol"})
        df["dest_plate_num"] = plate_num
        frames.append(df)
    if not frames:
        raise FileNotFoundError(f"No transfer_instructions_plate*.csv in {OUTPUT}")
    return pd.concat(frames, ignore_index=True)


def load_deck() -> dict[tuple[str, int], tuple[str, float, str]]:
    """(plate, col) -> (component, conc, tier)."""
    deck_path = OUTPUT / "stock_all_final.csv"
    if not deck_path.exists():
        raise FileNotFoundError(f"{deck_path} missing — run run_all_plates.py first")
    m = pd.read_csv(deck_path)
    m["col"] = m["Well"].apply(col_of)
    deck: dict[tuple[str, int], tuple[str, float, str]] = {}
    for _, r in m.iterrows():
        plate = str(r["Plate"])
        if is_water(plate):
            continue
        tier = "low" if (plate.startswith("low") or "_low_" in plate) else "high"
        deck[(plate, int(r["col"]))] = (r["Component"], float(r["Concentration"]), tier)
    return deck


def is_water(plate) -> bool:
    return str(plate) == WATER_PLATE or bool(re.fullmatch(r"S\d+_water", str(plate)))


def src_key(plate, well, deck) -> tuple[str, int]:
    """(plate, col) used for depletion; a single-component reservoir counts as ONE source."""
    plate, col = str(plate), col_of(well)
    if (plate, col) in deck:
        return plate, col
    cols = {c for (p, c) in deck if p == plate}
    return (plate, next(iter(cols))) if len(cols) == 1 else (plate, col)


def source_info(plate: str, well: str, deck: dict) -> tuple[str, float, str] | None:
    if is_water(plate):
        return None
    entry = deck.get((str(plate), col_of(well)))
    if entry is None:                               # single-component reservoir: any position is the same
        one = {v for (p, _), v in deck.items() if p == str(plate)}
        entry = next(iter(one)) if len(one) == 1 else None
    if entry is None:
        return ("?", float("nan"), "?")
    return entry


def main() -> int:
    wl = load_worklists()
    deck = load_deck()

    # Seed high/low concentrations for fallback analysis
    high_conc: dict[str, float] = {}
    low_conc: dict[str, float] = {}
    for (plate, _col), (comp, conc, tier) in deck.items():
        if tier == "high" and comp not in high_conc:
            high_conc[comp] = conc
        if tier == "low" and comp not in low_conc:
            low_conc[comp] = conc

    print("=" * 72)
    print("VOLUME AUDIT")
    print(f"  well_volume={WELL_VOLUME} µL  fixed_base={FIXED_BASE} µL  "
          f"pipette budget={PIPETTED} µL")
    print(f"  source usable/column={SOURCE_USABLE} µL  min_transfer={MIN_TIP} µL")
    print("=" * 72)

    # --- Destination well volumes ---
    dest_rows = []
    source_usage: dict[tuple[str, int], float] = defaultdict(float)
    source_meta: dict[tuple[str, int], tuple[str, float, str]] = {}

    for _, r in wl.iterrows():
        well = r["Dest_Well"]
        vol = float(r["Vol"])
        dest_rows.append({
            "plate": r["dest_plate_num"],
            "well": well,
            "vol": vol,
        })
        info = source_info(r["Source_Plate"], r["Source_Well"], deck)
        if info is None:
            continue
        comp, conc, tier = info
        key = src_key(r["Source_Plate"], r["Source_Well"], deck)
        source_usage[key] += vol
        source_meta[key] = (comp, conc, tier)

    dest_df = pd.DataFrame(dest_rows)
    well_vol = dest_df.groupby(["plate", "well"])["vol"].sum().reset_index()
    well_vol["over_by"] = well_vol["vol"] - PIPETTED
    well_vol["status"] = well_vol["over_by"].apply(
        lambda x: "OVER" if x > 0.5 else ("OK" if abs(x) <= 0.5 else "UNDER")
    )

    print("\n--- DESTINATION WELLS EXCEEDING PIPETTE BUDGET ---")
    over = well_vol[well_vol["status"] == "OVER"].sort_values("over_by", ascending=False)
    if over.empty:
        print(f"  None — all wells within {PIPETTED} µL (±0.5 µL)")
    else:
        print(f"  {len(over)} well(s) over budget:\n")
        print(f"  {'Plate':>5}  {'Well':>4}  {'Pipetted':>10}  {'Budget':>8}  {'Over by':>8}")
        for _, r in over.iterrows():
            print(f"  {int(r.plate):>5}  {r.well:>4}  {r.vol:>10.2f}  {PIPETTED:>8.0f}  {r.over_by:>+8.2f}")

    ok_n = (well_vol["status"] == "OK").sum()
    print(f"\n  Summary: {ok_n}/{len(well_vol)} wells at budget, "
          f"{len(over)} over, "
          f"{len(well_vol) - ok_n - len(over)} under")

    # Low-stock fallback summary (volume drawn from low tier by component)
    print("\n--- SOURCE COLUMNS — cumulative usage (all destination plates) ---")
    src_rows = []
    for (plate, col), used in sorted(source_usage.items(), key=lambda x: -x[1]):
        comp, conc, tier = source_meta.get((plate, col), ("?", float("nan"), "?"))
        pct = 100.0 * used / SOURCE_USABLE
        src_rows.append({
            "plate": plate, "col": col, "component": comp, "tier": tier,
            "stock_conc": conc, "used_uL": round(used, 1),
            "margin_uL": round(SOURCE_USABLE - used, 1),
            "pct": round(pct, 1),
            "over": used > SOURCE_USABLE,
        })
    src_df = pd.DataFrame(src_rows)

    over_src = src_df[src_df["over"]]
    hot = src_df[src_df["pct"] >= 90].head(15)
    print(f"\n  Top source columns by volume drawn:")
    print(f"  {'Source':>12}  {'Col':>3}  {'Component':<18}  {'Conc':>8}  "
          f"{'Used':>10}  {'Margin':>8}  {'%cap':>6}")
    for _, r in hot.iterrows():
        flag = " OVER!" if r.over else (" !" if r.pct >= 95 else "")
        print(f"  {r.plate:>12}  {int(r.col):>3}  {r.component:<18}  {r.stock_conc:>8g}  "
              f"{r.used_uL:>10.0f}  {r.margin_uL:>8.0f}  {r.pct:>5.1f}%{flag}")

    if not over_src.empty:
        print(f"\n  *** {len(over_src)} source column(s) OVER {SOURCE_USABLE} µL capacity ***")
    else:
        print(f"\n  No source column exceeds {SOURCE_USABLE} µL (assumes refill between plate runs)")

    # Per-plate source hot columns (single plate depletion)
    print("\n--- SOURCE COLUMNS — per destination plate (single-run depletion) ---")
    worst_single_plate = 0.0
    for plate_num in sorted(wl["dest_plate_num"].unique()):
        sub = wl[wl["dest_plate_num"] == plate_num]
        usage: dict[tuple[str, int], float] = defaultdict(float)
        meta: dict[tuple[str, int], tuple[str, float]] = {}
        for _, r in sub.iterrows():
            if is_water(r["Source_Plate"]):
                continue
            info = source_info(r["Source_Plate"], r["Source_Well"], deck)
            if info is None:
                continue
            key = src_key(r["Source_Plate"], r["Source_Well"], deck)
            usage[key] += float(r["Vol"])
            meta[key] = (info[0], info[2])
        if not usage:
            continue
        worst_single_plate = max(worst_single_plate, max(usage.values()))
        top = sorted(usage.items(), key=lambda x: -x[1])[:3]
        parts = []
        for (sp, col), u in top:
            comp, tier = meta[(sp, col)]
            pct = 100 * u / SOURCE_USABLE
            parts.append(f"{sp}:col{col}({comp},{tier})={u:.0f}µL({pct:.0f}%)")
        print(f"  Plate {plate_num}: {', '.join(parts)}")

    # Low-stock fallback summary
    print("\n--- LOW-STOCK FALLBACK (dilute stock → large pipette volume) ---")
    fb_rows = []
    for comp in sorted(high_conc.keys()):
        hc = high_conc[comp]
        lc = low_conc.get(comp)
        if lc is None:
            continue
        thresh = MIN_TIP * hc / WELL_VOLUME
        low_vol = src_df[(src_df.component == comp) & (src_df.tier == "low")]["used_uL"].sum()
        high_vol = src_df[(src_df.component == comp) & (src_df.tier == "high")]["used_uL"].sum()
        if low_vol > 0:
            fb_rows.append({
                "component": comp, "high_conc": hc, "low_conc": lc,
                "vol_ratio": round(hc / lc, 1),
                "fallback_thresh": round(thresh, 4),
                "low_tier_uL": low_vol, "high_tier_uL": high_vol,
            })
    if fb_rows:
        fb_df = pd.DataFrame(fb_rows).sort_values("low_tier_uL", ascending=False)
        print(f"  {'Component':<18} {'High':>8} {'Low':>8} {'Ratio':>6}  "
              f"{'Low-tier µL':>12}  {'Threshold':>10}")
        for _, r in fb_df.iterrows():
            print(f"  {r.component:<18} {r.high_conc:>8g} {r.low_conc:>8g} {r.vol_ratio:>5.1f}x  "
                  f"{r.low_tier_uL:>12.0f}  target≥{r.fallback_thresh:.4f}")
        top_fb = fb_df.iloc[0]
        print(f"\n  Primary volume driver: {top_fb.component} "
              f"(high={top_fb.high_conc}, low={top_fb.low_conc}, {top_fb.vol_ratio}x multiplier)")
    else:
        print("  No low-tier stock used.")

    # Recommendations
    print("\n" + "=" * 72)
    print("RECOMMENDATIONS")
    print("=" * 72)
    recs = []
    if not over.empty:
        recs.append(
            f"1. DESTINATION OVERFLOW ({len(over)} wells > {PIPETTED} µL): "
            "Caused mainly by low-stock fallback when high stock needs < "
            f"{MIN_TIP} µL. Fix mgso4 first (add intermediate stock ~0.3–0.5 mM, "
            "or lower high stock conc, or allow sub-min high transfers)."
        )
        dense = over[over.over_by < 50]
        if len(dense):
            recs.append(
                f"2. DENSE RECIPES ({len(dense)} wells, +<{50} µL): component sum exceeds "
                f"budget even with high stock — raise well_volume in the profile (params) "
                f"(currently {WELL_VOLUME}) or reduce target concentrations."
            )
    if not over_src.empty:
        recs.append(
            f"3. INFO — VOLUME TO PREPARE: {len(over_src)} column(s) need more than one fill "
            f"({SOURCE_USABLE} µL usable) across ALL plates — the engine assumes you refill stock "
            "columns between plate runs; prepare enough stock for the whole experiment."
        )
    elif not hot.empty and hot.iloc[0]["pct"] >= 95:
        r0 = hot.iloc[0]
        recs.append(
            f"3. SOURCE NEAR LIMIT: {r0.plate} col {int(r0.col)} ({r0.component}) "
            f"at {r0.pct:.0f}% per plate — add duplicate seed column or refill between runs."
        )
    if not recs:
        recs.append("All volumes within budget. No action needed.")
    for r in recs:
        print(f"  {r}")

    print()
    # Exit 1 only for real per-plate problems: wells over the pipetting budget, or one plate needing
    # more than a column holds. Cross-plate totals are informational (columns are refilled between plates).
    per_plate_over = worst_single_plate > SOURCE_USABLE
    return 1 if (not over.empty or per_plate_over) else 0


if __name__ == "__main__":
    sys.exit(main())
