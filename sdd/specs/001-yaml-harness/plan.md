# Plan — 001-yaml-harness

> Status: approved · Last updated: 2026-10-05
> The **how & in what order**. Every task group cites requirement IDs; every requirement appears in ≥ 1 group (R15).

## 1. Approach

Add a shared **profile module** that loads/validates YAML against a fixed schema. Point Stage 1–3 runners at profile paths and params instead of hard-coded `INPUT`/`OUTPUT`/`PARAMS`. Keep `media_transfer.py` algorithm intact; only change how configuration and paths enter. Introduce `pytest` with unit tests first, then wrap/port chemistry checks from `test_worklist.py`. Ship a default `profiles/media-opt.yaml` and a thin CLI `pipeline/run_harness.py` that runs `all|1|2|3|validate`.

- Rationale: minimal risk to proven dilution math; contract lives outside Python; agents get one entrypoint.
- Rejected alternative: rewrite the engine as a package with plugins — too large for Phase 1 and violates CON-003.

## 2. Constitution compliance

- Conforms to `tech-stack.md`: Python ≥3.11, pip pins, PyYAML + pytest, local CSV/XLSX, no UI/DB/CI required.
- Deviation: none.

## 3. Files to touch

| Action | Path | Reason |
|---|---|---|
| create | `profiles/media-opt.yaml` | Default media-opt contract |
| create | `pipeline/profile.py` | Load + schema validate |
| create | `pipeline/run_harness.py` | CLI entrypoint |
| create | `tests/test_profile_schema.py` | FR-003 schema cases |
| create | `tests/test_helpers.py` | Pure helper unit tests |
| create | `tests/test_chemistry.py` | FR-010 via pytest (wrap/port) |
| create | `tests/fixtures/` (minimal design/stocks if needed) | Deterministic small runs |
| modify | `pipeline/requirements.txt` | Pin PyYAML, pytest |
| modify | `pipeline/build_design.py` | Read layout + paths from profile |
| modify | `pipeline/run_all_plates.py` | Paths/params from profile; keep manifest |
| modify | `pipeline/optimize_transfers.py` | Accept profile patterns / batch via harness |
| modify | `pipeline/test_worklist.py` | Callable from pytest; profile-aware paths |
| modify | `README.md` | Profile usage (already partly done; finish FR-012) |
| modify | `input/README.md` / `output/README.md` | Cross-link profile fields if needed |

## 4. Data & contract changes

- Schema delta: new YAML profile (see requirements §7); no DB.
- Migration: existing hard-coded runners remain usable during TG-03–04 by falling back to defaults **or** requiring `--profile` once CLI lands — prefer **require profile for `run_harness`**, keep legacy scripts working until TG-05 removes duplication.
- Backwards compatibility: legacy `python build_design.py` may keep module-level constants until TG-05; document preferred path as `run_harness`.
- Rollback: delete profile module/CLI; restore prior PARAMS/paths from git.

## 5. Task groups

### TG-01 — Profile schema + loader   [size: M]   [satisfies: FR-001, FR-002, FR-003, CON-001, CON-005]
- **Objective:** Define required YAML fields and load/validate into a typed dict/namespace.
- **Inputs:** `requirements.md` §7; `media_transfer.DEFAULT_PARAMS`.
- **Outputs:** `pipeline/profile.py`; `profiles/media-opt.yaml`; `tests/test_profile_schema.py`; pins in `requirements.txt`.
- **Acceptance:** Valid profile loads; missing/unknown fields raise `profile_invalid` with field name; media-opt YAML matches current DBTL defaults.
- **Verify:** `pytest tests/test_profile_schema.py -q`
- **Depends on:** —
- [x] complete

### TG-02 — Unit tests for pure helpers   [size: S]   [satisfies: FR-011, NFR-002, CON-003]
- **Objective:** Lock well/column parsing and at least one dilution/overflow helper before wiring.
- **Inputs:** `media_transfer.py` helpers (`parse_column`, `parse_row`, `format_well`, volume formulas as exposed).
- **Outputs:** `tests/test_helpers.py` (≥3 cases/helpers).
- **Acceptance:** pytest covers ≥3 pure helpers; suite < 60s together with TG-01.
- **Verify:** `pytest tests/test_helpers.py tests/test_profile_schema.py -q`
- **Depends on:** TG-01 (pytest installed)
- [x] complete

### TG-03 — Wire Stage 1 to profile   [size: M]   [satisfies: FR-004, FR-008, FR-009, FR-013]
- **Objective:** `build_design` reads design/stocks/layout from profile; keeps abort-before-write behaviour.
- **Inputs:** `pipeline/build_design.py`; profile layout fields.
- **Outputs:** modified `build_design.py` (profile argument or env from harness); tests for abort on missing component / infeasible target if not already covered.
- **Acceptance:** With `profiles/media-opt.yaml`, Stage 1 writes declared layout artifacts; bad design aborts with no layout write; same seed → same layout.
- **Verify:** `python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage 1` (or interim API) + assert files exist; negative fixture test.
- **Depends on:** TG-01
- [x] complete

### TG-04 — Wire Stage 2 + 3 + manifest   [size: L]   [satisfies: FR-005, FR-006, FR-014, NFR-001, CON-002, CON-003]
- **Objective:** Stage 2 uses profile params/paths and writes manifest with profile id + fingerprints; Stage 3 writes optimized files per patterns.
- **Inputs:** `run_all_plates.py`, `optimize_transfers.py`, `media_transfer.py`.
- **Outputs:** modified runners; harness invokes 2 then 3.
- **Acceptance:** Full Stage 2–3 from profile produces worklists, deck maps, manifest (profile id + sha256 inputs), optimized xlsx; wall clock < 5 min on current plate count.
- **Verify:** `python pipeline/run_harness.py --profile profiles/media-opt.yaml --stage 2` then `--stage 3` (or `--stage all` after Stage 1).
- **Depends on:** TG-03
- [x] complete

### TG-05 — CLI `run_harness` + zero-Python-edit path   [size: M]   [satisfies: FR-001, FR-007, CON-004]
- **Objective:** Single documented entrypoint runs `all|1|2|3|validate`; limitations listed in YAML are informational only (no rule engine).
- **Inputs:** wired stages; profile.
- **Outputs:** `pipeline/run_harness.py`; README command sequence.
- **Acceptance:** Fresh checkout instructions: install deps → `run_harness --profile profiles/media-opt.yaml --stage all` succeeds without editing any `pipeline/**/*.py`.
- **Verify:** follow README commands on clean generated-output wipe.
- **Depends on:** TG-04
- [x] complete

### TG-06 — Chemistry validation under pytest   [size: M]   [satisfies: FR-010, FR-011, NFR-003]
- **Objective:** Port/wrap `test_worklist.py` checks so `pytest` runs FR-010; keep script runnable or delegate to same functions.
- **Inputs:** `pipeline/test_worklist.py`; generated or fixture outputs.
- **Outputs:** `tests/test_chemistry.py`; refactored shared check functions if needed.
- **Acceptance:** `pytest` fails on corrupted worklist fixture; passes on harness-generated media-opt outputs within 1% tolerance.
- **Verify:** `pytest tests/test_chemistry.py -q`; optionally `python pipeline/test_worklist.py`
- **Depends on:** TG-04
- [x] complete

### TG-07 — Docs polish   [size: S]   [satisfies: FR-012, NFR-004]
- **Objective:** README + input/output READMEs describe profile fields, stages, Python ≥3.11, and `sdd/` links.
- **Inputs:** current README; requirements §7.
- **Outputs:** updated markdown only.
- **Acceptance:** A new agent can find inputs, outputs, pipeline, profile path, and validation command from README alone.
- **Verify:** manual read-through checklist (also captured in validation.md next).
- **Depends on:** TG-05
- [x] complete

## 6. Coverage check

| Requirement | Task group(s) |
|---|---|
| FR-001 | TG-01, TG-05 |
| FR-002 | TG-01 |
| FR-003 | TG-01 |
| FR-004 | TG-03 |
| FR-005 | TG-04 |
| FR-006 | TG-04 |
| FR-007 | TG-05 |
| FR-008 | TG-03 |
| FR-009 | TG-03 |
| FR-010 | TG-06 |
| FR-011 | TG-02, TG-06 |
| FR-012 | TG-07 |
| FR-013 | TG-03 |
| FR-014 | TG-04 |
| NFR-001 | TG-04 |
| NFR-002 | TG-02 |
| NFR-003 | TG-06 |
| NFR-004 | TG-07 |
| CON-001 | TG-01 |
| CON-002 | TG-04 |
| CON-003 | TG-02, TG-04 |
| CON-004 | TG-05 |
| CON-005 | TG-01 |

Orphan requirements: none · Orphan task groups: none

## 7. Parallelization

- Independent after TG-01: TG-02 ∥ TG-03
- Sequential: TG-03 → TG-04 → TG-05; TG-04 → TG-06; TG-05 → TG-07

## 8. Risks

| Risk | Likelihood | Impact | Mitigation | Early signal |
|---|---|---|---|---|
| Wiring breaks chemistry checks | M | H | Keep `test_worklist` logic; run after TG-04 before claiming done | pytest chemistry red |
| Profile schema too rigid for later packs | M | M | Keep `limitations` as free list; extra params via explicit allowlist in schema | Phase 2 needs schema ADR |
| Large design makes NFR-001 flaky | L | L | Time current cycle as baseline in TG-04 | run > 5 min |
| Dual path (legacy scripts vs harness) confuses agents | M | M | README pushes harness only; legacy marked secondary in TG-07 | Agents edit PARAMS again |

## 9. Rollout

- Feature flag: none — profile path is the switch.
- Staged enablement: TG-01–02 mergeable alone; full value at TG-05–06.
- Monitor: pytest green; manifest fingerprints match inputs.
- Rollback trigger: chemistry regression → revert runner wiring, keep schema tests.
