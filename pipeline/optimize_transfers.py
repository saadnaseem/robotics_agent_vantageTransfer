"""
Reorder Hamilton Vantage pipetting instructions to maximize 8-channel column actions.

A "column action" = a run of consecutive rows in the sheet that share the same
Source_Plate + Source_column and Dest_Plate + Dest_column. Such a run is executed
by the Vantage as a single aspirate + single dispense (up to 8 rows per chunk,
one per channel). Per-channel volumes can differ — the 8-head supports that.

Source-row alignment: stock plates are 12-column reservoirs — every well in a
column holds the same stock (A1=B1=...=H1). The 8-channel head has one tip per row
(channel k at row k), so to aspirate a column with N channels the worklist must
list N *distinct* source rows, and each channel's source row must equal its
destination row (channel k aspirates source row k, dispenses dest row k). This
script therefore rewrites each plate-source well so its row matches the
destination row (keeping the source column), e.g. a transfer to dest F5 drawn from
source column 1 becomes source well F1. Reservoir/trough sources (water) are left
as-is. This is what makes the grouped actions executable as true multi-channel
column moves rather than slow single-channel ones; it changes only source-well
labels, never volumes, columns, or destinations.

Usage:
    python optimize_transfers.py <input.xlsx|input.csv> [output.xlsx]

Accepts the worklist as .xlsx or .csv (the transfer notebook writes .csv directly).
The volume column may be named 'Transfer_volume' or 'Transfer_Vol' (both are accepted).
Reservoir/trough sources without a plate-well address (e.g. 's_water' well 'none')
are tolerated — they're grouped by destination column instead of source column.

If output is omitted, writes to <input>_optimized.xlsx next to the input.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd


WELL_RE = re.compile(r"^\s*([A-Ha-h])\s*0*(\d{1,2})\s*$")


def parse_well(well: str) -> tuple[str, int]:
    """Parse 'A1', 'h12', 'B07' -> ('A', 1), ('H', 12), ('B', 7)."""
    m = WELL_RE.match(str(well))
    if not m:
        raise ValueError(f"Unrecognized well address: {well!r}")
    return m.group(1).upper(), int(m.group(2))


def parse_well_safe(well):
    """Like parse_well, but tolerant of non-plate sources.

    Reservoirs/troughs have no real well address (e.g. 's_water' well 'none' or
    blank). For those we return (None, 0) so the row can still be grouped/emitted
    instead of crashing the whole run.
    """
    try:
        return parse_well(well)
    except ValueError:
        return None, 0


def chunk_group(rows: list[dict]) -> list[list[dict]]:
    """
    Pack rows from one (src_plate, src_col, dst_plate, dst_col) group into
    chunks of <=8 with unique dest rows per chunk. A chunk = one Vantage action.
    Within a chunk, sort by dest row (A->H) for readability.
    """
    chunks: list[list[dict]] = []
    for r in rows:
        placed = False
        for c in chunks:
            if len(c) < 8 and r["_dst_row"] not in {x["_dst_row"] for x in c}:
                c.append(r)
                placed = True
                break
        if not placed:
            chunks.append([r])
    for c in chunks:
        c.sort(key=lambda x: x["_dst_row"])
    return chunks


def optimize(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    src_col, dst_col = df.columns[1], df.columns[3]
    src_plate_col, dst_plate_col = df.columns[0], df.columns[2]

    enriched: list[dict] = []
    for idx, row in df.iterrows():
        s_row, s_num = parse_well_safe(row[src_col])   # reservoir/trough sources tolerated
        d_row, d_num = parse_well(row[dst_col])          # destination must be a real well
        enriched.append({
            **row.to_dict(),
            "_orig_idx": idx,
            "_src_col_num": s_num,
            "_src_row": s_row if s_row is not None else "",
            "_dst_col_num": d_num,
            "_dst_row": d_row,
        })

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in enriched:
        key = (r[src_plate_col], r["_src_col_num"], r[dst_plate_col], r["_dst_col_num"])
        groups[key].append(r)

    # Order: per source reservoir, finish one destination plate (column 1 → 12) before the next plate.
    # (Single-plate files are unaffected; in combined files this avoids hopping between plates.)
    def _plate_num(name):
        m = re.search(r"(\d+)$", str(name))
        return int(m.group(1)) if m else 0
    ordered_keys = sorted(groups.keys(), key=lambda k: (str(k[0]), _plate_num(k[2]), str(k[2]), k[3], k[1]))

    out_rows: list[dict] = []
    n_actions = multi_actions = single_actions = 0
    for key in ordered_keys:
        for chunk in chunk_group(groups[key]):
            n_actions += 1
            if len(chunk) >= 2:
                multi_actions += 1
            else:
                single_actions += 1
            for r in chunk:
                # Align source row to dest row for PLATE sources (column reservoir);
                # leave reservoir/trough sources (empty _src_row) untouched.
                if r["_src_row"]:
                    r[src_col] = f"{r['_dst_row']}{r['_src_col_num']}"
                out_rows.append(r)

    # count actions in original order for comparison
    orig_actions = 0
    prev_key = None
    prev_dst_rows: set = set()
    for r in enriched:
        key = (r[src_plate_col], r["_src_col_num"], r[dst_plate_col], r["_dst_col_num"])
        if key != prev_key or r["_dst_row"] in prev_dst_rows or len(prev_dst_rows) >= 8:
            orig_actions += 1
            prev_key = key
            prev_dst_rows = {r["_dst_row"]}
        else:
            prev_dst_rows.add(r["_dst_row"])

    helper_cols = {"_orig_idx", "_src_col_num", "_src_row", "_dst_col_num", "_dst_row"}
    out_df = pd.DataFrame([{k: v for k, v in r.items() if k not in helper_cols} for r in out_rows])
    out_df = out_df[df.columns]

    stats = {
        "n_transfers": len(df),
        "original_actions": orig_actions,
        "optimized_actions": n_actions,
        "multi_channel_actions": multi_actions,
        "single_channel_actions": single_actions,
        "avg_channels_per_action": round(len(df) / n_actions, 2) if n_actions else 0,
        "speedup_x": round(orig_actions / n_actions, 2) if n_actions else float("inf"),
    }
    return out_df, stats


def optimize_file(in_path: Path, out_path: Path | None = None) -> int:
    """Optimize one worklist file. Returns 0 on success."""
    in_path = Path(in_path)
    out_path = Path(out_path) if out_path is not None else in_path.with_name(
        in_path.stem + "_optimized.xlsx"
    )

    if in_path.suffix.lower() in (".csv", ".tsv"):
        sep = "\t" if in_path.suffix.lower() == ".tsv" else ","
        sheets = {in_path.stem: pd.read_csv(in_path, sep=sep)}
    else:
        try:
            sheets = pd.read_excel(in_path, sheet_name=None)
        except (ValueError, KeyError):
            sheets = pd.read_excel(in_path, sheet_name=None, engine="calamine")

    fixed_cols = ["Source_Plate", "Source_Well", "Dest_Plate", "Dest_Well"]
    vol_aliases = {"transfer_volume", "transfer_vol", "transfervol", "volume"}

    def find_vol_col(columns):
        for c in columns:
            if str(c).strip().lower().replace(" ", "_") in vol_aliases:
                return c
        return None

    out_sheets: dict[str, pd.DataFrame] = {}
    optimized_any = False
    for name, df in sheets.items():
        vol_col = find_vol_col(df.columns)
        if all(c in df.columns for c in fixed_cols) and vol_col is not None:
            df = df[fixed_cols + [vol_col]].rename(columns={vol_col: "Transfer_volume"})
            expected = fixed_cols + ["Transfer_volume"]
            before = len(df)
            df = df.dropna(subset=expected, how="any")
            df = df[df["Source_Well"].astype(str).str.strip() != ""]
            df = df[df["Dest_Well"].astype(str).str.strip() != ""]
            df = df.reset_index(drop=True)
            dropped = before - len(df)
            out_df, stats = optimize(df)
            out_sheets[name] = out_df
            optimized_any = True
            print(f"Sheet '{name}': optimized (volume column: '{vol_col}')")
            if dropped:
                print(f"  Skipped {dropped} blank/incomplete row(s).")
            print(f"  Transfers:          {stats['n_transfers']}")
            print(f"  Actions (before):   {stats['original_actions']}")
            print(f"  Actions (after):    {stats['optimized_actions']}")
            print(f"    multi-channel:    {stats['multi_channel_actions']} (2-8 tips)")
            print(f"    single-channel:   {stats['single_channel_actions']} (1 tip)")
            print(f"  Avg tips/action:    {stats['avg_channels_per_action']}")
            print(f"  Speedup:            {stats['speedup_x']}x")
        else:
            out_sheets[name] = df
            print(f"Sheet '{name}': passed through unchanged ({len(df)} rows)")

    if not optimized_any:
        print(f"ERROR: no sheet had the required columns {fixed_cols} "
              f"plus a volume column (one of: {sorted(vol_aliases)})")
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        for name, df in out_sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)

    print(f"\nWrote: {out_path}")
    return 0


def run_stage3(profile: dict) -> int:
    """Optimize all destination-plate worklists named by the profile."""
    from run_all_plates import discover_plate_numbers

    layout_dir = profile["outputs"]["layout_directory"]
    plate_nums = discover_plate_numbers(layout_dir)
    root = profile["_root"]
    rc = 0
    for k in plate_nums:
        from profile import resolve_pattern
        in_path = resolve_pattern(profile, "worklist_pattern", k)
        out_path = resolve_pattern(profile, "optimized_pattern", k)
        if not in_path.exists():
            print(f"ERROR: missing worklist {in_path}", file=sys.stderr)
            rc = 1
            continue
        if optimize_file(in_path, out_path) != 0:
            rc = 1
    if rc == 0:
        write_combined(profile, plate_nums)
    return rc


COMBINED_NAME = "transfer_instructions_all_optimized"


def write_combined(profile: dict, plate_nums: list[int]) -> Path:
    """One worklist for the whole run: every plate's optimized transfers, plate 1 first, in optimized order.

    Each per-plate file names its destination 'dest_1'; here plate k becomes 'dest_k' so all destination
    plates are distinct in one file. Source plates are shared (one fill, no refill). Volumes are unchanged.
    """
    from profile import resolve_pattern
    parts = []
    for k in plate_nums:
        df = pd.read_excel(resolve_pattern(profile, "optimized_pattern", k))
        dest_col = df.columns[2]
        df[dest_col] = f"dest_{k}"
        parts.append(df)
    out = pd.concat(parts, ignore_index=True)
    path = profile["outputs"]["directory"] / f"{COMBINED_NAME}.csv"
    out.to_csv(path, index=False)
    out.to_excel(path.with_suffix(".xlsx"), index=False)
    print(f"Wrote {path.name} (+ .xlsx): {len(out)} transfers across {len(plate_nums)} destination plates "
          f"(dest_1 … dest_{max(plate_nums)})")
    if profile["params"].get("tip_ranges_uL"):
        write_tip_class_files(profile, out)
    return path


def tip_class_name(lo: float, hi: float) -> str:
    fmt = lambda v: f"{v:g}"  # noqa: E731
    return f"{COMBINED_NAME.replace('_optimized', '')}_{fmt(lo)}-{fmt(hi)}uL_optimized"


def write_tip_class_files(profile: dict, combined: pd.DataFrame) -> list[Path]:
    """One worklist per tip class (e.g. 0–50, 50–300, 300–1000 µL), each re-optimized on its own.

    A transfer belongs to class [lo, hi] when lo < volume <= hi (the first class also takes volume == lo).
    Re-optimizing groups each file into 8-channel actions: same source reservoir + source column and
    same destination plate + column, unique rows A–H, <= 8 tips (source well = destination well).
    """
    ranges = [tuple(map(float, r)) for r in profile["params"]["tip_ranges_uL"]]
    vol = combined.columns[4]
    v = combined[vol].astype(float)
    assigned = pd.Series(-1, index=combined.index)
    for i, (lo, hi) in enumerate(ranges):
        m = (v > lo) & (v <= hi) if i else (v >= lo) & (v <= hi)
        assigned[m & (assigned == -1)] = i
    if (assigned == -1).any():
        bad = v[assigned == -1]
        raise ValueError(f"{len(bad)} transfer(s) fall in no tip range {ranges}: e.g. {sorted(bad.unique())[:5]} µL")
    paths = []
    print("Tip-class worklists:")
    for i, (lo, hi) in enumerate(ranges):
        part = combined[assigned == i].reset_index(drop=True)
        name = tip_class_name(lo, hi)
        path = profile["outputs"]["directory"] / f"{name}.csv"
        if part.empty:
            part.to_csv(path, index=False)
            part.to_excel(path.with_suffix(".xlsx"), index=False)
            print(f"  {path.name}: 0 transfers")
            paths.append(path)
            continue
        opt, st = optimize(part)
        opt.to_csv(path, index=False)
        opt.to_excel(path.with_suffix(".xlsx"), index=False)
        max_tips = 8 - len(profile["layout"].get("rows_reserved", []))     # row B reserved → 7 wells per column
        sizes = list(_actions(opt))
        full = sum(1 for n in sizes if n == max_tips)
        print(f"  {path.name}: {len(opt)} transfers → {st['optimized_actions']} actions "
              f"({full} using all {max_tips} rows of a column, {st['single_channel_actions']} single-tip), "
              f"avg {st['avg_channels_per_action']} tips/action")
        paths.append(path)
    return paths


def _actions(df: pd.DataFrame):
    """Yield the tip count of each consecutive 8-channel action in an optimized worklist."""
    cur, rows = None, set()
    for _, r in df.iterrows():
        s_row, s_col = parse_well_safe(r.iloc[1])
        d_row, d_col = parse_well(r.iloc[3])
        key = (r.iloc[0], s_col, r.iloc[2], d_col)
        if key != cur or d_row in rows or len(rows) >= 8:
            if cur is not None:
                yield len(rows)
            cur, rows = key, set()
        rows.add(d_row)
    if cur is not None:
        yield len(rows)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    in_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    return optimize_file(in_path, out_path)


if __name__ == "__main__":
    sys.exit(main())
