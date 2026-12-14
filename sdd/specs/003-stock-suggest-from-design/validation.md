# Validation — 003-stock-suggest-from-design

> Status: approved · Last updated: 2026-10-07

## 1. Definition of done
- [x] Scorer reproduces harness counts on current DBTL3 stocks (24 excluded wells, 20 sub-min transfers)
- [x] Proposal never worse than baseline; deterministic; ≤ max_rounds; 4.6 s on DBTL3 (< 60 s)
- [x] Caps and "target < strongest stock" respected
- [x] PARTIAL path flags remaining conditions + remedies and stops
- [x] Inputs untouched; adoption explicit (`adopt-stocks --yes`, archived to `output/archive_inputs/`)
- [x] After adoption, `harness.py run` matches the predicted counts (round-trip test)
- [x] `harness.py check` and `pytest tests -q` green (101 passed)
- [ ] Solubility caps filled in (placeholders today — user)

## 2. Traceability
| ID | Check | Verdict | Evidence |
|---|---|---|---|
| FR-001 | inputs read; caps optional + flagged | ✅ | report "caps are placeholders"; validate_config warns |
| FR-002 | scorer = plan_well | ✅ | `test_vectorised_scorer_equals_engine_rule_on_real_design` + random stocks |
| FR-003 | baseline + plan seeds scored | ✅ | report "start …" lines |
| FR-004 | bounded search, early stop | ✅ | `test_bounds_and_determinism_and_never_worse` |
| FR-005 | caps / dilution rule | ✅ | `test_caps_are_respected`, bounds check |
| FR-006 | PARTIAL path | ✅ | report section + remedies (feasibility advice) |
| FR-007 | output files | ✅ | `output/stock_proposal.csv`, `output/stock_proposal/` |
| FR-008 | adoption explicit | ✅ | round-trip test (dry run unchanged; `--yes` archives) |
| FR-009 | harness command; not auto-run | ✅ | `harness.py suggest-stocks`; `run` does not call it |
| FR-010 | prediction = harness result | ✅ | `test_adoption_round_trip_matches_prediction` |

## 3. Result on DBTL3 (2026-10-07)
| | Excluded wells | Sub-min transfers | Stocks changed |
|---|---|---|---|
| Current stocks | 24 | 20 | 0 |
| Proposal | 0 | 0 | 2 (sulfate HIGH 270→540 mM, mgso4 HIGH 3.3→4.12 mM) |

Not adopted — scientist decision (and caps unconfirmed).

## 5. Opus review (2026-10-07) — fixed
- Missing stock tier poisoned the vectorised score (NaN) → zeroed before arithmetic; regression test.
- `adopt-stocks` now all-or-nothing: both files validated (header, positive, unique wells/components, same component set),
  archived together with experiment.yaml, replaced atomically, config re-checked, rolled back on any failure.
- Proposed plates never reuse a well (kept positions + first free well); duplicates rejected.
- Single-stock components written as LOW = HIGH everywhere (no missing LOW rows).
- Best-effort plans keep a binding cap exactly (no top gap), 2 % margin so stocks round cleanly, budget re-checked.
- Excluded controls rank worst in the search score (they FAIL the harness flag policy).
- experiment.yaml sync edits only the two values per line (other keys kept), plain-decimal numbers; components_file setting honoured.
