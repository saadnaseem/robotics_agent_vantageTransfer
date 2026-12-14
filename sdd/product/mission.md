# Mission — Robotics Worklist Harness

> Status: approved · Last updated: 2026-10-05
> The **why**. Amend by appending to `sdd/product/decisions.md`, never by silent rewrite.

## 1. Pitch

A config-driven harness that turns project recipes and stock layout into validated liquid-handler worklists, so AI agents and scientists can reuse one runner across many plate-based experiments.

## 2. Problem

- Pain: each Design–Build–Test–Learn cycle needs hand-edited scripts, fragile params, and manual checks before loading a Hamilton worklist — easy to get concentrations or deck maps wrong.
- Who has it: experimental scientists and AI coding agents that prepare Build-stage liquid-handler runs for media optimization and related plate assays.
- Current workaround: cycle-specific Python under `pipeline/` (e.g. DBTL3), with params and layout rules baked into code and READMEs. [DERIVED: README.md]
- Why that's inadequate: not portable to the next project; agents must edit code instead of filling a contract; instrument rules and preferences are not yet a first-class, testable input.

## 3. Target users

### AI coding agent — primary
- Role / context: Claude Code, Grok, or similar — given a project folder + YAML contract, runs the harness end-to-end.
- Technical level: can edit YAML/CSV and invoke CLI; should not need to reverse-engineer dilution math.
- What they care about: clear input/output schema, fail-loud validation, reproducible commands, provenance.
- What they will not tolerate: silent wrong volumes, ambiguous paths, or “edit this Python dict” as the only config path.

### Experimental scientist — secondary
- Role / context: owns the design CSV, stock seeds, and bench review before Hamilton runs.
- Technical level: comfortable with CSV/Excel and a short CLI checklist; not required to maintain the engine.
- What they care about: concentration fidelity, deck maps that match physical plates, a validation pass before the robot.
- What they will not tolerate: worklists that fail on-deck or recipes that do not match design targets.

## 4. Jobs to be done (ranked)

1. As an agent or scientist, I need to declare project inputs/outputs/limits in one YAML contract so the same harness runs without editing Python.
2. As a scientist, I need design → plate layout → transfers → optimized Hamilton worklists so I can execute Build on the Vantage with confidence.
3. As either user, I need automated validation (concentrations, volumes, legality) so bad worklists never reach the bench.
4. As a future user, I need to attach instrument/equipment/plate catalogs and preference rules so the harness adapts without forking the engine. [USER: deferred pack]

## 5. Differentiators

- Better at: **validated, reproducible Build worklists from a declared contract** because concentration back-checks and volume conservation are part of the product, not an afterthought. [DERIVED: pipeline/test_worklist.py]
- Deliberately worse at: **live robot control, LIMS, and Design-of-Experiments** because those are separate systems; this harness consumes a design and emits worklists.
- Closest alternative: cycle-specific notebooks/scripts (e.g. prior DBTL folders) or vendor software with no project YAML or agent-oriented contract.

## 6. Success metrics

| Metric | Target | By when | How measured |
|---|---|---|---|
| YAML-driven media-opt cycle | One full cycle: design + stocks + profile YAML → optimized worklists with **zero Python edits** | ~3 months | Runbook command sequence; git diff shows no `pipeline/**/*.py` changes for that cycle |
| Second-project readiness | Schema + stub profile for a non–media-opt (or second media) project | ~3 months | Stub YAML validates against schema; documented in roadmap |
| Test harness green | Unit + worklist validation suite passes on a clean checkout after `pip install` | continuous | `pytest` (or agreed runner) exit 0; existing `test_worklist.py` checks remain |

## 7. Product principles (tie-breakers)

1. **Correctness first** — concentration fidelity and volume conservation beat agent convenience and instrument breadth.
2. **Contract over code** — project-specific behaviour lives in YAML/CSV profiles; the engine stays generic.
3. **Fail loud, fail early** — invalid inputs and infeasible dilutions abort with actionable errors before any “ready for robot” artifact is trusted.
4. **Agent-operable** — every stage has a non-interactive CLI path and documented I/O; no hidden notebook steps required.
5. **Provenance** — every run records params, input fingerprints, and outputs (manifest). [DERIVED: output/run_manifest.json]

## 8. Constraints

- Timeline: thin constitution now; instrument/equipment catalog and preference packs later when provided by the user. [USER]
- Team / capacity: primarily one scientist + AI agents. [ASSUMED: single primary maintainer]
- Budget: no new paid infra required for v1; local Python tooling. [ASSUMED]
- Compliance / policy: lab data stays on the machine / Drive workspace unless the user opts otherwise. [ASSUMED: no cloud LIMS]
- Platform / environment: Python 3.x CLI on macOS/Linux; Hamilton Vantage is the first worklist target. [DERIVED: README.md]

## 9. Non-goals (mandatory)

- Not a live robot controller or Hamilton method author beyond emitting loadable worklist files.
- Not a LIMS, ELN, or sample inventory system.
- Not a Design-of-Experiments / Bayesian optimizer — design recipes arrive as input.
- Not multi-vendor worklist export in v1 (Hamilton Vantage only until an instrument pack lands).
- Not an interactive UI in v1 — CLI + files + agent instructions. (Narrowed by ADR-005: a static, read-only `output/dashboard.html` status page is allowed.)

## 10. Glossary

| Term | Means |
|---|---|
| Design | Target media (or assay) recipes: one row per condition with component concentrations and control flags |
| Stock seed | CSV describing source-plate well, component, and stock concentration for high/low tiers |
| Worklist | Transfer table (CSV/XLSX) of source → destination volumes for the liquid handler |
| Optimized worklist | Worklist reordered/relabeled for multi-channel Hamilton execution |
| Profile / contract | YAML declaring inputs, outputs, params, and limitations for a project |
| Deck map | Final layout of physical source plates after depletion/overflow assignment |
| DBTL | Design–Build–Test–Learn experimental cycle |
| Harness | The reusable runner + validation layer that executes a profile |

## Assumptions

- [ASSUMED: primary operator is an AI coding agent; scientist reviews before bench]
- [ASSUMED: media-optimization remains the first concrete profile; other projects reuse the same runner]
- [ASSUMED: instrument catalog / rules arrive in a later phase and do not block the YAML contract]
- [ASSUMED: v1 targets Hamilton Vantage worklists only]
- [ASSUMED: no paid CI required immediately; local green test suite is the bar until git/CI exists]

## Open questions

| Question | Owner | Needed by |
|---|---|---|
| Exact YAML schema fields for instrument packs (catalog #s, tip rules, preferred/avoid) | User | Before instrument-pack feature |
| Whether git + CI should be introduced in Phase 1 or deferred | User | Before tech-stack finalization |
| Name of the second stub project (if known) | User | Roadmap Phase 2 |

## Changelog

- 2026-10-05 — created from approved interview defaults (product identity, operators, metrics, principles, non-goals).
