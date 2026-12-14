# Validation — 002-infeasibility-triage

> Status: approved · Last updated: 2026-10-05

## 1. Definition of done
- [x] Ladder documented in experiment.yaml, CLAUDE.md, skill, README, sdd/002
- [x] Stage 2 runs constrained budget retry; writes feasibility report on exclude/partial
- [x] Ask order: Round A targets/stocks → Round B well_volume
- [x] `profiles/media-opt.yaml` uses budget + allow_sub_min (OQ-7/OQ-9)
- [x] Full media-opt `--stage all` + mini e2e + pytest green

## 2. Traceability
| ID | Check | Verdict | Evidence |
|---|---|---|---|
| FR-001 | unclean → triage path | ✅ | run_stage2 |
| FR-002 | analyze_profile writes report | ✅ | test_FR_002 + Stage 2 |
| FR-003 | constrained budget retry | ✅ | stock_selection=budget retry / profile |
| FR-004/004b | Round A then B in docs | ✅ | CLAUDE / yaml / skill |
| FR-005–008 | fail-loud / no hand-edit | ✅ | docs + exit codes |
| FR-009 | contracts updated | ✅ | files listed |
| NFR-001 | feasibility < 60s | ✅ | within Stage 2 wall clock |

## 3. Evidence commands
```bash
pytest -q                                          # 15 passed
python pipeline/run_harness.py --profile profiles/media-opt-mini.yaml --stage all
python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage all
# → ALL CHECKS PASSED (may NOTE excluded wells / sub-min flags — review before bench)
```

## 4. Out-of-scope confirmation
- [x] No auto well_volume bump without ask
- [x] No silent design.csv edit
