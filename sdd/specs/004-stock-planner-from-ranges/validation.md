# Validation — 004-stock-planner-from-ranges

> Status: approved · Last updated: 2026-10-07

## 1. Definition of done
- [x] Parity: `tests.html` vectors ported (reachableRange, volumeFor, suggestStocks, coverage, parseCSV, buildPlateCSV, fmtNum) and passing
- [x] Budget: plans satisfy Σ worst-case ≤ budget·headroom, or are BEST_EFFORT / INFEASIBLE with remedies
- [x] Solubility clipping and coverage gaps reported per component
- [x] Output CSVs load with `media_transfer.load_seed_plate` (row A high, row C low, existing deck positions kept)
- [x] `plan-stocks` never writes to `input/`; `adopt-stocks` dry-run by default, `--yes` archives first
- [x] `harness.py check` and `pytest tests -q` green (101 passed)
- [ ] Solubility caps filled in (placeholders today — user)

## 2. Traceability
| ID | Check | Verdict | Evidence |
|---|---|---|---|
| FR-001 | parser aliases / comments / BOM / quotes | ✅ | `test_parser_cases`, `test_github_example_files_parse` |
| FR-002 | algorithm parity with core.js | ✅ | `test_crossover_is_geometric_mean_and_matches_core_js_formula`, single/point cases |
| FR-003 | clipping + gaps | ✅ | `test_cap_clip_warns_and_leaves_gap`, `test_caps_respected_and_infeasible_reports_remedy` |
| FR-004 | shared budget | ✅ | `test_shared_budget_is_what_the_browser_tool_misses`, `test_budget_fits_and_every_component_covered` |
| FR-005 | infeasible → remedies | ✅ | INFEASIBLE / BEST_EFFORT reports (DBTL3 ranges → BEST_EFFORT, needs well_volume ≥ 1709 µL for full coverage) |
| FR-006 | rounding keeps coverage | ✅ | `test_rounding_keeps_coverage_and_three_sig_figs` |
| FR-007 | output files/schema | ✅ | `test_written_files_load_in_the_engine_and_stale_files_are_removed` |
| FR-008 | inputs untouched; adopt explicit | ✅ | `test_adoption_round_trip_matches_prediction` (dry run leaves input unchanged) |
| FR-009 | > 12 components rejected | ✅ | `test_more_than_twelve_components_or_duplicates_rejected` |
| FR-010 | CLI + harness command | ✅ | `harness.py plan-stocks`, `python stock_planner.py` |
| FR-011 | parity | ✅ | Part-1 tests |

## 3. Evidence commands
```bash
python -m pytest tests/test_stock_planner.py -q
cd pipeline && python harness.py plan-stocks          # DBTL3 ranges → BEST_EFFORT (caps unknown)
```

## 4. Notes
- DBTL3 ranges at the worst-case corner need 1529 µL with two stocks per component at ≥ 10 µL; the well offers 1161 µL
  (with 10 % headroom) → BEST_EFFORT. The real design is far less demanding — see spec 003.

## 5. Opus review (2026-10-07) — fixed
- Missing stock tier poisoned the vectorised score (NaN) → zeroed before arithmetic; regression test.
- `adopt-stocks` now all-or-nothing: both files validated (header, positive, unique wells/components, same component set),
  archived together with experiment.yaml, replaced atomically, config re-checked, rolled back on any failure.
- Proposed plates never reuse a well (kept positions + first free well); duplicates rejected.
- Single-stock components written as LOW = HIGH everywhere (no missing LOW rows).
- Best-effort plans keep a binding cap exactly (no top gap), 2 % margin so stocks round cleanly, budget re-checked.
- Excluded controls rank worst in the search score (they FAIL the harness flag policy).
- experiment.yaml sync edits only the two values per line (other keys kept), plain-decimal numbers; components_file setting honoured.
