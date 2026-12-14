# Adapting the pipeline to other experiments and pipelines

Rule of thumb: **change data and YAML first, code last.** Most new experiments need no Python changes.
After any change, run `python harness.py check`, then `python -m pytest tests -q`.

## Level 1 — a new campaign, same robot (no code)

This is what the two December 2026 campaigns did: same engine, different designs and a few parameters.

1. Clone the repo, or copy your last campaign folder, into a new folder per campaign.
2. Replace `input/design.csv`: `Condition_ID`, one column per component (final in-well concentration), `is_control`.
3. Set the stocks: edit `input/stock_high_S1.csv` / `stock_low_S1.csv`, or plan them.
   - From ranges: put the ranges in `input/components.csv`, run `harness.py plan-stocks`, then `adopt-stocks --from ../output/stock_plan --yes`.
   - By hand: explore interactively in `stock_planner_web/index.html`.
   - If the design does not fit: `harness.py suggest-stocks`.
4. Update `experiment.yaml` (identity, components and observed ranges, controls, open questions).
   `validate_config.py` tells you exactly which values disagree with the design and profile.
5. `harness.py check` → `harness.py run`.

See [ONBOARDING.md](ONBOARDING.md) and figure `05_onboarding.svg`.

## Level 2 — a different protocol on the same robot (profile only)

Change these in `profiles/media-opt.yaml › params / layout` **and** mirror them in `experiment.yaml`:

| You need | Set |
|---|---|
| different final volume, or a different hand-added portion | `well_volume`, `fixed_base_volume` |
| more or fewer components | just add or remove columns in the design and stock CSVs. Reservoir mode needs 2 × N + 1 reservoirs on the deck. |
| bigger or smaller reservoirs, different dead volume | `source_well_volume`, `dead_volume` |
| 12-column stock plates instead of one reservoir per stock | `source_layout: column_plates`, `source_columns` |
| different tips | `max_tip_volume`, `tip_ranges_uL` (or `[]` for no split) |
| different accuracy floor | `min_transfer_volume`, `hard_min_transfer_volume`, `allow_sub_min_transfers` |
| legacy tier rule | `stock_selection: greedy` |
| more or fewer replicates, other reserved rows | `layout.replicates`, `layout.rows_reserved` |
| keep design sets on separate plates | `layout.plate_groups: [PREFIX_A, PREFIX_B]` |
| accept a recipe that is slightly over budget | `overfill_conditions: [ID]`, `max_overfill_pct` |
| culture pipetted by the robot | `add_culture_to_all_wells: true`, `culture_factor` |

Each campaign can keep its own profile (`profiles/<campaign>.yaml`): every command takes `--profile`.

## Level 3 — different plate format or liquid handler (code)

| Change | Where to work | Notes |
|---|---|---|
| **48- or 384-well destination** | `build_design.py` (`ROWS_ALL`, `COLS`, `wells_per_plate`), `media_transfer.assign_dest_plates`, `test_worklist.check_layout` | make the grid come from params; the optimizer's row ↔ channel mapping also changes for 384-well |
| **Another liquid handler** (Opentrons, Tecan, Biomek) | add an **exporter** after Stage 3 that reads `transfer_instructions_plate{k}.csv` (generic `Source_Plate, Source_Well, Dest_Plate, Dest_Well, Transfer_Vol`) and writes the vendor format | keep `test_worklist.py` running on the generic CSV so validation stays the same |
| **Acoustic dispenser (Echo)** | exporter in nL, `min_transfer_volume` ≈ 0.0025 µL, no tip classes | the dilution math is unchanged |
| **Different head** (single channel, 96-head) | `optimize_transfers.py` | for a single channel, skip the optimizer; for a 96-head, group by plate rather than by column |
| **More than two stock tiers** | `media_transfer.build_stock_lookup`, `feasibility.plan_well`, `suggest_stocks.py` | the tier search generalizes, but the files assume `high`/`low` |

## Level 4 — add a stage to the harness

Stages live in the `STAGES` table in `pipeline/harness.py`:

```python
{"id": "export_opentrons", "name": "Write Opentrons protocol", "gate": True,
 "argv": lambda p: ["export_opentrons.py", "--profile", p]},
```

A stage is a script that:
1. reads its paths from the profile (`profile.load_profile`), never hard-coded;
2. writes its outputs under `outputs.directory`;
3. exits `0` for OK and non-zero for failure (or lists extra OK codes in `ok_codes`, e.g. `(0, 2)` for "OK with flags");
4. prints a useful last line, which the harness shows in the stage table.

Then:
- add a test under `tests/`;
- add the stage to `experiment.yaml › pipeline` and `failure_triage`;
- record the decision in `sdd/product/decisions.md`.

## Level 5 — a different kind of experiment

The engine is about **"make wells with target concentrations from stocks"**, so it fits other plate assays too:
- enzyme screens;
- inducer titrations;
- antibiotic MICs;
- buffer and pH matrices.

For these, rename the components, set the volumes, and decide which part is hand-added. What does *not* carry over without code:
- serial dilutions, where a well is the source for another;
- cell-culture passaging;
- any step where a destination becomes a source.

## Checklist for any adaptation

- [ ] `experiment.yaml` and the profile agree (`harness.py check` gives CONFIG OK)
- [ ] the units in the design equal the units in the stocks
- [ ] the hand-added part contains none of the varied components, or the extra amount is recorded
- [ ] `python -m pytest tests -q` passes
- [ ] a demo or real run gives PASS or PASS_WITH_FLAGS, with the flags understood
- [ ] the decision is logged in `sdd/product/decisions.md`
