# Roadmap — Robotics Worklist Harness

> Status: approved · Last updated: 2026-10-05
> The **when**. Sizes are S (<1 day) / M (1–3 days) / L (>3 days, likely split).

## Current phase

**Phase 0 — Working cycle scripts** — DBTL3 media-opt pipeline runs end-to-end (`build_design` → `run_all_plates` → `optimize_transfers` → `test_worklist`); constitution in progress; not yet config-driven. [DERIVED: README.md]

## Phase 1 — Config-driven harness (MVP)

Goal: One media-opt cycle runs from a **YAML project contract** + CSV inputs with **no Python edits**, plus a **pytest** suite that guards dilution math, schema, and worklist chemistry.

Exit criterion: Documented command sequence produces optimized Hamilton worklists from fixture/profile inputs; `pytest` green; README describes input → pipeline → output for agents.

| # | Feature | Size | Serves | Depends on | Spec | Status |
|---|---|---|---|---|---|---|
| 1 | Project YAML contract (inputs, outputs, params, limitations) | M | JTBD-1; zero-Python-edit metric | — | `sdd/specs/001-yaml-harness` | shipped |
| 2 | Wire existing stages to load profile YAML instead of hard-coded PARAMS/paths | L | JTBD-1, JTBD-2 | #1 | same | shipped |
| 3 | pytest unit + ported e2e chemistry validation | M | test-harness-green metric; JTBD-3 | #2 (or parallel on pure fns) | same | shipped |
| 4 | Agent-oriented README + runbook (I/O + pipeline) | S | agent-operable principle | #1 | — | shipped |
| 5 | Infeasibility triage ladder (feasibility → ask → fail-loud) | M | correctness; agent-operable | #1–4 | `sdd/specs/002-infeasibility-triage` | shipped |
| 5a | Stock planner from components + ranges + solubility (port of GitHub planner + shared well budget) | M | correctness; JTBD-2 | #1–5 | `sdd/specs/004-stock-planner-from-ranges` | shipped |
| 5b | Stock suggestion from a concrete design (`suggest_stocks.py`, bounded search on the engine's fit check) | M | correctness; triage Round A(b) | #5a | `sdd/specs/003-stock-suggest-from-design` | shipped |

## Phase 2 — Instrument & preference packs

Goal: Encode equipment, plate catalog numbers, instrument rules/drawbacks, and prefer/avoid policies as data the harness reads.

Exit criterion: At least one instrument pack (Hamilton Vantage) loads from YAML/JSON; validation rejects transfers that violate declared rules; media-opt profile still green.

| # | Feature | Size | Serves | Depends on | Spec | Status |
|---|---|---|---|---|---|---|
| 5 | Instrument / plate / tip catalog schema | M | JTBD-4 | Phase 1 | TBD | planned |
| 6 | Preference & limitation rules engine (prefer/avoid, drawbacks) | L | JTBD-4; correctness | #5 | TBD | planned |

## Phase 3 — Multi-project reuse

Goal: Second project profile (stub or real) proves the harness is not media-opt-only.

Exit criterion: Second profile validates against schema; either dry-run stub or real alternate assay produces worklists without forking the engine.

| # | Feature | Size | Serves | Depends on | Spec | Status |
|---|---|---|---|---|---|---|
| 7 | Second project profile + docs | M | second-project-readiness metric | Phase 1 | TBD | planned |

## Sequencing notes

- Phase 1 before Phase 2: contract and tests must exist before instrument rules are enforceable.
- Unit tests for pure helpers can start as soon as #1 schema is sketched; full e2e needs wired runners (#2).
- Phase 3 can start with a **stub** profile as soon as #1 exists; a real second assay waits on user data.
- Instrument details (catalog #s, rules) are **user-supplied later** — do not block Phase 1. [USER]

## Milestones

| Date | Milestone | Hard? |
|---|---|---|
| ~3 months from 2026-10-05 | Phase 1 exit + stub for Phase 3 | Soft (mission metric) |
| TBD | Instrument pack when user provides equipment data | Soft |

## Not now (deferred)

| Feature | Why deferred | Revive when |
|---|---|---|
| Live robot / Hamilton method control | Out of scope; offline worklists only | Explicit product decision + ADR |
| LIMS / ELN / inventory | Separate system | Integration request |
| DoE / Bayesian design optimizer | Design is an input | Separate design tool |
| Multi-vendor worklist export | Correctness > breadth; Vantage first | Instrument pack for second vendor |
| Interactive web UI (static status dashboard exists, ADR-005) | Agent + CLI first | User demand after Phase 1 |
| Hosted CI | Git remote + first harness PR first | tech-stack §13 |

## Open product questions

| Question | Blocks | Owner |
|---|---|---|
| Name / domain of second stub project | Phase 3 concreteness only | User |
| Exact instrument catalog fields | Phase 2 schema | User (later) |
| Single monorepo profiles/ vs external project folders | Phase 1 layout | Decide in feature requirements |

## Changelog

- 2026-10-05 — created from mission metrics and approved tech-stack defaults.
