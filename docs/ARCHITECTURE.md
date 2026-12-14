# Architecture and basics

![Pipeline](figures/01_pipeline.svg)

## The idea in one paragraph

A scientist (or a design algorithm: Latin hypercube, ART, gpCAM) says *what* should be in each well.
The harness works out *how* the robot gets it there:
- which stock tier to draw from;
- how many µL;
- which reservoir;
- in which order, so 8 channels move together.

It then **independently re-derives the concentrations from the finished worklists** before anyone goes to the bench.
Everything configurable lives in two YAML files and a few CSVs. The Python does not change between campaigns.

## Wireframe

![Wireframe](figures/02_wireframe.svg)

Stages communicate **only through files** whose paths come from the profile, so:
- any stage can be rerun on its own (`harness.py run --from <stage>`);
- each stage has one owner when something breaks (`experiment.yaml › failure_triage`);
- provenance is simple: `run_manifest.json` stores the sha256 of every input, and `harness.py status` reports `STALE` when any input changes.

| # | Stage | Gate? | Module | Key output |
|---|---|---|---|---|
| 1 | config | gate | `validate_config.py` | `config_check.json` |
| 2 | feasibility | advisory | `feasibility.py` | `design_repair_report.md` |
| 3 | design | gate | `build_design.py` | `design_assigned.csv`, `plate{k}.csv` |
| 4 | dispense | gate | `run_all_plates.py` → `media_transfer.py` | worklists, stock maps, `flags.csv` |
| 5 | optimize | gate | `optimize_transfers.py` | `*_optimized.xlsx` |
| 6 | validate | gate | `test_worklist.py` | pass/fail in `logs/validate.log` |
| 7 | volumes | advisory | `check_volumes.py` | depletion report |
| 8 | dashboard | advisory | `dashboard.py` | `dashboard.html` |

A failing **gate** stops the run. **Advisory** stages report, but never stop it.

## Basics

### 1. The well budget

```
well_volume (e.g. 1500 µL)
 ├── robot part   = well_volume − fixed_base_volume   (e.g. 1050 µL): components + water
 └── fixed base   = fixed_base_volume                  (e.g.  450 µL): hand-added after the run
                                                                      (culture, fixed components, trace metals)
```

Concentrations are computed against the **full** `well_volume`, because that is the final volume the cells see.

### 2. Dilution

```
transfer_µL = target_conc × well_volume ÷ stock_conc        (C1·V1 = C2·V2)
water_µL    = (well_volume − fixed_base_volume) − Σ transfer_µL
```

![One well](figures/03_worked_well.svg)

### 3. Two stock tiers per component

A single stock reaches only a `Vmax/Vmin` range of concentrations: with 10–1000 µL that is about 100×.
A HIGH and a LOW stock extend it to about 10,000×. For each well the engine picks a tier per component.

- **`stock_selection: greedy`** (legacy): use HIGH if its volume is ≥ `min_transfer_volume`, otherwise LOW.
- **`stock_selection: budget`** (default here): search the HIGH/LOW combinations for that well and keep one where every dose is ≥ `min_transfer_volume` and the sum fits the robot part. If none fits:
  - allow sub-minimum doses (≥ `hard_min_transfer_volume`) if permitted, flagged;
  - otherwise exclude the well, flagged, and leave it empty at the bench.

Choosing the stock concentrations themselves is a separate step: `plan-stocks`, `suggest-stocks`, or the web planner in `stock_planner_web/`.

### 4. Source labware

- **`reservoir_per_stock`** (current): every stock and the water sit in their own reservoir. With 6 components that is S1–S6 HIGH, S7–S12 LOW and S13 water.
  - Usage is counted across the whole run; there is no refill.
  - When a reservoir would dip into its `dead_volume`, the next one (S14, …) opens for the same stock.
  - The source well equals the destination well, because every position in a reservoir is equivalent.
- **`column_plates`** (legacy): one 12-column plate per tier, with rows A–H of a column holding one stock. Overflow opens a new column, then `high_S2` / `low_S2`.

### 5. Layout (Stage 1)

- **Replicates:** each sample gets `replicates` wells (4), all on the same plate.
- **Controls:** each control appears `replicates` times on **every** plate, which anchors cross-plate normalization.
- **Reserved rows:** `rows_reserved` (row B) stays empty for calibration standards.
- **Randomization:** wells are shuffled with a fixed seed (42), so layouts are reproducible.
- **Plate count:** the minimum that fits. `plate_groups` (e.g. `[MPOB, ART2]`) keeps design sets with those `Condition_ID` prefixes on separate plates.

### 6. Optimizer (Stage 3)

![Optimizer](figures/04_optimizer.svg)

- The Vantage 8-channel head has channel k over row k. A run of consecutive worklist rows with the same source column and destination column becomes one aspirate plus one dispense.
- Because a reservoir column holds one stock in every row, the optimizer relabels each transfer's **source row** to match its destination row.
- It never changes a volume, a destination or a stock.
- It runs once per tip class (0–50, 50–300, 300–1000 µL), so each robot run uses one tip size.

### 7. Validation (Stage 6)

`test_worklist.py` does not trust the engine. It rebuilds each well from the worklists and the final deck, then checks:

1. **Source integrity:** every source maps to exactly one stock.
2. **Dilution:** every draw comes from a stock more concentrated than the target.
3. **Volume conservation:** the pipetted volume per well equals `well_volume − fixed_base_volume` (±0.5 µL), except for approved overfills.
4. **Concentration:** the back-calculated concentration, Σ(µL × stock) ÷ well_volume, is within **1 %** of the target.
5. **Zero targets:** a zero target gets no transfer.
6. **Optimizer:** volumes per well are unchanged by relabelling, and column moves are legal (source row = destination row, ≤ 8 channels).
7. **Layout:** the layout rules hold, and `flags.csv` agrees with what was actually dispensed.

### 8. Verdicts and flags

| Verdict | Exit | When |
|---|---|---|
| `PASS` | 0 | every gate passed, nothing flagged |
| `PASS_WITH_FLAGS` | 2 | passed, but some wells are excluded, some doses are < 10 µL, or an approved overfill was used. Flags are listed in `flags.csv` and must be stated up front. |
| `FAIL` | 1 | a gate failed, **or** a control well was excluded, **or** more than 25 % of wells were excluded (`experiment.yaml › flag_policy`) |

The run is also "not ready for bench" while any open question with `blocks_run: true` is open.

### 9. When a design does not fit: the triage ladder

1. **Analyze:** `feasibility.py` writes `design_repair_report.md`.
2. **Constrained repair:** only what the params already allow (tier choice, flagged sub-minimum doses, exclude and flag).
3. **Ask the scientist:**
   - first, change the targets or the stocks (`suggest-stocks` predicts the effect);
   - then, raise `well_volume` or other params;
   - or accept a documented partial run.
4. **Fail loud:** leave it, with no bench-ready claim.

## Two YAML files: why both?

- **`profiles/media-opt.yaml`** is what the code reads: small, strict and schema-checked by `profile.py`.
- **`experiment.yaml`** is what people and agents read. It is the full record of the campaign: identity, chemistry, rules, triage, open questions.

The `config` stage fails if the two disagree, so neither can drift silently.
