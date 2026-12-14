# Requirements — 001-yaml-harness

> Status: approved · Approved by: user · Last updated: 2026-10-05
> Behaviour only (R11). ≤ ~1200 words.

## 1. Summary

Add a YAML **project contract** (inputs, outputs, params, limitations). Wire the existing three-stage pipeline to that contract so a media-opt cycle needs **no Python edits**. Ship pytest for schema, helpers, and chemistry checks; update the README for agents.

## 2. Mission & roadmap link

- Mission: JTBD-1/2/3; metrics: zero-Python-edit cycle + green tests.
- Roadmap: Phase 1 items 1–4.

## 3. User stories

### US-001 — Agent runs from contract
As an `AI coding agent` I want a profile YAML + CSVs so I get validated optimized worklists without editing Python.
Acceptance:
- WHEN a valid profile and inputs exist THE harness SHALL complete Stages 1–3 and write profile-declared outputs.
- IF profile or inputs are invalid THEN THE harness SHALL exit non-zero and SHALL NOT treat optimized files as bench-ready.

### US-002 — Scientist trusts chemistry
As an `experimental scientist` I want automated concentration/volume checks so I only load matching worklists.
Acceptance:
- WHEN validation runs after generation THE suite SHALL pass only if back-calc matches targets within tolerance and volumes conserve.

### US-003 — Contract is explicit
As an `AI coding agent` I want the YAML to list inputs, outputs, and limitations so I know what to supply.
Acceptance:
- WHEN a profile is valid THE profile SHALL enumerate input roles/paths, output roles/paths, params, and limitations.

## 4. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | THE harness SHALL load a project profile from a YAML path (CLI or documented default). | must |
| FR-002 | THE profile SHALL declare: project identity, input paths/roles, output paths/roles, liquid-handling params, layout params, and limitations. | must |
| FR-003 | WHEN a required field is missing or an unknown field appears THE harness SHALL reject the run naming the field. | must |
| FR-004 | WHEN Stage 1 runs THE harness SHALL read profile design/stock inputs and write profile Stage-1 outputs (assigned layout, per-plate targets, plate maps). | must |
| FR-005 | WHEN Stage 2 runs THE harness SHALL write worklists, source deck maps, and a run manifest using profile params. | must |
| FR-006 | WHEN Stage 3 runs THE harness SHALL write optimized worklists per profile patterns. | must |
| FR-007 | THE harness SHALL document one command sequence for Stages 1–3 + validation with no edits under `pipeline/**/*.py`. | must |
| FR-008 | IF a design component is missing from stocks THEN THE harness SHALL abort Stage 1 before writing layouts. | must |
| FR-009 | IF a target is not diluteable from stocks THEN THE harness SHALL abort naming component and target. | must |
| FR-010 | WHEN validation runs THE harness SHALL check: source integrity, per-well volume conservation, concentration back-calc within tolerance, no transfers for zero targets, optimizer relabel invariance, optimized column-move legality. | must |
| FR-011 | THE repo SHALL provide pytest covering profile schema accept/reject, ≥3 pure helpers, and FR-010 chemistry checks. | must |
| FR-012 | THE top-level README SHALL describe inputs, outputs, stages, profile usage, and `sdd/` location. | must |
| FR-013 | WHILE using the media-opt profile THE harness SHALL keep: same-plate sample reps, controls on every plate, reserved calibration row, reproducible seed. | must |
| FR-014 | THE run manifest SHALL record profile id, params, and input fingerprints. | must |

## 5. Non-functional requirements

| ID | Requirement | Threshold | Measured by |
|---|---|---|---|
| NFR-001 | Stages 1–3, ≤10 destination plates | < 5 min wall clock | timed run |
| NFR-002 | pytest suite | < 60 s | `pytest` duration |
| NFR-003 | Back-calc vs design (nonzero targets) | ≤ 1% relative error | chemistry checks |
| NFR-004 | Python | ≥ 3.11 | docs + smoke |

## 6. Constraints

| ID | Constraint | Source |
|---|---|---|
| CON-001 | Local Python CLI + CSV/XLSX only; no DB/UI. | tech-stack / mission |
| CON-002 | Hamilton Vantage optimized XLSX only; no second vendor. | mission |
| CON-003 | Reuse existing dilution/column/high-low engine behaviour. | `media_transfer.py` |
| CON-004 | No instrument catalog/rule engine; limitations stay declarative. | roadmap Phase 2 |
| CON-005 | New deps: PyYAML + pytest only unless ADR. | ADR-002 |

## 7. Interfaces & data

```yaml
project: { id: string, description: string }
inputs: { design: path, stock_high: path, stock_low: path }
outputs: { directory: path, worklist_pattern: string, optimized_pattern: string, manifest: path }
params: { well_volume: number, fixed_base_volume: number, … }  # DEFAULT_PARAMS subset
layout: { replicates: int, seed: int, rows_reserved: [string] }
limitations: [string]
```

CLI sketch: `run_harness --profile <path> [--stage all|1|2|3|validate]`

| Code | Meaning |
|---|---|
| `profile_invalid` | schema/field error; exit ≠ 0 |
| `input_missing` | declared path missing; exit ≠ 0 |
| `design_infeasible` | stock/dilution failure; exit ≠ 0 |
| `validation_failed` | chemistry/legality fail; exit ≠ 0 |

## 8. Flows

**Happy:** validate profile → Stage 1 → 2 → 3 → validation → exit 0.

**Alternate:** invalid profile/inputs/infeasible design → abort, exit ≠ 0. Validation fail → exit ≠ 0 (artifacts may remain for debug; not bench-ready).

## 9. Edge cases & failure modes

| Case | Behaviour | Req |
|---|---|---|
| empty / missing inputs | abort | FR-003, FR-008 |
| unknown YAML key | reject | FR-003 |
| target > stocks | abort | FR-009 |
| zero-target component | no transfers | FR-010 |
| same seed re-run | identical Stage-1 layout | FR-013 |
| missing optimized file | validation fails | FR-010 |

## 10. Reuse

| What | Path |
|---|---|
| Stage 1 | `pipeline/build_design.py` |
| Engine | `pipeline/media_transfer.py` |
| Stage 2 + manifest | `pipeline/run_all_plates.py` |
| Stage 3 | `pipeline/optimize_transfers.py` |
| Chemistry checks | `pipeline/test_worklist.py` |
| I/O docs | `input/README.md`, `output/README.md` |

New module: shared profile load/validate (one schema for all runners).

## 11. Out of scope

Instrument packs; second real project profile; live robot/LIMS/DoE/UI; multi-vendor export; hosted CI; dilution-math redesign.

## 12. Decisions

| Decision | Why | Rejected |
|---|---|---|
| One feature: YAML + wire + pytest + README | Phase 1 MVP | Four micro-specs |
| Default `profiles/` in-repo; CLI override | Agent-simple | External-only roots |
| Limitations as list | Unblocks agents; rules later | Phase-2 DSL now |

## 13. Assumptions

- [ASSUMED: default `profiles/media-opt.yaml`]
- [ASSUMED: 1% concentration tolerance]
- [ASSUMED: schema tests suffice for “second profile”; no real second assay in this feature]

## 14. Open questions

| Question | Owner | Needed by |
|---|---|---|
| CLI module name | Implementer | plan.md |

## Changelog

- 2026-10-05 — draft after constitution approval; trimmed for R17.
