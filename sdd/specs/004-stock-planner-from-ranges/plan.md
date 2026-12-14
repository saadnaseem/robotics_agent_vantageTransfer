# Plan — 004-stock-planner-from-ranges

> Status: approved · Approved by: user (2026-10-07) · Last updated: 2026-10-07
> Build order: **004 first** (pure planner + CSV I/O), then 003 reuses it.

## 1. Approach
Port the GitHub planner's pure logic (`core.js`: `reachableRange`, `volumeFor`, `suggestStocks`,
`coverage`, `parseCSV`, `buildPlateCSV`) to `pipeline/stock_planner.py`, verified by porting the
`tests.html` cases. Then add what the browser tool lacks: the **shared well budget** (per-component
`Vmax_i` by water-filling against `well_volume − fixed_base`), preparable rounding, harness-schema
outputs, and a harness command. Pure functions first; I/O and CLI on top.

- Rationale: proven math stays identical (parity tests); the new budget step fixes the overflow class seen in DBTL3.
- Rejected: shelling out to Node; rewriting the math from scratch.

## 2. Constitution compliance
Python ≥ 3.11, no new deps, pytest, files-only, never overwrite inputs (ADR-002, ADR-006). Deviation: none.

## 3. Files to touch
| Action | Path | Reason |
|---|---|---|
| create | `pipeline/stock_planner.py` | port + budget + rounding + CLI |
| create | `tests/test_stock_planner.py` | parity + budget + edge cases |
| create | `tests/fixtures/stock_planner/*.csv` | GitHub `example_components.csv`, REE file, DBTL3 ranges |
| create | `input/components.csv` | DBTL3 components + ranges, `Max Stock Conc` = TODO placeholders |
| modify | `pipeline/harness.py` | `plan-stocks` and `adopt-stocks` commands |
| modify | `experiment.yaml` | `stock_planner` params block; file contract for `components.csv`, `output/stock_plan/` |
| modify | `pipeline/validate_config.py` | validate `stock_planner` block + `components.csv` vs design columns (warn) |
| modify | `docs/harness_guide.md`, `README.md`, `CLAUDE.md`, run skill | how to plan/adopt stocks |
| modify | `sdd/product/roadmap.md`, `decisions.md` | Phase 1.5 item; ADR-007 |

## 4. Data & contract changes
New user-owned input `input/components.csv`; new generated dir `output/stock_plan/`; new optional
`experiment.yaml › stock_planner` (`overlap`, `headroom`, `sig_figs`, `max_rounds`, `step_factors`). No profile schema change
(planner reads existing `params`). Rollback: delete the module/commands; nothing else depends on them.

## 5. Task groups

### TG-01 — Port core math + parser   [S]   [FR-001, FR-002, FR-003, FR-011, NFR-002]
- **Objective:** `reachable_range`, `volume_for`, `suggest_stocks`, `coverage`, `parse_components_csv` (aliases, `#`, BOM, CRLF, quoted commas).
- **Acceptance:** all ported `tests.html` vectors pass (parity within 1e-9); invalid inputs raise the same errors.
- **Verify:** `pytest tests/test_stock_planner.py -k parity -q`
- [x] complete

### TG-02 — Shared-budget allocation   [M]   [FR-004, FR-005]
- **Objective:** `allocate_volumes(components, budget, headroom, vmin, vmax_global)` → per-component `Vmax_i` by water-filling (equal shares; a component whose HIGH stock hits its cap needs `Cmax·Vf/cap` µL — give it that and re-share the rest); then call `suggest_stocks` with `Vmax_i`. If Σ of required volumes at caps > budget·headroom → INFEASIBLE with the minimum `well_volume` and per-component `Cmax` cuts that would fit.
- **Acceptance:** for every plan, Σ_i Cmax_i·Vf/CsHigh_i ≤ budget·headroom; DBTL3 ranges produce a feasible plan or an exact INFEASIBLE explanation.
- **Verify:** `pytest -k budget -q`
- [x] complete

### TG-03 — Rounding + outputs   [S]   [FR-006, FR-007, FR-009, CON-001]
- **Objective:** 3-sig-fig rounding that preserves coverage; write `stock_high_S1.csv` (row A) / `stock_low_S1.csv` (row C) via the same writer the harness reads; `stock_plan.{csv,md,json}`; > 12 components rejected.
- **Acceptance:** written files load with `media_transfer.load_seed_plate`; report lists bands, Vmax_i, worst-case µL, clipping, gaps.
- **Verify:** `pytest -k outputs -q`
- [x] complete

### TG-04 — CLI + harness commands   [S]   [FR-008, FR-010]
- **Objective:** `python stock_planner.py [--components …]`; `harness.py plan-stocks`; `harness.py adopt-stocks --from <dir> [--yes]` (diff → archive current stock CSVs → copy; refuses without `--yes`; never runs automatically).
- **Acceptance:** without `--yes` nothing in `input/` changes; with `--yes` the old files are in `output/archive/<ts>/inputs/`.
- **Verify:** `pytest -k adopt -q` on a temp project copy
- [x] complete

### TG-05 — Contracts + docs   [S]   [FR-008, CON-002]
- **Objective:** `experiment.yaml` (`stock_planner`, file contracts, autonomy: adopting stocks = must ask), `validate_config` checks, guide/README/CLAUDE/skill sections, roadmap row, ADR-007.
- **Acceptance:** `harness.py check` green; docs show plan → review → adopt → run.
- [x] complete

### TG-06 — Validation   [S]   [all]
- **Objective:** fill `validation.md`; run on GitHub example + REE + DBTL3 ranges; Opus review.
- [x] complete

## 6. Coverage check
| Requirement | TG |
|---|---|
| FR-001–003, FR-011 | TG-01 |
| FR-004–005 | TG-02 |
| FR-006–007, FR-009 | TG-03 |
| FR-008, FR-010 | TG-04, TG-05 |
| NFR-001–003 | TG-01, TG-06 |

## 7. Risks
| Risk | Mitigation |
|---|---|
| Worst-case corner too conservative (forces very strong stocks) | `headroom` param; 003 uses the real design instead of the corner |
| Unknown solubility → unrealistic HIGH stocks | caps are TODO placeholders; every uncapped stock flagged in the report |
