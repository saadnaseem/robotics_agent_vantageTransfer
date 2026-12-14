# Requirements — 004-stock-planner-from-ranges

> Status: approved · Approved by: user (2026-10-07) · Last updated: 2026-10-07
> **Before a design exists**: from components + target ranges + solubility, recommend a HIGH and a LOW
> stock concentration per component that the Hamilton can dispense. Python port + extension of
> [`saadnaseem/media_optimization_workflow › Stock_concentrations`](https://github.com/saadnaseem/media_optimization_workflow)
> (browser planner, `core.js › suggestStocks`).

## 1. Summary

The scientist gives a list of components with the lowest and highest **final in-well** concentration
they want to explore, plus (optionally) the maximum stock concentration they can physically prepare
(solubility / practicality cap). The planner proposes two stocks per component so every concentration in
`[Cmin, Cmax]` is reachable within the robot's pipetting limits **and** — unlike the browser tool — so
that all components *together* fit in one well (`well_volume − fixed_base`). It writes proposed stock-plate
CSVs in the exact schema the harness already reads, plus a coverage report. It never overwrites
`input/stock_*_S1.csv`; the scientist reviews and copies them.

## 2. Mission & roadmap link

- Mission: correctness first; agent-operable; contract over code (inputs are a CSV, not code edits).
- Roadmap: Phase 1.5 item "Stock planning" (with 003). Removes the hand calculation that produced the
  DBTL3 overflow (high/low ratios of 28× etc. → LOW-stock volume blow-up).

## 3. User stories

- **US-001** As an *experimental scientist* starting a campaign, I give components, ranges and solubility
  and get high/low stock concentrations I can prepare, so I do not hand-calculate them.
- **US-002** As an *AI agent*, I can run one command and get stock files in the harness schema plus a
  report of gaps/clipping, so I can propose stocks before a design exists and flag what is impossible.
- **US-003** As a *scientist*, I see exactly which parts of a range are unreachable (solubility clip,
  budget), so I can change ranges or accept the gap knowingly.

## 4. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | THE planner SHALL read a components CSV with `Component, Low Concentration, High Concentration` and optional `Units, Max Stock Conc` (aliases, `#` comments, BOM/CRLF, any column order — same rules as the GitHub planner's `parseCSV`). | must |
| FR-002 | FOR each component THE planner SHALL compute stocks with the GitHub algorithm: crossover at `√(Cmin·Cmax)`; LOW sized so its reachable max is `crossover·√overlap`; HIGH so its reachable min is `crossover/√overlap`; single stock when `Cmax/Cmin ≤ Vmax/Vmin`; single-point targets dosed at mid volume. | must |
| FR-003 | THE planner SHALL clip any stock at `Max Stock Conc` and SHALL report the resulting uncovered part of `[Cmin, Cmax]` (coverage gaps), per component. | must |
| FR-004 | THE planner SHALL enforce the **shared well budget**: the volume of all components at their range maximum (worst-case corner) SHALL fit in `budget × headroom` (budget = `well_volume − fixed_base`; default headroom 0.9). It SHALL do this by allocating a per-component volume ceiling `Vmax_i` (water-filling: equal shares, components capped by solubility get more) instead of the single global `Vmax` of the browser tool. | must |
| FR-005 | IF the budget cannot be met even with every HIGH stock at its solubility cap THEN THE planner SHALL report the minimum `well_volume` or the maximum `Cmax` reductions that would make it fit, and SHALL mark the plan INFEASIBLE (not silently produce it). | must |
| FR-006 | THE planner SHALL round proposed concentrations to a preparable precision (default 3 significant figures, rounding HIGH up / LOW down only if that keeps coverage) and report the rounding. | should |
| FR-007 | THE planner SHALL write `output/stock_plan/stock_high_S1.csv` and `stock_low_S1.csv` (`Well, Component, Concentration`; HIGH in row A, LOW in row C, columns 1–12 — the harness seed layout), `stock_plan.csv` (per component: stocks, reachable bands, Vmax_i, worst-case µL, clipped, gaps, warnings) and `stock_plan.md`. | must |
| FR-008 | THE planner SHALL NEVER write to `input/stock_*_S1.csv` or `design.csv`. Adopting a plan is an explicit user step (`harness.py adopt-stocks --from output/stock_plan` with confirmation, or a manual copy). | must |
| FR-009 | WHEN more components than `source_columns` (12) are given THE planner SHALL fail with an actionable message. | must |
| FR-010 | THE planner SHALL be runnable as `python harness.py plan-stocks [--components input/components.csv]` and standalone `python stock_planner.py`, reading `well_volume`, `fixed_base_volume`, `min_transfer_volume`, `max_tip_volume`, `source_columns` from the profile. | must |
| FR-011 | THE Python port SHALL reproduce the GitHub `suggestStocks` outputs on the same inputs when the budget step is disabled (parity tests ported from `tests.html`). | must |

## 5. Non-functional requirements

| ID | Requirement | Threshold | Measured by |
|---|---|---|---|
| NFR-001 | Runtime for ≤ 12 components | < 2 s | pytest timing |
| NFR-002 | Parity with `core.js` | identical within 1e-9 relative | parity tests |
| NFR-003 | No new dependencies | pandas/numpy/PyYAML only | requirements.txt |

## 6. Constraints

| ID | Constraint | Source |
|---|---|---|
| CON-001 | Output schema = existing stock seed schema; HIGH row A, LOW row C. | `input/stock_*_S1.csv`, harness |
| CON-002 | Never overwrite user-owned inputs. | CLAUDE.md, autonomy |
| CON-003 | Units are per-row and unit-agnostic; final and stock concentrations of a row share a unit. | GitHub README |
| CON-004 | The browser tool stays usable; this port does not replace it. | user |

## 7. Interfaces & data

**Input `input/components.csv`** (new, user-owned; also read by 003):
```
Component,Low Concentration,High Concentration,Units,Max Stock Conc
sulfate,0.1,60,mM,1000
cu,0.0001,0.01,mM,10
```
**Parameters** (profile `params` + new optional `stock_planner` block in `experiment.yaml`): `overlap` (1.2),
`headroom` (0.9), `sig_figs` (3), `vmin` (= min_transfer_volume, 10 µL), `vmax_global` (= max_tip_volume).

**Outputs** `output/stock_plan/`: `stock_high_S1.csv`, `stock_low_S1.csv`, `stock_plan.csv`, `stock_plan.md`, `stock_plan.json`.

## 8. Flows
- **Happy:** components.csv → per-component bands → budget allocation → rounding → files + PASS.
- **Clipped:** solubility cap leaves a gap → files written, gap reported per component → PASS_WITH_FLAGS.
- **Infeasible:** worst-case corner cannot fit → report the minimum well_volume / Cmax cuts → FAIL (no files marked adoptable).

## 9. Edge cases
| Case | Behaviour | Req |
|---|---|---|
| `Cmin = 0` | Treat 0 as "not added"; plan on smallest non-zero value; report | FR-002 |
| `Cmin = Cmax` | Single stock at mid volume (GitHub behaviour) | FR-002 |
| No `Max Stock Conc` | No cap | FR-003 |
| LOW > cap | Clip LOW too; report gap | FR-003 |
| 13+ components | Fail with message | FR-009 |
| Duplicate component | Fail with message | FR-001 |

## 10. Reuse
| What | Path |
|---|---|
| Algorithm + parser rules + 42 tests | GitHub `Stock_concentrations/core.js`, `tests.html` |
| Profile params | `pipeline/profile.py` |
| Stock schema / reader | `media_transfer.load_seed_plate` |

## 11. Out of scope
Chemistry incompatibilities (precipitation pairs), cost, per-component liquid classes, ordering stock prep, editing the browser app.

## 12. Decisions
| Decision | Why | Rejected |
|---|---|---|
| Port to Python instead of calling JS | one runtime for the harness; testable in pytest | Node dependency |
| Add shared-budget allocation | the JS tool sizes each component with the full Vmax independently → the sum can overflow the well (DBTL3 failure mode) | keep JS math unchanged |
| Write to `output/stock_plan/`, explicit adopt step | user-owned inputs | overwrite stock CSVs |

## 13. Assumptions
- [ASSUMED: worst-case corner (all components at Cmax) is the right budget test before a design exists; 003 refines with the real design]
- [ASSUMED: headroom 0.9 leaves enough room for water/rounding]

## 14. Open questions
| Question | Owner | Needed by |
|---|---|---|
| Solubility / practical max per component (DBTL3 list) | user | before first real run (placeholders allowed) |
| Should the planner ever propose a third tier (very wide ranges)? | user | Phase 2 |
| Default overlap 1.2 and headroom 0.9 OK? | user | TG-02 |

## Changelog
- 2026-10-07 — approved by user; caps = placeholders; built.
- 2026-10-07 — draft from user request (automate stock high/low from components, solubility, ranges).
