# Onboarding a new scientist

![Onboarding](figures/05_onboarding.svg)

The pipeline code does not change between scientists. A new campaign means new inputs and a few profile parameters.

## The 9 steps

1. **Start a campaign folder.** Clone this repo, or copy your last campaign folder, to `<project>_<MMDDYYYY>`, then:

   ```bash
   pip install -r pipeline/requirements.txt
   ```

   Running the demo once first (`cd pipeline && python harness.py run`) is a good way to see every output.
2. **Edit `experiment.yaml`.** Fill in `experiment:` (name, cycle, owner, objective, organism, assay, design_method), the `components:` and their units, the controls, and any `open_questions` you already know about.
3. **Choose the stocks.** Pick one of:
   - list ranges in `input/components.csv`, run `python harness.py plan-stocks`, review, then `python harness.py adopt-stocks --from ../output/stock_plan --yes`;
   - explore in `stock_planner_web/index.html`;
   - write `input/stock_high_S1.csv` / `stock_low_S1.csv` yourself.
4. **Write the design.** In `input/design.csv`: `Condition_ID`, one column per component (final in-well concentration, with the same names and units as the stocks), and `is_control` (TRUE for controls).
5. **Edit the profile.** Set `params` and `layout` in `profiles/media-opt.yaml`, then mirror every changed value in `experiment.yaml`.
6. **Preflight:** `cd pipeline && python harness.py check`, until it reports CONFIG OK. The validator names every value that disagrees.
7. **Run:** `python harness.py run`. It prints PASS (0), PASS_WITH_FLAGS (2) or FAIL (1).
8. **Read the results:** `output/dashboard.html`, `output/flags.csv` and `output/design_repair_report.md`. Flags or a FAIL go through the triage ladder: edit targets or stocks first, then the volume parameters, or accept a documented partial run.
9. **At the bench:**
   - fill the reservoirs from `output/stock_S*_final.csv`;
   - hand-add the fixed base;
   - leave row B and every excluded well empty;
   - load each `*_optimized.xlsx` per tip class;
   - log deviations in `notes/run_log.md`.

## What you own, and what you leave alone

| Edit (yours) | Ask first | Never hand-edit (regenerate) |
|---|---|---|
| `input/design.csv`, `input/stock_*_S1.csv`, `input/components.csv`, `profiles/*.yaml`, `experiment.yaml`, `notes/run_log.md` | `pipeline/*.py`, `tests/`, `CLAUDE.md` | `input/design_assigned.csv`, `input/plate*.csv`, `input/plate_maps.txt`, `output/*` |

## If your experiment differs

Change the value in **both** the profile and `experiment.yaml`, then run `harness.py check`.

| Difference | Change |
|---|---|
| well volume / hand-added portion | `well_volume`, `fixed_base_volume` |
| components | `components.csv`, the stock CSVs, the design columns, `experiment.yaml › components` |
| reservoirs | `source_well_volume`, `dead_volume`, `source_layout` |
| tips / channels | `max_tip_volume`, `tip_ranges_uL` |
| replicates, reserved rows, grouping | `layout: replicates, seed, rows_reserved, plate_groups` |
| controls | rows in `design.csv` with `is_control = TRUE` |
| a recipe slightly over budget | `overfill_conditions` + `max_overfill_pct` (approve each design by name) |

Anything beyond this table (plate format, another robot, a new stage) is covered in [ADAPTING.md](ADAPTING.md).

## Don't

- Hand-edit generated files; re-run the stage instead.
- Loosen a tolerance or delete a check to get a PASS.
- Call a run bench-ready while validators fail or an open question with `blocks_run: true` is open.
- Edit `pipeline/*.py` without asking: a YAML or CSV change is almost always enough.

## Using Claude Code

Open the folder in Claude Code and say *"run the robotics agent"*. It reads `CLAUDE.md` and `experiment.yaml`,
runs the same commands, reports the stage table and flags, and asks before changing stocks, limits or the design.
