# Plan — 003-stock-suggest-from-design

> Status: approved · Approved by: user (2026-10-07) · Last updated: 2026-10-07
> Depends on 004 (`pipeline/stock_planner.py`). Build after 004 TG-01–03.

## 1. Approach
`pipeline/suggest_stocks.py` = scorer + bounded search. **Scorer:** build `tiers` for a candidate stock
set and run `feasibility.plan_well` for every design condition (the engine's own check) → lexicographic
score. **Seeds:** (a) current stocks, (b) 004 plan from the design's observed ranges + caps. **Search:**
coordinate descent on a log grid — for each component and tier, try ×/÷ step factors within bounds, keep
the single best improving move per round; ≤ `max_rounds`; stop when no move improves. **Report** baseline
vs best and, if still PARTIAL, the remaining remedies from `feasibility.run_iterations`.

- Rationale: reuses the exact fit check (proposal numbers = harness numbers); small search space; explainable moves ("raise sulfate HIGH 270 → 540 mM: −16 excluded wells").
- Rejected: scipy optimisers (dependency, non-explainable), editing design targets (different decision).

## 2. Constitution compliance
No new deps; never overwrite inputs; bounded effort then flag (user policy). Deviation: none.

## 3. Files to touch
| Action | Path | Reason |
|---|---|---|
| create | `pipeline/suggest_stocks.py` | scorer, search, report, CLI |
| create | `tests/test_suggest_stocks.py` | scorer = engine, monotone, bounded, caps, determinism |
| modify | `pipeline/harness.py` | `suggest-stocks` command (adopt shared with 004) |
| modify | `pipeline/feasibility.py` | report line pointing to `suggest-stocks` when wells excluded |
| modify | `experiment.yaml`, `docs/harness_guide.md`, `CLAUDE.md`, skill, README | triage Round A (b) now = run `suggest-stocks`, review, adopt |
| modify | `sdd/product/roadmap.md`, `decisions.md` | Phase 1.5; ADR-007 (shared with 004) |

## 4. Data & contract changes
Reads `input/components.csv` (from 004) for caps; writes `output/stock_proposal.csv` + `output/stock_proposal/`.
No profile change. Rollback: delete module + command.

## 5. Task groups

### TG-01 — Scorer   [S]   [FR-002, FR-003, FR-010, CON-001]
- **Objective:** `score(stocks, design, params) -> Score` using `feasibility.plan_well` per condition; count wells as conditions × replicates/plates from the profile layout; include water top-ups < min.
- **Acceptance:** score of the current DBTL3 stocks reproduces the harness numbers (24 excluded wells; sub-min counts as in `flags.csv`).
- **Verify:** `pytest -k scorer -q`
- [x] complete

### TG-02 — Seeds + bounds   [S]   [FR-001, FR-005]
- **Objective:** baseline seed from `input/stock_*`; plan seed from `stock_planner` on observed ranges; bounds HIGH ∈ [max target·(1+ε), cap], LOW < HIGH and ≥ smallest target·(1+ε); caps from `components.csv` (missing → uncapped + flagged).
- **Acceptance:** no candidate violates "target < strongest stock" or a cap.
- [x] complete

### TG-03 — Bounded search   [M]   [FR-004, FR-006, NFR-001–003]
- **Objective:** coordinate descent, `max_rounds` (5), step factors [1.25, 1.5, 2, 3], best-improving move per round, early stop; final 3-sig-fig rounding re-scored.
- **Acceptance:** score(best) ≤ score(baseline); deterministic; < 60 s on DBTL3; PARTIAL path lists remaining excluded conditions + well_volume / target-cut remedies.
- **Verify:** `pytest -k search -q`; timing on DBTL3
- [x] complete

### TG-04 — Outputs + harness command   [S]   [FR-007, FR-008, FR-009]
- **Objective:** write `stock_proposal.csv`, plate CSVs (keep current well positions), `.md` (baseline vs proposal table, per-move log), `.json`; `harness.py suggest-stocks`; adoption via 004's `adopt-stocks`; feasibility report hint.
- **Acceptance:** inputs untouched; after `adopt-stocks --yes` + `harness.py run`, excluded/sub-min counts equal the proposal's prediction (FR-010).
- **Verify:** e2e on a temp project copy
- [x] complete

### TG-05 — Docs, contracts, validation   [S]   [all]
- **Objective:** triage ladder Round A(b) text → "run suggest-stocks, review, adopt"; validation.md filled; Opus review.
- [x] complete

## 6. Coverage check
| Requirement | TG |
|---|---|
| FR-001, FR-005 | TG-02 |
| FR-002, FR-003, FR-010 | TG-01, TG-04 |
| FR-004, FR-006 | TG-03 |
| FR-007–009 | TG-04 |

## 7. Risks
| Risk | Mitigation |
|---|---|
| Unknown caps → proposes impossible stocks | report flags every uncapped stock; user supplies caps |
| Dense recipes unfixable by stocks | PARTIAL with explicit remedies; stop (no endless rounds) |
| Local optimum | two seeds (current + planner); report both scores |
