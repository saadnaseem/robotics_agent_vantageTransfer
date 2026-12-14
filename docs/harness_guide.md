# Harness guide — run a cycle, read the result, make changes safely

Audience: scientists and AI agents operating this repo. Rules of conduct: [../CLAUDE.md](../CLAUDE.md).
Facts about the experiment: [../experiment.yaml](../experiment.yaml). Specs: `sdd/specs/001-yaml-harness`, `002-infeasibility-triage`.

## 1. Start to end in three commands

```bash
pip install -r pipeline/requirements.txt          # once
cd pipeline
python harness.py check                           # preflight: config drift + feasibility preview (changes nothing)
python harness.py run                             # full cycle, gated; prints a VERDICT
python harness.py status                          # last verdict; says STALE if inputs changed since
```

`run` executes, in order: `config → feasibility → design → dispense → optimize → validate → volumes → dashboard`,
stops at the first failing *gating* stage, archives the previous outputs first, and writes:

| File | What |
|---|---|
| `output/transfer_instructions_plate{k}_optimized.xlsx` | **load these into the Hamilton** (after bench review) |
| `output/flags.csv` | every excluded well and sub-minimum transfer |
| `output/design_repair_report.md/.json` | what the repair iterations achieved, what is left, a (not applied) scale-down proposal |
| `output/run_summary.json`, `run_history.jsonl` | verdict + stage results; one line appended per run |
| `output/logs/<stage>.log` | full output of each stage |
| `output/archive/<timestamp>/` | previous worklists **and the plate layout** (`layout/`), taken just before a dispense run; skipped if identical to the newest archive; last 50 kept |
| `output/dashboard.html` | status page: stages, flags, open questions, placeholders |

## 2. Verdicts

| Verdict | Exit | Meaning | What to do |
|---|---|---|---|
| `PASS` | 0 | all gating stages ok, nothing flagged | scientist reviews, proceeds |
| `PASS_WITH_FLAGS` | 2 | all stages ok, but wells were **excluded** (cannot fit the well even after repair; **not dispensed**) and/or transfers are **below 10 µL** (allowed, less accurate) | review `flags.csv` + `design_repair_report.md`; leave excluded wells empty and drop them from analysis; note sub-min transfers; or fix the design (below) |
| `FAIL` | 1 | a gating stage failed or never ran | open the stage log, find the symptom in `experiment.yaml › failure_triage`, fix at the owning stage, `run --from <stage>` |

Partial passes are **expected** on tight designs (agreed policy, OQ-7/OQ-9). Never describe a flagged run as clean.
A flagged run becomes **FAIL** if a *control* well is excluded or more than `flag_policy.max_excluded_fraction` (25 %) of wells are excluded
(`experiment.yaml › flag_policy`). Sub-minimum **water top-ups** (<10 µL residuals) are flagged too. If Stage 2 had to override the profile's
selection policy (greedy → budget retry) the manifest records `policy_override` and the run is at best PASS_WITH_FLAGS.
`run --from/--to` marks the run *partial* (never bench-ready). Open questions with `blocks_run: true` also hold the
bench gate (dashboard: NOT READY).

## 3. What the harness guarantees (checks and balances)

1. **Config can't drift** — `validate_config.py` compares `experiment.yaml` to the runtime profile, `design.csv`, stock CSVs, tolerances, stage list, orphan plate files.
2. **Infeasible wells are never overfilled** — the engine either fits the doses (stock-tier search) or excludes + flags the well.
3. **Everything flagged is consistency-checked** — `test_worklist.py` verifies excluded wells have no transfers, every `<10 µL` transfer is in `flags.csv`, nothing is below the hard floor, plus back-calculated concentrations (≤1 %), volume conservation, optimizer invariance, column-move legality, layout rules.
4. **Nothing is lost** — previous outputs + layout are archived before every dispense; every run is logged; `status` exits 1 (never 0/2) when inputs, layout or pipeline code changed since the last run.
5. **Inputs are never edited by the harness.** `orphans --delete` removes only generated files, only when asked.
6. **No live robot control.** Files only.

## 4. Fixing an infeasible design (what the repair loop already tried)

`feasibility.py` runs a bounded loop and then stops: baseline (legacy rule) → budget-aware stock choice → allow flagged sub-min
→ *proposal only*: uniform scale-down of leftovers. It **never edits `design.csv`**. If wells remain excluded, the options are the scientist's:
lower those targets (the report lists the % needed), prepare a stronger stock, or raise `well_volume`. After changing inputs: `harness.py run`.

## 4b. Planning stock concentrations (specs 004 + 003)

| Situation | Command | Reads | Writes (proposal only) |
|---|---|---|---|
| New campaign, only ranges known | `python harness.py plan-stocks` | `input/components.csv` (Component, Low/High Concentration, Units, Max Stock Conc) | `output/stock_plan/` |
| Design exists (or wells are excluded) | `python harness.py suggest-stocks` | `design.csv`, current stock CSVs, caps from `components.csv` | `output/stock_proposal/`, `output/stock_proposal.csv` |
| Accept a proposal | `python harness.py adopt-stocks --from ../output/stock_proposal` (dry run) then `--yes` | proposal CSVs (both required, validated) | all-or-nothing: archives `input/stock_*` + `experiment.yaml` → `output/archive_inputs/<ts>/`, replaces, syncs, re-runs the config check and rolls back if it fails |

- **plan-stocks** = Python port of the browser planner (github.com/saadnaseem/media_optimization_workflow, parity-tested)
  + a **shared well budget**: all components at their worst-case dose must fit `(well_volume − fixed_base) × headroom`.
  If they cannot, it returns **BEST_EFFORT** (tops of all ranges dispensable; low ends fall into the flagged
  sub-minimum zone) or **INFEASIBLE** with the well volume that would be needed.
- **suggest-stocks** scores candidates with the engine's own per-well rule (vectorised, tested identical), searches
  at most `max_rounds` single-stock moves from two starts (today's stocks, the range plan) and prefers the answer
  that changes the fewest stocks. Its predicted excluded / sub-min counts are what `harness.py run` reports after adoption.
- Caps are **placeholders** today (blank `Max Stock Conc`): every proposal is flagged — confirm each stock can be prepared.

## 5. Making changes safely

| I want to… | Edit | Then run |
|---|---|---|
| use a new design | `input/design.csv`; update `experiment.yaml › components` ranges and `design_rules.current_design` | `harness.py run` |
| change a stock concentration | preferably `harness.py suggest-stocks` → review → `adopt-stocks --yes` (updates both files); or edit `input/stock_{high,low}_S1.csv` **and** `experiment.yaml › components` by hand | `harness.py run` |
| add a component | new column in `design.csv` + a row in both stock CSVs + `components` entry | `harness.py run` |
| change a limit (volume, min transfer, policy) | `profiles/media-opt.yaml › params` **and** `experiment.yaml › limits` — ask first | `harness.py check`, `pytest tests -q`, `run` |
| start another project | copy `profiles/media-opt.yaml` → `profiles/<name>.yaml`, point it at new files; `harness.py run --profile profiles/<name>.yaml` (runs design → validate; the config/volumes/dashboard stages are default-layout only for now) | |
| change pipeline code | the module **and** a test in `tests/`; keep `test_worklist.py` checks (port, never drop — ADR-002) | `pytest tests -q`, `run` |
| add a stage | `harness.STAGES` + `experiment.yaml › pipeline.stages` (same ids/order — checked) | `pytest tests -q` |
| record a decision | append to `sdd/product/decisions.md` (ADRs are append-only) | |
| record bench notes/deviations | `notes/run_log.md` (rendered on the dashboard) | |

Rule of thumb: **facts** live in YAML/CSV, **judgment** in `CLAUDE.md`, **enforcement** in code/tests.

## 6. Entry points and files

| Command | Role |
|---|---|
| `python harness.py …` | operator CLI: gating, archive, verdict, history (this guide) |
| `python run_harness.py --stage 1\|2\|3\|validate\|feasibility\|all` | low-level stage runner (spec 001) |
| `python validate_config.py` | experiment.yaml ↔ profile ↔ CSV drift check |
| `python feasibility.py` | repair-iteration report only |
| `python check_volumes.py` | advisory per-well/volume + source-depletion audit (a non-zero exit is a *warning* in the harness) |
| `python dashboard.py [--run-tests]` | rebuild the status page |
| `python -m pytest tests -q` | unit + e2e tests (mini fixture) |

Known limits (Phase 2): `validate_config.py`, `check_volumes.py` and `dashboard.py` assume `experiment.yaml` + the default `input/` / `output/`
layout, so `harness.py run --profile <other>` skips those three stages and says so; the optimizer does not yet model the 0–50 / 50–300 / 300–1000 µL
tip ranges (OQ-5); `pipeline/profile.py` shadows the standard-library `profile` module (harmless here, rename later); `stock_selection=budget`
ranks candidates by *fewest sub-minimum transfers first*, then smallest total shortfall, then closeness to the legacy rule. Source-column totals across
plates are informational ("volume to prepare") — the engine assumes columns are refilled between plates.
