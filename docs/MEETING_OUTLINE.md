# Meeting outline: the robotics agent

About 20 minutes and 12 slides, plus 5–10 minutes of discussion. Each slide has its message (the one sentence people
should leave with), its points, and the figure to show. Figures are in `docs/figures/`.

---

### 1. Title
**Robotics agent: from media design to validated Hamilton worklists**
Two campaigns, 213 conditions, 932 wells, 12 plates, every dose checked.

### 2. The problem
**Message:** building plates by hand-edited scripts is slow and error-prone, and the errors are silent.
- Each DBTL cycle needed cycle-specific Python and manual checks before loading the Vantage.
- The usual failure modes: a wrong stock, a wrong volume, a well that overflows, a deck map that doesn't match the physical plates.
- Design algorithms (LHS, ART, gpCAM) produce recipes faster than we can hand-check them.

### 3. Where it sits in the DBTL loop
**Message:** the Build step is now automated and checked; Learn → Design is next.
- Design: LHS, ART, gpCAM → `design.csv`
- Build: robotics agent + Vantage
- Test: plate reader (growth AUC, Nd uptake)
- Learn: models → the next design

### 4. One command, eight stages
**Message:** `python harness.py run` goes from recipes to robot files, with gates that stop on errors.
- Figure: **`01_pipeline.svg`**
- Gates vs advisory stages; three verdicts (PASS / PASS_WITH_FLAGS / FAIL).
- Outputs: optimized xlsx per tip class, reservoir fill list, flags, dashboard.

### 5. The basics: one well worked through
**Message:** the math is simple; making it fit is the hard part.
- Figure: **`03_worked_well.svg`**
- µL = target × 1500 ÷ stock. The robot pipettes 1050 µL; 450 µL is added by hand.
- HIGH/LOW stock per component; the engine picks the tier per well so all doses fit and stay ≥ 10 µL.

### 6. The 8-channel optimizer
**Message:** same volumes, far fewer robot moves.
- Figure: **`04_optimizer.svg`**
- Relabels source rows so 8 channels move together; never changes volumes.
- Example: 96 large transfers → 24 actions in the demo run. One robot run per tip size.

### 7. Trust: every dose is checked independently
**Message:** we don't trust the engine; a separate validator rebuilds each well from the worklist.
- Checks: source integrity, volume conservation, back-calculated concentration within ±1 %, layout rules, optimizer legality.
- Campaign 1: all 3,720 doses within 0.04 % of design.
- What it does *not* check: real pipetting accuracy, or what's in the hand-added part.

### 8. Campaign results
**Message:** two campaigns built; the flags were found and stated, not hidden.
- Figure: **`06_campaigns.svg`**
- Campaign 1 (DBTL1 + DBTL3): 141 conditions, 8 plates. PASS_WITH_FLAGS: one approved 1.6 % overfill (MPOB_027).
- Campaign 2 (gpCAM round 2): 72 conditions, 4 plates. PASS_WITH_FLAGS: 4 designs don't fit (they need 2.7–23.7 % less).

### 9. When a design doesn't fit
**Message:** the agent stops, quantifies the problem, and asks; it never silently overfills.
- The triage ladder: analyze → constrained repair → ask (targets or stocks first, then volumes) → fail loud.
- `suggest-stocks` predicts the effect before anything changes ("24 excluded → 0 with 2 stock changes").
- The stock planner (web app + `plan-stocks`) chooses HIGH/LOW stocks from target ranges.

### 10. What a new scientist edits
**Message:** new campaign = new CSVs plus a few YAML values; no code.
- Figure: **`05_onboarding.svg`**
- Edit: design, stocks, profile, experiment.yaml. Ask first: code. Never edit: generated files.
- Figure: **`02_wireframe.svg`** for anyone who wants the file-level view.

### 11. Assumptions and adapting to other experiments
**Message:** it is built for 96-well plates on the Vantage, but the chemistry core is general.
- Key assumptions: 96-well grid, 8-channel head, two stock tiers, the hand-added part contains no varied component, nominal validation.
- Profile-only changes: volumes, reservoirs, tips, replicates, controls, grouping.
- Code changes: another plate format, another liquid handler (add an exporter), more stock tiers.

### 12. Open items and asks
**Message:** here is what we need decided.
- 4 gpCAM designs: scale down, use stronger stocks, or leave out?
- Trace metals add CoCl₂ while CoCl₂ is a design variable: use a Co-free trace-metal stock, or record the extra amount?
- Confirm the smallest Vantage dispense volume (assumed 1 µL), and the edge-well policy.
- Next: close the loop (plate-reader results → next design), and pilot with a second assay.

---

## Demo option (5 minutes)

1. `cd pipeline && python harness.py run`, live on the demo design → PASS in about 5 s.
2. Open `output/dashboard.html`.
3. Change one design value so it no longer fits, run again → PASS_WITH_FLAGS, then show `flags.csv` and `design_repair_report.md`.
4. Open `stock_planner_web/index.html` and drag a stock slider to show coverage.

## Likely questions

- *"Can it drive the robot directly?"* No, by design. It emits files, and a scientist makes the bench decision.
- *"How do we know the robot actually dispensed that?"* We don't, from this tool. Validation proves the files are right. Physical accuracy needs a dye or gravimetric check.
- *"Can I use it for my assay?"* Yes, if it is "wells with target concentrations from stocks". See `docs/ADAPTING.md`.
