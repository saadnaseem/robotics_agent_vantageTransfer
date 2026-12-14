# Requirements — 003-stock-suggest-from-design

> Status: approved · Approved by: user (2026-10-07) · Last updated: 2026-10-07
> **After a design exists**: read `input/design.csv`, propose HIGH/LOW stock concentrations that make the
> actual design dispensable, verified with the engine's own per-well fit check. Builds on 004.

## 1. Summary

`suggest_stocks.py` reads the concrete design (final concentrations per condition), starts from the
004 range-based plan (ranges = observed min/max per component in `design.csv`, solubility caps from
`input/components.csv`), and then runs a **bounded number of improvement rounds** that adjust stock
concentrations to minimise, in order: excluded wells → sub-minimum transfers → total sub-minimum
shortfall → change from the user's current stocks. Every candidate is scored with
`feasibility.plan_well` (the exact check the engine uses), so the proposal's numbers match what a
harness run will produce. Output: `output/stock_proposal.csv` (+ plate CSVs + report) for the scientist
to approve. It never overwrites `input/stock_*_S1.csv`.

## 2. Mission & roadmap link
- Mission: correctness first; fail loud; ask before science changes.
- Roadmap: Phase 1.5 "Stock planning" (with 004). Turns the triage ladder's Round A option (b) "change
  stocks" from a manual calculation into a reviewed proposal.

## 3. User stories
- **US-001** As a *scientist* with a finished design, I get stock concentrations that make every (or as
  many as possible) well dispensable, so I do not lose conditions to overflow.
- **US-002** As an *AI agent* in triage Round A, I can show the user a concrete stock change with its
  measured effect ("excluded wells 24 → 0, sub-min 20 → 4") before asking for approval.
- **US-003** As a *scientist*, I can compare the proposal with my current stocks side by side.

## 4. Functional requirements
| ID | Requirement | Priority |
|---|---|---|
| FR-001 | THE tool SHALL read `design.csv` (components = all columns except `Condition_ID`, `is_control`), the current stock CSVs (baseline), and `input/components.csv` for `Max Stock Conc` (optional; missing = no cap, flagged). | must |
| FR-002 | THE tool SHALL score any stock set by running `feasibility.plan_well` on every design condition with the profile's `well_volume`, `fixed_base_volume`, `min_transfer_volume`, `hard_min_transfer_volume`, `allow_sub_min_transfers`, and SHALL report: excluded conditions/wells, sub-min transfers, water top-ups < min, worst well total. | must |
| FR-003 | THE tool SHALL score (a) the user's current stocks (baseline) and (b) the 004 range plan seeded from the design's observed ranges. | must |
| FR-004 | THE tool SHALL run at most `max_rounds` (default 5) improvement rounds; each round adjusts one component's HIGH or LOW stock along a log grid (×/÷ 1.25, 1.5, 2, 3 …) within `[Cmax_i, cap_i]` for HIGH and below HIGH for LOW, keeping the move that most improves the lexicographic score; it SHALL stop early when a round brings no improvement. | must |
| FR-005 | THE tool SHALL respect solubility caps and the rule "every target < its strongest stock" (the build_design feasibility rule). | must |
| FR-006 | IF the best proposal still leaves excluded wells THEN THE tool SHALL say so prominently (status PARTIAL), list them, and state what else would be needed (raise well_volume to X µL / cut targets by Y %), and then stop — no further iterations (user policy: try a few rounds, flag, move on). | must |
| FR-007 | THE tool SHALL write `output/stock_proposal.csv` (Component, current_high, current_low, proposed_high, proposed_low, cap, change_reason), `output/stock_proposal/stock_high_S1.csv` + `stock_low_S1.csv` (seed schema; same wells as the current files where possible), `stock_proposal.md` (baseline vs proposal score table) and `.json`. | must |
| FR-008 | THE tool SHALL NEVER modify `input/` files. Adoption is `python harness.py adopt-stocks --from output/stock_proposal` which shows the diff, requires `--yes`, archives the current stock CSVs, copies the proposal, and reminds to update `experiment.yaml › components`. | must |
| FR-009 | THE harness SHALL expose `python harness.py suggest-stocks`; the feasibility report SHALL mention it when wells are excluded. The `run` cycle SHALL NOT call it automatically (proposal ≠ decision). | must |
| FR-010 | THE proposal's predicted excluded/sub-min counts SHALL equal what `harness.py run` produces after adoption (same check, same params). | must |

## 5. Non-functional requirements
| ID | Requirement | Threshold | Measured by |
|---|---|---|---|
| NFR-001 | Runtime on DBTL3 (101 conditions × 10 components, 5 rounds) | < 60 s | wall clock |
| NFR-002 | Deterministic | same inputs → same proposal | test |
| NFR-003 | Proposal never worse than baseline | score(proposal) ≤ score(baseline) | test |

## 6. Constraints
| ID | Constraint | Source |
|---|---|---|
| CON-001 | Use `feasibility.plan_well` as the only fit check (no second implementation). | ADR-006 |
| CON-002 | Never overwrite user inputs; adoption is explicit. | CLAUDE.md |
| CON-003 | Bounded rounds; then flag and move on. | user policy (OQ-9) |
| CON-004 | Depends on 004's `stock_planner` for the initial plan and CSV schema helpers. | 004 |

## 7. Interfaces & data
- Inputs: `input/design.csv`, `input/stock_{high,low}_S1.csv`, `input/components.csv` (caps; optional), profile params.
- Params (`experiment.yaml › stock_planner`): `max_rounds` 5, `step_factors` [1.25, 1.5, 2, 3], `sig_figs` 3, `prefer_current` true.
- Outputs: `output/stock_proposal.csv`, `output/stock_proposal/{stock_high_S1.csv, stock_low_S1.csv, stock_proposal.md, stock_proposal.json}`.
- Score (lexicographic, lower is better): (excluded wells, sub-min transfers, sub-min shortfall µL, water top-ups < min, #changed stocks).

## 8. Flows
- **Improve:** baseline (24 excluded) → seed plan → rounds → proposal (e.g. 0 excluded) → user reviews → `adopt-stocks --yes` → `harness.py run`.
- **Partial:** rounds exhausted, wells still excluded → PARTIAL report with remaining remedies → user decides (Round A/B of the triage ladder).
- **Already fine:** baseline has 0 excluded and 0 sub-min → "current stocks are fine", no proposal files marked adoptable.

## 9. Edge cases
| Case | Behaviour | Req |
|---|---|---|
| No `components.csv` | Run with no caps; every proposed stock flagged "cap unknown — confirm solubility" | FR-001 |
| Component only on one tier | Propose a second tier only if it improves the score | FR-004 |
| Dense recipe (sum at HIGH > budget even at caps) | Cannot be fixed by stocks → PARTIAL, recommend well_volume / target cut | FR-006 |
| Control condition infeasible | Highlight first (it FAILs the harness flag policy) | FR-006 |

## 10. Reuse
| What | Path |
|---|---|
| Per-well fit check | `pipeline/feasibility.py › plan_well, tiers_from_lookup` |
| Range-based initial plan, CSV writers | `pipeline/stock_planner.py` (004) |
| Stock reader | `media_transfer.load_seed_plate`, `build_stock_lookup` |
| Archive helper | `harness.archive_outputs` pattern |

## 11. Out of scope
Changing `design.csv` targets (that is the separate Round A option (a) / feasibility proposal), adding a third tier, cost optimisation, live robot.

## 12. Decisions
| Decision | Why | Rejected |
|---|---|---|
| Greedy coordinate search on a log grid, bounded rounds | small (10 comps × 2 tiers × ~8 moves = 160 evaluations/round), deterministic, explainable | black-box optimiser (scipy) — new dependency, less explainable |
| Lexicographic score | matches the harness verdict priorities | weighted sum (hides trade-offs) |

## 13. Assumptions
- [ASSUMED: changing a stock concentration does not change source-plate layout rules (same wells)]
- [ASSUMED: caps in `components.csv` use the same units as `design.csv`]

## 14. Open questions
| Question | Owner | Needed by |
|---|---|---|
| Solubility caps for the 10 DBTL3 components | user | first real run |
| Prefer fewer stock changes over fewer sub-min transfers? (score order) | user | TG-03 |

## Changelog
- 2026-10-07 — approved by user; caps = placeholders; built.
- 2026-10-07 — draft from user request (`suggest_stocks.py`).
