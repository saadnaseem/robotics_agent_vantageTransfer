# Assumptions built into the code

These assumptions are true of the code today. Some are parameters you can change in the profile; others need a code change.
The **Where** column says which. Items marked **open** are listed in `experiment.yaml › open_questions`.

## Plates and robot

| Assumption | Where | Change by |
|---|---|---|
| Destination plates are 96-well, rows A–H × columns 1–12 | `build_design.py` (`ROWS_ALL`, `COLS`); `wells_per_plate: 96` | code. `plate_format` exists in params, but the layout grid is hard-coded. |
| Robot is a Hamilton Vantage with an **8-channel** head; channel k sits over row k | `optimize_transfers.py` | code (another head layout means a new optimizer) |
| One tip moves at most `max_tip_volume` (1000 µL); larger transfers are split into equal cycles | `media_transfer.py` | profile `max_tip_volume` |
| Tip classes are 0–50, 50–300 and 300–1000 µL; each is a separate robot run | profile `tip_ranges_uL` | profile |
| Smallest accurate transfer is 10 µL. Below that, down to 1 µL, is allowed but flagged. | `min_transfer_volume`, `hard_min_transfer_volume`, `allow_sub_min_transfers` | profile. **Open (OQ-10):** confirm 1 µL against the Vantage liquid class. |
| Every per-plate worklist names its destination `dest_1`; the operator loads physical plate k for file k | `media_transfer.assign_dest_plates` | code |
| Deck labware names in the Vantage method match the worklist's `Source_Plate` names (`S1_high_Phosphates` … `S13_water`) | naming in `media_transfer.assign_reservoirs` | profile `reservoir_plate_name` / code |
| Worklist columns are `Source_Plate, Source_Well, Dest_Plate, Dest_Well, Transfer_volume`, and the Vantage method maps these columns | `optimize_transfers.py` | code (exporter) |
| Row B is reserved for calibration standards, added by hand | profile `rows_reserved` | profile |
| No edge-well policy: edge wells receive conditions | `build_design.py` | **open (OQ-4)**. Add the edge rows to `rows_reserved`, or change the code to reserve edge columns. |
| Channels in one action may move different volumes; similar-volume grouping is not enforced | `optimize_transfers.py` | **open (OQ-5)** |
| The harness writes files only; it never controls the robot | design decision | — |

## Sources and stocks

| Assumption | Where | Change by |
|---|---|---|
| At most **two tiers** per component (HIGH, LOW) | `media_transfer.build_stock_lookup`, `feasibility.py` | code |
| `reservoir_per_stock`: each stock is its own reservoir of `source_well_volume` (200 mL) with `dead_volume` (30 mL) unusable | profile | profile |
| Reservoirs are **not refilled** during a run; usage is summed over all plates, and a new reservoir (S14, …) opens when one would hit its dead volume | `media_transfer.assign_reservoirs` | code |
| `column_plates` (legacy): rows A–H of a column hold the same stock; usable per column = `source_well_volume − dead_volume` | `media_transfer.py` | profile `source_layout` |
| Water comes from one logical source and is used only to top up the robot part | params `water_source` | profile |
| Every design target is **lower than the strongest stock** of that component | `build_design.validate_dilution_feasible` | — (a hard rule) |
| Stock concentrations in the CSVs are exactly what goes on the deck (no preparation error) | — | — |

## Chemistry

| Assumption | Where | Change by |
|---|---|---|
| Design and stock concentrations use the **same unit** for each component; the math is unit-free | everywhere | your inputs. `experiment.yaml › concentration_unit` records it (currently *ASSUMED: mM*). |
| Final concentration = Σ(µL × stock) ÷ **well_volume**, using the full well including the hand-added part | `media_transfer.find_volumes_bulk`, `test_worklist.py` | — |
| **The hand-added fixed base contains none of the varied components.** If it does (e.g. standard trace metals that add CoCl₂ when CoCl₂ is a design variable), the real concentration is higher than designed, and the code cannot see it. | not modelled | **record it, or use a stock without that component** |
| Volumes add ideally; liquid class, viscosity and density (e.g. methanol) are ignored | — | — |
| Validation is **nominal**: it proves the worklist arithmetic matches the design within 1 %, not that the robot dispensed accurately | `test_worklist.py` | — |
| Culture is not pipetted by the robot (`add_culture_to_all_wells: false`); it is part of the fixed base | params | profile `culture_factor`, `add_culture_to_all_wells` |

## Design and layout

| Assumption | Where | Change by |
|---|---|---|
| `Condition_ID` is unique; every other column except `is_control` is a component | `build_design.load_design` | your inputs |
| Each sample gets `replicates` (4) wells, all on one plate | profile `layout.replicates` | profile |
| Each control appears `replicates` times on **every** plate | `build_design.py` | code |
| Randomization uses Python `random.shuffle` with `seed` (42): same inputs give the same layout | profile `layout.seed` | profile |
| Plate count is the minimum that fits; samples are split evenly | `build_design.decide_n_plates` | code |
| `plate_groups` match `Condition_ID` prefixes (`MPOB_…`) and keep groups on separate plates | profile `layout.plate_groups` | profile |

## Policy

| Assumption | Where | Change by |
|---|---|---|
| A run FAILS if any control well is excluded, or more than 25 % of wells are excluded | `experiment.yaml › flag_policy` | experiment.yaml (ask first) |
| An overfill is allowed only for named conditions, up to `max_overfill_pct` (2 %), and is always flagged | profile `overfill_conditions`, `max_overfill_pct` | profile, one approval per design |
| Validation tolerances are ±1 % on concentration and ±0.5 µL on volume | `test_worklist.py` (`RTOL`, `VOL_TOL`), `experiment.yaml › validation` | never loosen these to get a pass |
| Stock-planner solubility caps (`Max Stock Conc`) are placeholders, so proposals are effectively unconstrained | `input/components.csv` | fill in real solubility limits |
