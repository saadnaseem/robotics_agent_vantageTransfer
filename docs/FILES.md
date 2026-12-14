# What is in each file

![Wireframe](figures/02_wireframe.svg)

## Top level

| Path | What it is | Who edits it |
|---|---|---|
| `README.md` | entry point: quick start, doc index | maintainer |
| `CLAUDE.md` | rules of conduct for an AI agent working in this repo (fail loud, ask before changing stocks or limits, report format) | maintainer |
| `experiment.yaml` | **declared contract** for one campaign: identity, components and ranges, fixed base, dilution rule, design rules, instrument, limits, labware, file contracts, stages, validation, failure triage, flag policy, autonomy, bench checklist, open questions. Mirrors the profile; `validate_config.py` fails on drift. | scientist |
| `profiles/media-opt.yaml` | what the pipeline **runs with**: input/output paths, `params` (volumes, limits, reservoirs, tip classes, overfill approvals), `layout` (replicates, seed, reserved rows, plate groups) | scientist (ask before changing limits) |
| `profiles/media-opt-mini.yaml` | tiny profile used by the end-to-end tests | maintainer |
| `.claude/skills/run-robotics-agent/SKILL.md` | step-by-step procedure an agent follows for a full run | maintainer |
| `.gitignore` | keeps generated layouts and `output/*` out of git | — |

## `input/` — your data (plus generated layout files)

| File | Format | Notes |
|---|---|---|
| `design.csv` | `Condition_ID, <component>…, is_control` | final in-well concentration per component, in the same units as the stocks. `is_control` accepts TRUE/1/yes/ctrl. **Demo data in this repo.** |
| `stock_high_S1.csv`, `stock_low_S1.csv` | `Well, Component, Concentration` | HIGH and LOW stock for each component. The well position is only used by the legacy `column_plates` layout. |
| `components.csv` | `Component, Low Concentration, High Concentration, Units, Max Stock Conc` | target ranges, used by `plan-stocks` (and by the web planner) |
| `design_assigned.csv` | generated (Stage 1) | every well: condition, plate, well, replicate, targets. **Do not edit.** |
| `plate{k}.csv`, `plate_maps.txt` | generated (Stage 1) | per-plate target tables and a text map. **Do not edit.** |

## `pipeline/` — the engine (Python)

| File | Stage | What it does |
|---|---|---|
| `harness.py` | all | operator CLI. `check`, `run`, `status`, `archive`, `orphans`, `plan-stocks`, `suggest-stocks`, `adopt-stocks`. Runs the stage table `STAGES`, archives outputs, collects flags, decides the verdict, writes `run_summary.json` and `run_history.jsonl`. |
| `run_harness.py` | low-level | runs one stage by number or name for a given profile (`--stage 1|2|3|validate|feasibility|all`) |
| `profile.py` | — | loads and validates the profile YAML: required keys, allowed params, path resolution |
| `validate_config.py` | 1 · config | checks that `experiment.yaml` matches the profile and the CSVs (limits, components, observed ranges, design counts) |
| `feasibility.py` | 2 · feasibility | per-well stock-tier search (`plan_well`) so the doses fit `well_volume − fixed_base_volume`; bounded repair loop; writes `design_repair_report.md/json`. Never edits the design. |
| `build_design.py` | 3 · design | Stage 1. Validates the design (components exist in the stocks, target < strongest stock), decides the plate count, assigns randomized wells (seeded) with replicates on one plate and controls on every plate, honours reserved rows and plate groups, writes the layout files |
| `run_all_plates.py` | 4 · dispense | Stage 2 driver. Calls the engine for every plate, writes `flags.csv`, `reservoir_volumes.csv` and `run_manifest.json` (profile, params, sha256 of inputs) |
| `media_transfer.py` | 4 · dispense | the **engine**. Stock lookup, `transfer_vol = target × well_volume ÷ stock`, tier choice (greedy or budget), water top-up, splitting transfers above `max_tip_volume`, source assignment (column plates or one reservoir per stock), capacity and dead-volume tracking, worklist and deck files |
| `optimize_transfers.py` | 5 · optimize | Stage 3. Groups transfers into 8-channel column actions (channel k ↔ row k) by relabelling source rows. Writes per-plate `*_optimized.xlsx`, a combined file, and one file per tip class. |
| `test_worklist.py` | 6 · validate | independent check. Rebuilds the chemistry from the worklists and deck: source integrity, dilution feasibility, per-well volume sum, back-calculated concentration within tolerance, layout rules, optimizer legality, flags consistency |
| `check_volumes.py` | 7 · volumes | per-well volume audit and reservoir depletion report (advisory) |
| `dashboard.py` | 8 · dashboard | static `output/dashboard.html`: stage status, flags, limits vs actual, open questions, run log |
| `stock_planner.py` | `plan-stocks` | HIGH/LOW stock proposal from ranges under a **shared** well budget (Python port of the web planner, plus the budget) |
| `suggest_stocks.py` | `suggest-stocks` | searches stock changes that make *this* design fit, scored with the engine's own rule |
| `experiment_design.md` | — | design rationale for the plate layout (reserved row B, replicates, controls) |
| `requirements.txt` | — | pinned dependencies: pandas, numpy, openpyxl, python-calamine, PyYAML, pytest |

## `output/` — generated (git-ignored)

| File | What it is |
|---|---|
| `transfer_instructions_plate{k}.csv / .xlsx` | raw worklist per destination plate: `Source_Plate, Source_Well, Dest_Plate, Dest_Well, Transfer_Vol` |
| `transfer_instructions_plate{k}_optimized.xlsx` | **load into the Vantage** (column `Transfer_volume`); destination is always `dest_1`, so put physical plate k there |
| `transfer_instructions_all_<a>-<b>uL_optimized.xlsx` | all plates, one file per tip class (`dest_k` per plate) |
| `stock_S*_final.csv`, `stock_all_final.csv` | what to put in each source reservoir |
| `reservoir_volumes.csv` | µL drawn from each reservoir, per plate and in total; prepare this plus the dead volume |
| `flags.csv` | excluded wells, sub-minimum transfers, approved overfills |
| `design_repair_report.md/json` | what fits, what does not, and proposed (not applied) fixes |
| `config_check.json` | result of the config stage |
| `run_manifest.json` | profile id, params, sha256 of every input |
| `run_summary.json`, `run_history.jsonl` | the verdict and per-stage results of each run |
| `logs/<stage>.log` | full stdout of each stage |
| `archive/<timestamp>/` | the previous outputs, copied before each run |
| `stock_plan/`, `stock_proposal/` | output of `plan-stocks` / `suggest-stocks` |
| `dashboard.html` | status page |

## `tests/` — pytest (106 tests)

| File | Covers |
|---|---|
| `test_e2e_mini.py`, `test_harness_full_cycle.py`, `test_harness.py` | end-to-end runs and harness behaviour (gates, verdicts, archive, status, orphans) |
| `test_chemistry.py`, `test_engine_budget.py`, `test_feasibility*.py` | dilution math, budget tier selection, feasibility repair |
| `test_reservoirs.py`, `test_plate_groups.py`, `test_stage1_validation.py` | reservoir-per-stock layout, plate groups, design validation |
| `test_profile_schema.py`, `test_validate_config.py`, `test_manifest.py` | profile schema, contract drift, provenance |
| `test_stock_planner.py`, `test_suggest_stocks.py`, `test_adopt_stocks.py` | stock planning, proposal search, adoption round trip |
| `test_dashboard.py`, `test_helpers.py`, `conftest.py` | dashboard and shared helpers |
| `fixtures/mini/`, `fixtures/stock_planner/` | small inputs for the tests |

## `stock_planner_web/` — browser app

The standalone stock-concentration planner (from `saadnaseem/media_optimization_workflow`). Open `index.html`;
there is no build step. `core.js` holds the pure logic, `tests.html` the in-browser tests. See its README.

## `docs/`, `sdd/`, `notes/`

| Path | What it is |
|---|---|
| `docs/figures/` | SVG figures and their generator `make_figures.py` |
| `docs/harness_guide.md` | operator guide |
| `docs/robotics_agent_workflow.md` | the original workflow sketch |
| `sdd/product/` | mission, tech stack, roadmap, decision log (append-only) |
| `sdd/specs/001…004/` | specs (requirements, plan, validation): YAML harness, infeasibility triage, stock suggestions, stock planner |
| `notes/run_log.md` | bench deviations and decisions; the dashboard shows it |
