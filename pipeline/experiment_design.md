# 96-Well Plate Layout — Media Design Screen

**Date:** 2026-04-23 (updated for DBTL3, 2026-06)
**Author:** Saad Naseem
**Experiment type:** Randomized multi-plate media design screen (4 biological replicates per condition)
**Platform:** 96-well plate, randomized layout (Hamilton Vantage–compatible worklist downstream)

> **Implementation:** `pipeline/build_design.py` reads `input/design.csv` (one row per condition:
> `Condition_ID` + component columns + `is_control`), auto-computes the plate count, and writes
> `input/design_assigned.csv`, `input/plate{k}.csv`, and `input/plate_maps.txt`.
> Run steps: `../README.md`.

---

## 1. Objective

Assign each sample condition (4 replicates on one plate) and each plate-level control
(4 replicates on **every** plate) to `Plate` / `Well` coordinates across as many 96-well
plates as needed, ready for liquid-handler worklist generation.

**DBTL3 (current `input/design.csv`):** 100 sample conditions + 1 control (`ctrl`)
→ 420 assigned wells across 5 plates (400 sample wells + 20 control wells).
(Earlier drafts of this doc described 69 samples + 2 controls → 4 plates.)

---

## 2. Input

| File | Role |
|---|---|
| `input/design.csv` | One row per condition: `Condition_ID`, component columns, `is_control` |
| `input/stock_high_S1.csv` | High stock concentrations (validated at Stage 1) |
| `input/stock_low_S1.csv` | Low stock concentrations (validated at Stage 1) |

- **Sample** (`is_control` = FALSE): `REPLICATES` (default 4) wells, all on the **same** plate.
- **Control** (`is_control` = TRUE): `REPLICATES` wells on **every** plate.

Component columns are free-form — any column that is not `Condition_ID` or `is_control`.
Every component must appear in at least one seed stock CSV before layout proceeds.

---

## 3. Constraints & Design Rules

| # | Rule | Implementation in `build_design.py` |
|---|---|---|
| 1 | 96-well plates, rows A–H, columns 1–12 | 8 × 12 grid |
| 2 | **Row B reserved** for calibration standards (added later, manually) | `ROWS_RESERVED = ["B"]` → 7 usable rows = **84 wells/plate** |
| 3 | All replicates of each sample on the **same plate** | Sample conditions split across plates first; reps stay together |
| 4 | Well positions **randomized** within each plate | `random.shuffle` on condition order and well pool (`SEED = 42`) |
| 5 | Plate-level controls on **every** plate | Controls appended to every plate's well list before shuffle |
| 6 | No duplicate `(Plate, Well)` | Checked in `validate()` |

> **Plate-level controls** (`ctrl_media`, `MP_succinate`) are cross-plate normalization anchors.
> Rule 3 (same-plate replicates) does **not** apply to controls. Within each plate, control
> replicates are numbered `1..REPLICATES`.

---

## 4. Plate Arithmetic

General formulas (DBTL3 numbers shown as an example):

| Quantity | Formula / DBTL3 example |
|---|---|
| Usable wells/plate | `(8 − reserved_rows) × 12` = **84** |
| Control wells/plate | `n_controls × REPLICATES` = 2 × 4 = **8** |
| Sample condition slots/plate | `(84 − control_wells) // REPLICATES` = **19** |
| Plates required | `ceil(n_samples / sample_slots_per_plate)` = **4** for 69 samples |
| Total assigned wells | `n_samples × REPLICATES + n_controls × REPLICATES × n_plates` = **308** |

Empty wells remain after assignment (28 in the DBTL3 example) for expansion, blanks, or
evaporation controls.

---

## 5. Randomization Strategy

Two independent shuffles per plate (`SEED` in `build_design.py`):

1. **Sample → plate:** all sample `Condition_ID`s shuffled, then split as evenly as possible
   across plates (`split_evenly`).
2. **Entry → well:** the plate's entries (sample reps + all control reps) and the 84-well pool
   are each shuffled independently, then zipped. Replicates of the same condition are **not**
   adjacent — they scatter across the plate to break row/column/edge effects.

Re-running with the same `SEED` and `design.csv` reproduces the identical layout.
Change `SEED` to regenerate a different randomization.

Config at the top of `build_design.py`: `SEED`, `REPLICATES`, `N_PLATES` (auto if `None`),
`ROWS_RESERVED`.

---

## 6. Row B — Calibration (downstream)

Row B (B1–B12) is left blank by `build_design.py`. Arsenazo III calibration standards over
the 0–20 µM Nd range are added manually before the assay. The media worklist generator never
assigns row B.

> With Arsenazo III's narrow dynamic range (~0.06 AU over 0–20 µM), on-plate calibration is
> essential — one standard curve per plate rather than a single plate-wide calibration.

---

## 7. Outputs (Stage 1)

| File | Description |
|---|---|
| `input/design_assigned.csv` | Master layout: `Condition_ID, Plate, Well, Replicate, <components>` |
| `input/plate{k}.csv` | Per-plate target table (`Well` + components) for `run_all_plates.py` |
| `input/plate_maps.txt` | Human-readable 8×12 grid per plate (row B marked `B*`, empty wells as `.`) |

---

## 8. Validation Checks (run by `build_design.py`)

- All rows have non-null `Plate` and `Well`
- Zero wells assigned to reserved rows (row B)
- Zero duplicate `(Plate, Well)` pairs
- Every sample: exactly `REPLICATES` wells on a single plate
- Every control: exactly `REPLICATES` wells on every plate
- Every design component present in `stock_high_S1.csv` or `stock_low_S1.csv`

End-to-end worklist validation: `python test_worklist.py` (after Stages 2–3).

---

## 9. Running

```bash
cd pipeline
python build_design.py
# expect: "All checks passed."
# writes: ../input/design_assigned.csv, plate*.csv, plate_maps.txt
```

No CLI args. Config is at the top of `build_design.py`.

---

## 10. Open design questions

1. **Edge-well policy** — no edge avoidance today (rows A/H, columns 1/12 can receive conditions).
   Reserve edges as evaporation controls if needed (`ROWS_AVAILABLE` mask in `build_design.py`).
2. **Blank wells** — empty wells after assignment can be filled with media blank, DI water, etc.
   if you want explicit controls rather than slack capacity.
