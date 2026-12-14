# Robotics Agent — Workflow & Design Considerations

Source: hand-written notes, [workflow_image.jpg](workflow_image.jpg) (original: `workflow_image.HEIC`).
The photo is rotated 90° (turn your head left to read it). This document transcribes the notes,
organizes them into agent stages, and maps each stage to what already exists in this repo
(see [../README.md](../README.md)).

> Items marked **[verify]** are places where the handwriting was ambiguous or where I inferred intent.

---

## 1. Big picture

The sketch has three zones:

1. **Top flow (design chain)** — from media components to a validated volume matrix.
2. **Middle / lower-left (build)** — Hamilton Vantage description, YAML config, dispensing files, optimization.
3. **Right panel (Dashboard)** — an HTML status page that reflects everything.

```
Media component
   → Concentration ranges
      → Stock concentrations  (high / low)
         → Media design
            → Volume matrix  (high-stock assignment, low-stock assignment)
               ↳ well / plate designs
                  → Test  (for accuracy, volumes are fixed)
                       │ if issues → determine problem
                       ▼
            ◄── revise (loop back up the chain if issues)
                       │
              Analysis (feeds back into the design)
```

---

## 2. Stage-by-stage details

### Stage A — Design chain (inputs → volume matrix)

| Step | What the notes say | Considerations for the agent |
|---|---|---|
| 1. Media components | Starting list of components | Single source of truth for component names (used in design.csv, stock files, YAML). |
| 2. Concentration ranges | Min/max per component | Ranges must be reachable from the stock concentrations given the final well volume. |
| 3. Stock concentrations | **High** and **Low** stock per component | Two tiers so both large and small doses can be pipetted above the minimum transfer volume. |
| 4. Media design | Conditions to test | Includes controls; replicates; randomization. |
| 5. Volume matrix | Per well/plate: **high-stock assignment** and **low-stock assignment** | Decides, per component per well, which stock tier supplies it. |
| 6. Well/plate designs | Layout on 96-well plates | Plate count derived from number of conditions. |
| 7. Test | "For accuracy, volumes are fixed" | Back-calculate concentrations from the volumes and check against targets. |
| 8. If issues | **Determine problem → revise** | Loop: trace the failure to the stage that caused it (range? stock? assignment? layout?) and go back to that stage. |

**Repo mapping:** `build_design.py` (steps 4, 6), `media_transfer.py` (steps 3, 5), `test_worklist.py` (step 7).

### Stage B — Describe the Hamilton Vantage setup

The agent must **describe** (and keep as configuration):

- Volumes, **low / high**.
- **Plates:** 96-well destination plates.
- **High and low stocks:** what they are, and **how the assignment is done** (which component/concentration sits in which source column).
- → **The YAML file is updated** with all of the above (the YAML is the machine-readable record of the deck/experiment state).

**Repo mapping:** `input/stock_high_S1.csv`, `input/stock_low_S1.csv`, `DEFAULT_PARAMS` / `PARAMS` in `media_transfer.py` / `run_all_plates.py`. `experiment.yaml` now holds this (see `docs/agent_context_plan.md`); the engine does not read it yet — `validate_config.py` checks it against `PARAMS`.

### Stage C — Dispensing files (a separate agent)

"Once you have the dispensing files **(another agent)**":

1. Generate the worklists (transfer instructions) — handled by one agent.
2. **Optimize the Excel file** — handled by a second agent:
   - Describe **8-channel operations** (multi-channel column moves).
   - **Volumes should be similar across the channels** in one operation, so all 8 channels can move together.
   - **Pipette sizes / ranges:** 0–50 µL, 50–300 µL, 300–1000 µL.
   - Final remark (re-read after review): roughly *"pipette sizes 0–50, 50–300, 300 to 1000 µL — less than 10 µL is inaccurate but doable"* **[verify]**. This is the origin of `min_transfer_volume = 10 µL` and suggests sub-10 µL transfers are allowed at reduced accuracy (see OQ-7).

**Repo mapping:** `run_all_plates.py` → `optimize_transfers.py` (8-channel column moves, row-aligned source→dest). Note: README params use `min_transfer_volume = 10 µL`, `max_tip_volume = 1000 µL`; the 3-tier pipette ranges in the notes are not yet modelled explicitly (see §4).

### Stage D — Dashboard

- Everything is **updated in HTML**.
- **Include placeholders** (sections that show "pending" until that stage completes).
- An **HTML page with the status** of the run: which stage is done, what failed, what's next.

**Repo mapping:** `pipeline/dashboard.py` → `output/dashboard.html` (static, read-only; placeholders show PENDING).

---

## 3. Proposed agent architecture

| Agent | Responsibility | Reads | Writes |
|---|---|---|---|
| **Design agent** | Components → ranges → stocks → media design → volume matrix → plate layout | components list, ranges | `design.csv`, `design_assigned.csv`, `plate*.csv` |
| **Hamilton-config agent** | Describe Vantage deck, volumes, plates, stock assignment | stock files, params | **YAML** (single config record) |
| **Dispensing agent** | Generate worklists + final stock deck maps | plates, YAML | `transfer_instructions_plate*.csv`, `stock_*_final.csv` |
| **Optimization agent** | Reorder to 8-channel ops, equalize volumes, respect pipette ranges | worklists | `*_optimized.xlsx` |
| **Validation (test) step** | Back-calculate concentrations, volume conservation, move legality | worklists, design | pass/fail report → triggers **revise** |
| **Dashboard** | Aggregate status of all of the above | all outputs + manifest | `dashboard.html` |

Control flow: sequential, with a **revise loop** — any validation failure returns to the stage that
owns the problem, then re-runs downstream stages. **Analysis** results feed back into the design.

---

## 4. Gaps / to-do (derived from the notes vs. current repo)

- [~] **YAML experiment/deck config** — written (`experiment.yaml`) and drift-checked; stages do not read it yet.
- [ ] **Explicit pipette-range model** (0–50, 50–300, 300–1000 µL) in the optimizer, incl. similar-volume grouping across 8 channels.
- [x] **Failure triage:** (in `experiment.yaml › failure_triage`) map each test failure to the stage to revise (range / stock / assignment / layout).
- [x] **Dashboard generator** (`pipeline/dashboard.py`).
- [ ] **Analysis → design feedback** path (the "analysis" arrow in the sketch) — define its inputs/outputs.
- [ ] Clarify the manual-low-volume remark **[verify]**.

---

## 5. Open questions for the author

1. Is the YAML the *only* persistent state, or does it sit beside the CSVs?
2. Which agent owns the revise loop — an orchestrator, or each agent self-reports?
3. What exactly does "analysis" consume (plate-reader data, OD600) and what does it change (ranges? design?)?
4. Final handwritten line about low volumes and manual work — please confirm wording.
