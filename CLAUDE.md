# CLAUDE.md — Robotics Agent (media optimization, Hamilton Vantage)

You are operating a harness that turns a media **design** + **stock layout** into validated
**Hamilton Vantage worklists**. Correctness of concentrations and volumes beats speed and convenience.

## Where things live (read in this order)
1. `experiment.yaml` — facts: experiment, components, limits, labware, file contracts, stages,
   tolerances, failure triage, autonomy, open questions. It is the **declared contract** for this cycle.
   The pipeline RUNS with `profiles/media-opt.yaml` (paths, params, layout; spec 001). `experiment.yaml`
   mirrors those values and `validate_config.py` fails on any drift. **To change a limit, edit BOTH
   (ask first), then `python pipeline/harness.py check`.**
2. This file — rules of conduct.
3. `README.md` — run guide · `pipeline/experiment_design.md` — layout rationale ·
   `docs/robotics_agent_workflow.md` — the original sketch · `sdd/product/` — mission & ADRs.
4. Procedure for a full run: `.claude/skills/run-robotics-agent/SKILL.md`.

## Hard rules
- **Current status:** the DBTL3 / practice `input/design.csv` can be volume-infeasible (some wells
  overflow `well_volume − fixed_base`). Regenerating does not fix it. Follow the **infeasibility
  triage ladder** below; do not present worklists as ready until checks pass or the user accepts
  a documented partial/exclude policy.
- **Never hand-edit generated files**: `output/*`, `input/design_assigned.csv`, `input/plate*.csv`,
  `input/plate_maps.txt`. Regenerate them by re-running the stage.
- **User-owned inputs** (`input/design.csv`, `input/stock_{high,low}_S1.csv`, `profiles/*.yaml` params):
  edit only on request (or after explicit approval in the triage ask-round).
- **Run the cycle with the harness:** `cd pipeline && python harness.py run` (gated; archives previous
  outputs; writes `output/run_summary.json`, `flags.csv`, `dashboard.html`). Other commands:
  `check` (preflight), `status`, `archive`, `orphans`. `run_harness.py --stage …` is the low-level
  stage runner it calls. Any change to design or stocks ⇒ rerun from the `design` stage.
- **Verdicts (exit code):** `PASS` 0 · `FAIL` 1 · `PASS_WITH_FLAGS` 2. Flags = wells EXCLUDED (not
  dispensed) and/or sub-minimum transfers (<10 µL, less accurate but allowed). Partial passes are
  expected on tight designs: **state the flags prominently and move on** — never hide them, never
  describe a flagged run as clean. Full guide: `docs/harness_guide.md`.
- **Fail loud.** If a check fails, stop and triage with `experiment.yaml › failure_triage`.
  Never loosen a tolerance, delete a check, or edit a worklist to make something pass.
- **Don't invent.** Anything marked `TODO` or listed in `open_questions` is unknown. Surface it; ask.
- **No live robot control.** Emit files only. Never claim "ready for the robot" unless validators
  are green AND no open question with `blocks_run: true` is open. The scientist makes the final
  bench decision.

### Infeasibility triage ladder (volume overflow / unclean Stage 2)
1. **Analyze** — `python pipeline/feasibility.py` (+ optional `check_volumes.py`); read
   `output/design_repair_report.md`. Spec: `sdd/specs/002-infeasibility-triage/`.
2. **Constrained repair** — only what params/OQ-7/OQ-9 already allow (budget selection, flag
   sub-min, exclude+flag). Do **not** silently edit design/stocks/`well_volume`.
3. **Ask the user** (do not skip rounds):
   - **Round A (lead):** repair **targets/stocks** — (a) edit design targets, (b) change stocks —
     for (b) first run `python harness.py suggest-stocks` and show the user the predicted effect
     (e.g. "24 excluded → 0 with 2 stock changes"); adopt only after a yes (`adopt-stocks --yes`);
     optional (d) partial exclude+flag or leave fail-loud.
   - **Round B (only if Round A applied and still failing):** lead with **(c) raise `well_volume` /
     profile params** (ask first); again offer (d) fail-loud / partial.
4. **Fail loud** — if still broken or user declines further changes: stop; leave as-is; no bench-ready claim.

## Stock planning (specs 004 + 003)
- New campaign, no design yet: `python harness.py plan-stocks` (from `input/components.csv`: ranges + caps)
  → `output/stock_plan/`. Design exists: `python harness.py suggest-stocks` → `output/stock_proposal/`.
- Both only PROPOSE. `adopt-stocks --from <dir>` without `--yes` is a dry-run diff; `--yes` archives the
  current stock CSVs, replaces them and syncs `experiment.yaml` — **ask first**.
- Solubility caps in `components.csv` are placeholders today: always tell the user the proposal is unconstrained.

## Ask the user before
- adopting stock proposals (`adopt-stocks --yes`), changing stock concentrations / tiers, any limit (`well_volume`, `min_transfer_volume`, `dead_volume`, …),
  design content, replicates, seed, or reserved rows;
- editing `pipeline/*.py` (contract-over-code: prefer YAML/CSV changes);
- resolving any `open_questions` item.

## Do freely
Run any stage or validator, rebuild the dashboard, edit docs, fill a YAML placeholder once the user has
supplied the value. Regenerating `output/` is fine **only after archiving it**: there is no git, so copy
`output/` to `output/archive/<timestamp>/` first if any of it may have been run on the robot. Stages
overwrite but never delete orphans (stale `plateK.csv`, `stock_*_S2_final.csv`) — ask before deleting.

## Key facts to keep in mind (details in the YAML)
- 96-well destination plates, **row B reserved** (calibration), 4 replicates; samples stay on one plate,
  controls appear on every plate. Randomization seed 42 — layouts are reproducible.
- Dilution: `vol = target × well_volume / stock_conc`. Stock tiers are chosen per well (`stock_selection=budget`) so the doses fit; legacy rule = HIGH first, LOW if HIGH < 10 µL.
- A flagged run FAILS (not partial) if a control well is excluded or > 25 % of wells are excluded (`experiment.yaml › flag_policy`).
- Stock plates are **12-column reservoirs** (rows A–H of a column = one source); overflow creates
  `high_S2`/`low_S2`. Usable per column = 9000 − 2000 dead = 7000 µL.
- Optimizer: channel k aspirates source row k → dest row k; changes labels only, never volumes.
- Every worklist labels its destination `dest_1`; the operator loads physical plate k for file k.
- `fixed_base_volume` = 10 µL (confirmed by the user); it is hand-loaded, not pipetted. What it
  consists of, and whether culture/buffer are outside the 1300 µL, is OQ-11.
- Sub-minimum transfers (>= 1 µL hard floor, < 10 µL) are allowed but always flagged (OQ-7).

## Reporting
Run notes/deviations go in `notes/run_log.md` (user-owned; the dashboard renders it).
End each run with: stage table (status + key number), failures with owning stage, open questions that
affect this run, and what you need from the user. Keep it short.

## Maintaining this package
When a limit or file contract changes, update the profile AND `experiment.yaml` in the same change and run
`python pipeline/harness.py check`, then `python -m pytest tests -q` (44+ tests). Material decisions go in `sdd/product/decisions.md` (append-only).
