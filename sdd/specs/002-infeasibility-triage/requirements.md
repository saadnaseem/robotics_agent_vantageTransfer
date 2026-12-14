# Requirements — 002-infeasibility-triage

> Status: approved · Approved by: user · Last updated: 2026-10-05
> Behaviour of the **agent + harness** when a design cannot be dispensed. ≤ ~1200 words.

## 1. Summary

When Stage 2 / chemistry / volume checks show wells that do not fit in `well_volume − fixed_base`, the operator (AI agent) follows a **fixed ladder**: (1) attempt bounded design/stock repair via feasibility tooling, (2) if still stuck, ask the user whether to change profile params (e.g. `well_volume`) or design/stocks, (3) if neither path solves it, **fail loud** and stop — never silently overfill or hand-edit worklists.

## 2. Mission & roadmap link

- Mission: correctness first; fail loud; agent-operable; contract over code.
- Roadmap: Phase 1.5 / follow-on to `001-yaml-harness`; reuses `pipeline/feasibility.py` and `experiment.yaml › failure_triage` / `autonomy`.

## 3. User stories

### US-001 — Agent triages overflow
As an `AI coding agent` I want an ordered triage ladder for volume-infeasible designs so that I repair what I may, ask for scientific tradeoffs, and otherwise stop without inventing a fix.

### US-002 — Scientist keeps control of science
As an `experimental scientist` I want the agent to ask before changing well volume, stock tiers, or design concentrations so that practice-data experiments are not silently altered.

## 4. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | WHEN Stage 2 reports unclean plates, volume overflow, or validation fails volume conservation THE agent SHALL enter the infeasibility triage ladder (not regenerate blindly). | must |
| FR-002 | THE harness or agent SHALL first run the existing feasibility analysis (`pipeline/feasibility.py` / equivalent) and produce or refresh `output/design_repair_report.{md,json}` (or profile-scoped equivalent). | must |
| FR-003 | WHILE repair iterations remain within the configured bound THE system SHALL attempt stock-tier / selection repair that does **not** edit `design.csv` or stock CSVs unless the user approved an edit. | must |
| FR-004 | IF feasibility reports remaining infeasible conditions THEN THE agent SHALL ask the user in **Round A** first, leading with repair of targets and/or stocks (and may offer partial exclude+flag or leave fail-loud). | must |
| FR-004b | IF Round A changes were applied and Stage 2 or chemistry validation still fail THEN THE agent SHALL ask **Round B**, leading with raising `well_volume` or other profile params (only with approval), and may again offer leave fail-loud / partial. | must |
| FR-005 | IF the user declines further changes OR repairs still do not clear infeasibility THEN THE harness SHALL remain fail-loud (non-zero exit; no “ready for robot”) and SHALL document the blockage. | must |
| FR-006 | THE agent SHALL NOT hand-edit worklists, deck maps, or manifests to pass checks. | must |
| FR-007 | THE agent SHALL NOT change `well_volume`, `min_transfer_volume`, `dead_volume`, stock concentrations, or `design.csv` without explicit user approval (`autonomy.must_ask_first`). | must |
| FR-008 | WHEN using practice/full profiles THE default after exhausted triage SHALL be leave-as-is fail-loud until the user chooses a scientific fix. | must |
| FR-009 | THE triage ladder SHALL be documented in `experiment.yaml › failure_triage`, `CLAUDE.md`, and the run-robotics-agent skill so any agent loads the same policy. | must |

## 5. Non-functional requirements

| ID | Requirement | Threshold | Measured by |
|---|---|---|---|
| NFR-001 | Feasibility report for current media-opt design | Completes in < 60 s | wall clock |
| NFR-002 | Agent ask rounds after Step 1 fails | Round A then Round B only if needed; ≤5 options each | skill / CLAUDE text |

## 6. Constraints

| ID | Constraint | Source |
|---|---|---|
| CON-001 | Reuse `feasibility.py`; do not rewrite dilution engine. | CON-003 from 001 / R20 |
| CON-002 | Practice data may be deliberately infeasible; harness must stay usable via mini fixture. | ADR-003 |
| CON-003 | Param changes are scientific tradeoffs — never auto-applied. | experiment.yaml autonomy |

## 7. Interfaces & data

**Triage ladder (normative order)**

```
Step 0  Detect: Stage2 unclean | validate_config volume-infeasible | test_worklist volume fail
Step 1  ANALYZE: run feasibility.py → design_repair_report (no silent design edits)
Step 2  REPAIR (allowed without ask): regenerate with budget stock_selection / exclude+flag
        only if already permitted by resolved OQ-7/OQ-9 and profile params
Step 3  ASK Round A (lead): repair targets/stocks (a/b); optional (d) partial / fail-loud
Step 4  APPLY Round A if approved → rerun from Stage 1
Step 5  IF still infeasible → ASK Round B (lead): raise well_volume / profile params (c); optional (d)
Step 6  APPLY Round B if approved → rerun from Stage 1
Step 7  IF still infeasible OR user declines → FAIL LOUD; stop; no bench-ready claim
```

## 8. Flows

**Happy (repair works):** detect → feasibility → budget selection / flags clear → Stages 2–3 + validate pass.

**Ask path:** detect → feasibility still red → ask user → apply approved change → rerun.

**Stop path:** detect → feasibility / ask decline / repair ineffective → fail loud + report.

## 9. Edge cases

| Case | Behaviour | Req |
|---|---|---|
| Mini fixture (fits) | No triage; normal run | — |
| Regenerating alone | Does not clear overflow → do not loop forever | FR-001, FR-008 |
| User says “raise well_volume” | Edit profile YAML only after confirmation; log ADR if material | FR-004, FR-007 |
| User says “leave as-is” | Stop; document | FR-005, FR-008 |

## 10. Reuse

| What | Path |
|---|---|
| Feasibility / repair report | `pipeline/feasibility.py` |
| Volume ranking | `pipeline/check_volumes.py` |
| Failure taxonomy | `experiment.yaml › failure_triage` |
| Autonomy | `experiment.yaml › autonomy`, `CLAUDE.md` |
| Harness entry | `pipeline/run_harness.py`, `pipeline/harness.py` |

## 11. Out of scope

- Auto-editing `design.csv` without approval
- Live robot / LIMS
- Full unification of `experiment.yaml` vs `profiles/*.yaml` (separate sync feature)
- Inventing new stock chemistry values

## 12. Decisions

| Decision | Why | Rejected |
|---|---|---|
| Ordered ladder: analyze → constrained repair → ask Round A (targets/stocks) → ask Round B (well_volume) → fail-loud | Matches user policy | Auto-raise well_volume first; single ask dumping all options |
| Ask before param/design edits | Scientific control | Agent silently “fixes” practice data |

## 13. Assumptions

- [ASSUMED: OQ-7/OQ-9 remain: sub-min allowed+flagged; bounded feasibility iterations then exclude/flag]
- [ASSUMED: practice full design may stay red until user chooses a fix]

## 14. Open questions

| Question | Owner | Needed by |
|---|---|---|
| Preferred default when asking: scale targets vs raise well_volume? | User | **Resolved:** Round A = repair targets/stocks; Round B (if still failing) = lead with raise well_volume |

## Changelog

- 2026-10-05 — draft from user triage policy for practice data.
