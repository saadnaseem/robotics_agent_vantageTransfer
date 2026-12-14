# Validation — 001-yaml-harness

> Status: approved · Last updated: 2026-10-05
> Pre-approved with plan (“approve all”). Fill verdicts during Phase C.

## 1. Definition of done
- [x] All task groups in `plan.md` complete.
- [x] Every matrix row has a verdict with evidence.
- [x] `pip install -r pipeline/requirements.txt && pytest` passes.
- [x] Mini profile `--stage all` succeeds without editing pipeline for the cycle.
- [x] Out-of-scope confirmation passes.
- [x] README documents input → pipeline → output + profile usage.

⚠ accepted exception: full `profiles/media-opt.yaml` + current aggressive `input/design.csv` fails Stage 2 volume fit (pre-existing design/stock infeasibility). Harness correctly exits non-zero; e2e proof uses `profiles/media-opt-mini.yaml`.

## 2. Traceability matrix
| ID | Requirement (short) | Task group | Check | Type | Verdict | Evidence |
|---|---|---|---|---|---|---|
| FR-001 | Load profile from path | TG-01, TG-05 | CK-01 | automated | ✅ | pytest + run_harness |
| FR-002 | Profile declares I/O/params/limits | TG-01 | CK-01 | automated | ✅ | test_profile_schema |
| FR-003 | Reject bad/unknown fields | TG-01 | CK-02 | automated | ✅ | test_FR_003_* |
| FR-004 | Stage 1 from profile | TG-03 | CK-03 | automated | ✅ | mini e2e Stage 1 |
| FR-005 | Stage 2 worklists+manifest | TG-04 | CK-04 | automated | ✅ | mini e2e Stage 2 |
| FR-006 | Stage 3 optimized files | TG-04 | CK-04 | automated | ✅ | mini e2e Stage 3 |
| FR-007 | Documented zero-edit sequence | TG-05 | CK-05 | manual | ✅ | README + mini `--stage all` |
| FR-008 | Abort if component missing | TG-03 | CK-06 | automated | ✅ | test_stage1_validation |
| FR-009 | Abort if not diluteable | TG-03 | CK-07 | automated | ✅ | test_stage1_validation |
| FR-010 | Chemistry validation suite | TG-06 | CK-08 | automated | ✅ | mini ALL CHECKS PASSED |
| FR-011 | pytest schema+helpers+chemistry | TG-02, TG-06 | CK-09 | automated | ✅ | `pytest -q` 14 passed |
| FR-012 | README I/O + profile + sdd | TG-07 | CK-10 | manual | ✅ | README updated |
| FR-013 | Media-opt layout rules | TG-03 | CK-08 | automated | ✅ | chemistry layout checks |
| FR-014 | Manifest profile+fingerprints | TG-04 | CK-11 | automated | ✅ | test_manifest / e2e |
| NFR-001 | Full cycle < 5 min | TG-04 | CK-12 | measured | ✅ | mini ~1s; media-opt Stage1+2 ~1.3s |
| NFR-002 | pytest < 60 s | TG-02 | CK-09 | measured | ✅ | 0.77s |
| NFR-003 | ≤1% conc error | TG-06 | CK-08 | automated | ✅ | mini chemistry |
| NFR-004 | Python ≥3.11 docs | TG-07 | CK-10 | manual | ✅ | README |
| CON-001 | CLI/files only | TG-01 | CK-10 | manual | ✅ | no UI/DB |
| CON-002 | Vantage xlsx only | TG-04 | CK-04 | automated | ✅ | optimized xlsx |
| CON-003 | Reuse engine | TG-02, TG-04 | CK-08 | automated | ✅ | media_transfer unchanged algorithm |
| CON-004 | No instrument rule engine | TG-05 | CK-13 | manual | ✅ | limitations list only |
| CON-005 | PyYAML+pytest deps only | TG-01 | CK-14 | manual | ✅ | requirements.txt |

## 3. Automated checks
### CK-01 — valid profile loads
- Covers: FR-001, FR-002
- Command: `pytest tests/test_profile_schema.py -q`
- Expected: accept `profiles/media-opt.yaml`

### CK-02 — schema reject
- Covers: FR-003
- Command: `pytest tests/test_profile_schema.py -q -k reject`
- Expected: missing/unknown field raises with field name

### CK-03 — Stage 1
- Covers: FR-004, FR-013
- Command: `python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage 1`
- Expected: layout artifacts written; exit 0

### CK-04 — Stage 2–3
- Covers: FR-005, FR-006, CON-002
- Command: `python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage 2` then `--stage 3`
- Expected: worklists, deck maps, `*_optimized.xlsx`

### CK-05 — full harness path
- Covers: FR-007
- Command: README sequence / `--stage all`
- Expected: exit 0, no hand-edits to params in py files

### CK-06 / CK-07 — Stage 1 aborts
- Covers: FR-008, FR-009
- Command: `pytest tests/test_stage1_validation.py -q`
- Expected: missing component / infeasible target abort

### CK-08 — chemistry
- Covers: FR-010, FR-013, NFR-003, CON-003
- Command: `pytest tests/test_chemistry.py -q` and/or `python pipeline/test_worklist.py`
- Expected: ALL CHECKS PASSED / pytest green

### CK-09 — pytest suite
- Covers: FR-011, NFR-002
- Command: `pytest -q`
- Expected: exit 0 in < 60 s

### CK-10 — README
- Covers: FR-012, NFR-004, CON-001
- Manual: inputs, outputs, stages, profile, Python ≥3.11, `sdd/` linked

### CK-11 — manifest
- Covers: FR-014
- Command: inspect `output/run_manifest.json` after Stage 2
- Expected: `profile.id`, params, input sha256s

### CK-12 — timing
- Covers: NFR-001
- Command: time `--stage all`
- Expected: < 300 s

### CK-13 / CK-14 — scope/deps
- Covers: CON-004, CON-005
- Manual: no rule engine; requirements.txt only adds PyYAML+pytest (+ existing pins)

## 4. Manual verification script
1. Wipe generated `output/*` (keep README) and generated input layouts.
2. `pip install -r pipeline/requirements.txt`
3. `python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage all`
4. Confirm optimized xlsx count matches plates; `run_manifest.json` has profile id.
5. `pytest -q`

## 5. Non-functional verification
| NFR | Tool | Threshold | Result |
|---|---|---|---|
| NFR-001 | time | < 5 min | ⬜ |
| NFR-002 | pytest | < 60 s | ⬜ |
| NFR-003 | chemistry | ≤1% | ⬜ |
| NFR-004 | README | ≥3.11 stated | ⬜ |

## 6. Edge-case checks
| Case | Check | Expected |
|---|---|---|
| unknown YAML key | CK-02 | reject |
| missing stock / component | CK-06 | abort |
| target ≥ stock | CK-07 | abort |
| missing optimized | CK-08 | fail |

## 7. Regression protection
| Behaviour | Check |
|---|---|
| Dilution / column chains / optimizer | CK-08 |
| Layout rules (reps, controls, row B) | CK-08 / Stage 1 |

## 8. Human review checklist
- [ ] No secrets in YAML
- [ ] Error messages name fields/components
- [ ] No dead debug code
- [ ] Out-of-scope not built

## 9. Out-of-scope confirmation
- [x] No instrument catalog/rule engine
- [x] No LIMS/DoE/UI/live robot
- [x] No multi-vendor exporter
- [x] No hosted CI required

## 10. Sign-off
| Role | Who | Evidence | Date |
|---|---|---|---|
| Owner | user | matrix + check output |  |
