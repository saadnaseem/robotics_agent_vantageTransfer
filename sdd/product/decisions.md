# Decision log (ADR) — append only

Newest last. Never edit or delete an entry; supersede it with a new one that says so.

---

## ADR-001 — Product is a reusable liquid-handler harness (not DBTL3-only)
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** Repo today is a working media-optimization (DBTL3) Build pipeline. User wants a repeatable harness for many projects, agent-runnable, with YAML I/O contracts and later instrument packs.
- **Decision:** Position the product as a **config-driven robotics worklist harness**; media-opt is profile #1. Primary operators are AI agents; scientists own data and bench review. Tie-breaker: concentration/volume correctness over convenience and multi-instrument breadth. V1 non-goals: live robot control, LIMS, DoE, multi-vendor export, UI.
- **Alternatives considered:** Stay media-optimization-only — rejected (user asked for adaptable multi-project harness). Scientists-primary CLI — rejected as primary (agents are the stated runners; scientists remain secondary reviewers).
- **Consequences:** Easy to add project profiles via YAML; harder to justify hard-coding cycle params in Python. Instrument breadth deferred until packs land. Success measured by zero-Python-edit cycles and a green validation suite.
- **Affects:** mission.md; upcoming tech-stack.md, roadmap.md, and feature specs under `sdd/specs/`

---

## ADR-002 — Python CLI stack: pytest, PyYAML, CI deferred
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** Brownfield pipeline is pandas/numpy/openpyxl scripts with a monolithic `test_worklist.py`. Harness needs a declared config format and stronger unit tests; no git remote/CI yet.
- **Decision:** Python ≥ 3.11; keep pip + pinned `requirements.txt`; add **PyYAML** and **pytest**; ask before new deps; **defer CI** until git + first harness feature; no UI/API/DB in v1.
- **Alternatives considered:** Pin only 3.13 — rejected (worse for agents/CI). Keep script-only tests — rejected (user asked for unit tests). GitHub Actions immediately — deferred until remote exists. ruamel.yaml — rejected for v1 simplicity (PyYAML sufficient).
- **Consequences:** Feature plans must introduce pytest layout and YAML schema; existing chemistry checks must be preserved or ported, not dropped.
- **Affects:** tech-stack.md, roadmap.md Phase 1, future `sdd/specs/001-*`

---

## ADR-003 — Mini fixture for e2e; full design may fail volume fit
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** Current `input/design.csv` LHS corners require pipetted volumes > well_volume−fixed_base on some wells. Stage 2 correctly fails. Need green e2e for the harness without silently accepting bad chemistry.
- **Decision:** Ship `profiles/media-opt-mini.yaml` + `tests/fixtures/mini/` as the automated e2e proof. Keep fail-loud on unclean Stage 2 for the full media-opt profile. Document in README/limitations.
- **Alternatives considered:** Auto-repair design in Phase 1 — deferred (feasibility/repair belongs with existing `feasibility.py` / later work). Raise well_volume in profile to force-fit — rejected (hides scientific infeasibility).
- **Consequences:** Agents should run mini for CI; full design needs scientist repair or Phase-2 feasibility before bench.
- **Affects:** validation.md exception; README; profiles/

---

## ADR-004 — Infeasibility triage ladder (analyze → repair → ask → fail-loud)
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** Practice/full designs may overflow well volume. User wants agents to attempt feasibility repair, ask before scientific param changes, and otherwise leave fail-loud.
- **Decision:** Normative ordered ladder in `experiment.yaml › failure_triage`, `CLAUDE.md`, run skill, and `sdd/specs/002-infeasibility-triage`. Never auto-raise `well_volume` or edit design without asking. Ask rounds: **Round A lead = repair targets/stocks**; **Round B (only if still failing) lead = raise well_volume/params**.
- **Alternatives considered:** Auto-raise well_volume — rejected (hides science). Only fail-loud with no feasibility step — rejected (skips existing `feasibility.py`). Silent design scaling — rejected (must ask).
- **Consequences:** Agents have one procedure; full practice design may stay red until user chooses (a)–(d). Mini fixture remains the green e2e path.
- **Affects:** CLAUDE.md, experiment.yaml, README, run-robotics-agent skill, 002 spec

---

## ADR-005 — Agent context package (CLAUDE.md + experiment.yaml) and a static status dashboard
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** ADR-001 calls for a YAML contract so agents run cycles without editing Python. The user also asked for a status dashboard (hand-written workflow sketch, `docs/robotics_agent_workflow.md`), which conflicts with the mission non-goal "Not a UI/dashboard in v1".
- **Decision:** Add `CLAUDE.md` (agent rules), `experiment.yaml` (facts/limits/I-O contract), `pipeline/validate_config.py` (drift check), and `pipeline/dashboard.py` (static HTML status page, read-only over existing outputs). The pipeline engine is NOT rewired to read the YAML yet; the validator enforces YAML ↔ `PARAMS` ↔ CSV agreement instead. The dashboard is a static file, not an interactive UI, and narrows (does not remove) the v1 non-goal.
- **Alternatives considered:** Fold everything into `sdd/` — rejected (agents auto-load only the root `CLAUDE.md`). Rewire `run_all_plates.py` to read YAML now — deferred (modifies working code; roadmap item).
- **Consequences:** Two sources of truth for limits (YAML and `PARAMS`) until rewired; drift is caught by `validate_config.py`. Mission §9 non-goal on dashboard is superseded for the static status page only.
- **Affects:** mission.md §9 (non-goal narrowed to *interactive* UI), tech-stack.md §2 (UI: static status page only), roadmap.md (deferred 'Web UI / dashboard' = interactive only)

---

## ADR-006 — Gated operator CLI (`harness.py`) on top of the profile runner; flagged partial passes are a first-class outcome
- **Date:** 2026-10-05
- **Status:** accepted
- **Context:** Spec 001 added `profiles/*.yaml` + `run_harness.py` (stage runner); spec 002 added the infeasibility triage ladder. The user decided: fixed base = 10 µL; sub-10 µL transfers are allowed but flagged; try a bounded number of repair iterations and, if wells still cannot fit, flag them clearly and move on; partial passes will happen.
- **Decision:** Keep the **profile** (`profiles/media-opt.yaml`) as the runtime contract and `experiment.yaml` as the mirrored facts document (drift = error). Add `pipeline/harness.py` as the operator CLI: gated stages, auto-archive before dispense, run history, and a three-valued verdict (PASS 0 / FAIL 1 / PASS_WITH_FLAGS 2). Engine behaviour: budget-aware stock selection (`feasibility.py`); infeasible wells are excluded + flagged (`output/flags.csv`), never overfilled; sub-minimum transfers (>= hard floor) are flagged. The earlier `config.py` approach (engine reading `experiment.yaml`) is dropped.
- **Alternatives considered:** Engine reads `experiment.yaml` directly — rejected (duplicates the profile of spec 001). Hard-fail on any infeasible well — rejected by the user (partial passes expected).
- **Consequences:** Two files hold limits (profile + `experiment.yaml`) kept in sync by `validate_config.py` and tests. Excluded wells are an analysis-side responsibility (leave empty, drop). `check_volumes.py` / `dashboard.py` assume default directories until Phase 2.
- **Affects:** mission.md (dashboard non-goal narrowed — see ADR-005), tech-stack.md, roadmap.md, CLAUDE.md

---

## ADR-007 — Stock planning: range planner (004) + design-aware suggester (003), proposals only
- **Date:** 2026-10-07
- **Status:** accepted
- **Context:** Stock concentrations were hand-calculated; DBTL3's high/low pairs made 24 wells undispensable. The user's browser planner (github.com/saadnaseem/media_optimization_workflow) sizes each component independently with the full Vmax, so components can overflow one well together.
- **Decision:** Port the browser planner to `pipeline/stock_planner.py` (parity tests from `tests.html`) and add a shared-well-budget allocation, BEST_EFFORT/INFEASIBLE outcomes and preparable rounding (spec 004). Add `pipeline/suggest_stocks.py` (spec 003): vectorised version of `feasibility.plan_well` (tested identical) + bounded single-move search from two seeds, preferring the fewest stock changes. Both write proposals to `output/`; `harness.py adopt-stocks --yes` is the only path that changes `input/` (archives first, syncs experiment.yaml). Solubility caps live in user-owned `input/components.csv` (placeholders today).
- **Alternatives considered:** call the JS from Python (Node dependency) — rejected; scipy optimiser — rejected (dependency, not explainable); auto-adopt inside `run` — rejected (stock changes are lab work and a scientific decision).
- **Consequences:** On DBTL3, suggest-stocks finds 2 HIGH-stock changes (sulfate 270→540 mM, mgso4 3.3→4.12 mM) that remove all 24 excluded wells and 20 sub-minimum transfers (verified by an adopt → run round-trip test). Without caps, proposals may be impractical — always flagged.
- **Affects:** roadmap.md (Phase 1.5 items 5a/5b), experiment.yaml (stock_planner, files, autonomy), CLAUDE.md, harness_guide.md, README.md

## 2026-12-04 — Design replaced with gpCAM Round-2 table (70 designs)
- `input/design.csv` now holds GP_01–GP_70 from `input/gpCAM_70designs_table.tex.pdf` (35 exploit, 35 explore) plus the controls `ctrl_media` and `MP_succinate`. The table's PQQ column is read as µM and converted to mM (÷1000). The old ART2/MPOB design is archived in `input/archive/20261204-183733/`.
- Stocks unchanged (same as `output/stock_all_final.csv`). `layout.plate_groups` [MPOB, ART2] removed; `overfill_conditions` [MPOB_027] cleared.
- Result: PASS_WITH_FLAGS, 4 plates, 16 wells excluded (GP_49, GP_52, GP_58, GP_59 overflow the 1050 µL budget). suggest-stocks finds no fix within current stock caps.
- **User decision (2026-12-04):** keep GP_49, GP_52, GP_58 and GP_59 excluded and flagged (16 wells). Design targets, stocks and well_volume stay as they are.
