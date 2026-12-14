---
name: run-robotics-agent
description: Run the media-optimization robotics worklist harness (design → Hamilton worklists → optimize → validate → dashboard) for the current cycle, handle PASS / PASS_WITH_FLAGS / FAIL, and make changes safely. Use when asked to run, rerun, check, or modify a cycle in this repo.
---

# Run the Robotics Agent harness

Read `CLAUDE.md`, then `experiment.yaml` (facts, open questions) and `docs/harness_guide.md` (how-to).

## Procedure (from `pipeline/`)

1. `python harness.py check` — config drift + feasibility preview. Non-zero ⇒ stop and triage.
2. `python harness.py run` — the full gated cycle. It archives the previous outputs automatically.
3. Read the verdict:
   - **PASS (0)** — clean. Report the stage table.
   - **PASS_WITH_FLAGS (2)** — expected on tight designs. Report the flags FIRST (excluded wells,
     sub-minimum transfers, from `output/flags.csv` and `output/design_repair_report.md`), then continue.
     Do not retry endlessly; do not edit inputs to "fix" it without asking.
   - **FAIL (1)** — open `output/logs/<stage>.log`, look the symptom up in `experiment.yaml › failure_triage`, fix at the owning stage, rerun with `--from <stage>`.
4. `python harness.py status` shows the last verdict and whether inputs changed since.
5. Final report: stage table, flags (prominent), blocking open questions, what you need from the user.
   The scientist decides what goes to the bench.

## Stock planning
- No stocks yet: `python harness.py plan-stocks` (needs `input/components.csv`).
- Wells excluded / sub-min transfers: `python harness.py suggest-stocks`, show the user the before → after table
  from `output/stock_proposal/stock_proposal.md`, and only after a yes run `adopt-stocks --from ../output/stock_proposal --yes`,
  then `harness.py run`. Caps are placeholders — say so.

## Making changes (ask first for anything on the `must_ask_first` list)

| Change | Edit | Then |
|---|---|---|
| New design | `input/design.csv` (+ `experiment.yaml › components`, `current_design`) | `harness.py run` |
| Stock concentration / new stock | `input/stock_*_S1.csv` (+ `components`) | `harness.py run` |
| A limit (volumes, min transfer, selection policy) | `profiles/<name>.yaml › params` AND `experiment.yaml › limits` | `harness.py check`, `pytest tests -q`, `run` |
| New component | design column + both stock CSVs + `experiment.yaml › components` | `run` |
| Engine/pipeline code | the `.py` + a test in `tests/` | `pytest tests -q`, `run` |

## Never
Hand-edit `output/*` or generated `input/*`; loosen a tolerance to pass; delete a check; invent `TODO` values;
claim a flagged run is clean; run anything on the robot.
