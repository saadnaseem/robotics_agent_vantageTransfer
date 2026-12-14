# Plan — 002-infeasibility-triage

> Status: approved · Last updated: 2026-10-05

## 1. Approach

Encode the triage ladder in **agent contracts first** (`experiment.yaml`, `CLAUDE.md`, run skill), then optionally wire `run_harness` to invoke feasibility before failing Stage 2. Do not auto-edit design or raise `well_volume`.

- Rationale: agents already load CLAUDE/YAML; behaviour change ships without risky engine edits.
- Rejected: silent well_volume bump; unbounded auto-edit of design.csv.

## 2. Constitution compliance

- Conforms: correctness first, fail loud, ask before science changes.
- Deviation: none (extends ADR-003).

## 3. Files to touch

| Action | Path | Reason |
|---|---|---|
| modify | `experiment.yaml` › failure_triage / autonomy | Ordered ladder text |
| modify | `CLAUDE.md` | Agent-facing ladder |
| modify | `.claude/skills/run-robotics-agent/SKILL.md` | Revise loop |
| modify | `README.md` | Point at triage |
| modify | `sdd/product/decisions.md` | ADR-004 |
| modify | `sdd/product/roadmap.md` | Phase 1.5 item |
| optional later | `pipeline/run_harness.py` | Call feasibility on unclean Stage 2 |

## 4. Data & contract changes

- No schema break; documentation / policy only in TG-01–02.
- Optional TG-03: harness prints “enter triage” + path to report.

## 5. Task groups

### TG-01 — Contract: failure_triage ladder   [size: S]   [satisfies: FR-001, FR-004, FR-005, FR-007, FR-008, FR-009]
- **Objective:** Update `experiment.yaml` volume-overflow remedy to the ordered ladder.
- **Acceptance:** YAML text matches Steps 0–5 in requirements §7.
- **Verify:** manual read of `failure_triage` + `autonomy`
- **Depends on:** —
- [x] complete

### TG-02 — CLAUDE.md + skill + README   [size: S]   [satisfies: FR-001, FR-006, FR-009, NFR-002]
- **Objective:** Same ladder in agent entrypoints.
- **Acceptance:** Skill revise loop cites Steps 1→ask→fail-loud.
- **Verify:** manual read
- **Depends on:** TG-01
- [x] complete

### TG-03 — Optional: harness hints feasibility   [size: M]   [satisfies: FR-002, FR-003, NFR-001]
- **Objective:** On unclean Stage 2, print pointer to run `feasibility.py` / attach report path; do not auto-edit design.
- **Acceptance:** `run_harness --stage 2` on full media-opt exits 1 and prints triage next steps.
- **Verify:** run against `profiles/media-opt.yaml`
- **Depends on:** TG-02
- [x] complete

### TG-04 — Validation doc for 002   [size: S]   [satisfies: all FR via checklist]
- **Objective:** Fill `validation.md` checks (doc review + optional harness output).
- **Depends on:** TG-01–03
- [x] complete

## 6. Coverage check

| Requirement | Task group(s) |
|---|---|
| FR-001 | TG-01, TG-02 |
| FR-002 | TG-03 |
| FR-003 | TG-03 |
| FR-004 | TG-01 |
| FR-005 | TG-01, TG-02 |
| FR-006 | TG-02 |
| FR-007 | TG-01 |
| FR-008 | TG-01 |
| FR-009 | TG-01, TG-02 |
| NFR-001 | TG-03 |
| NFR-002 | TG-02 |
| CON-* | TG-01–03 |

## 7. Parallelization

- TG-01 → TG-02 → TG-03 → TG-04 sequential.

## 8. Risks

| Risk | Mitigation |
|---|---|
| Agent skips ask and edits design | CLAUDE must_ask_first + skill |
| Dual contracts (experiment.yaml vs profiles/) drift | Note in ADR; sync feature later |

## 9. Rollout

- Docs land immediately; harness hint optional same PR.
- Rollback: revert YAML/CLAUDE text.
