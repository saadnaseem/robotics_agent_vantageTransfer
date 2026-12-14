# Robotics agent: media designs → Hamilton Vantage worklists

A config-driven harness that turns a **media design** (one row per recipe) and a **stock layout**
(HIGH and LOW stock per component) into **validated Hamilton Vantage worklists**. One command runs
eight stages: layout, dilution math, 8-channel optimization and an independent back-calculation of
every dose. The run ends in one of three verdicts: `PASS`, `PASS_WITH_FLAGS` or `FAIL`.

It emits files only. It never drives the robot, and a scientist makes the final bench decision.

![Pipeline](docs/figures/01_pipeline.svg)

## Quick start (demo design included)

Python ≥ 3.11.

```bash
pip install -r pipeline/requirements.txt
```

```bash
cd pipeline && python harness.py check
```

```bash
python harness.py run
```

The repo ships a **synthetic demo design**: 20 made-up recipes plus 2 controls, in `input/design.csv`.
It produces 2 plates and a `PASS`. Open `output/dashboard.html` to see the result.

Run the tests from the repo root:

```bash
python -m pytest tests -q
```

## What it did for real

In December 2026 it built two campaigns: 213 conditions, 932 wells and 12 plates.

- **Campaign 1 (DBTL1 + DBTL3):** all 3,720 doses back-calculate to within 0.04 % of design, against a ±1 % tolerance. The one approved overfill was flagged, not hidden.
- **Campaign 2 (gpCAM):** four designs were caught as infeasible, with the reduction each one needs quantified.

The real campaign designs are not in this public repo; see [docs/figures/06_campaigns.svg](docs/figures/06_campaigns.svg).

## Documentation

| Read | For |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the basics: dilution math, stock tiers, reservoirs, layout, optimizer, validation, verdicts, plus the wireframe of what each stage reads and writes |
| [docs/FILES.md](docs/FILES.md) | what is in every file and folder |
| [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) | what the code assumes about plates, robot, chemistry and policy, and which assumptions are still open |
| [docs/ADAPTING.md](docs/ADAPTING.md) | how to use it for a new experiment, a new plate format, another liquid handler, or a new stage |
| [docs/ONBOARDING.md](docs/ONBOARDING.md) | the 9 steps a new scientist follows, and which files they own |
| [docs/MEETING_OUTLINE.md](docs/MEETING_OUTLINE.md) | a slide-by-slide outline for presenting this |
| [docs/harness_guide.md](docs/harness_guide.md) | the full operator guide: checks and balances, changing designs, stocks and limits |
| [stock_planner_web/](stock_planner_web/README.md) | the browser app for choosing HIGH/LOW stock concentrations from target ranges |

## Figures

All figures are in `docs/figures/` as SVG. Regenerate them with `python docs/figures/make_figures.py` after a run.

| | |
|---|---|
| [01 Pipeline](docs/figures/01_pipeline.svg): inputs → 8 stages → verdict → outputs | [02 Wireframe](docs/figures/02_wireframe.svg): what each stage reads and writes |
| [03 One well, worked through](docs/figures/03_worked_well.svg): target → stock → µL | [04 Optimizer](docs/figures/04_optimizer.svg): single transfers → 8-channel actions |
| [05 Onboarding](docs/figures/05_onboarding.svg): edit / ask first / never touch | [06 Campaigns](docs/figures/06_campaigns.svg): the two Dec-2026 campaigns |

![One well](docs/figures/03_worked_well.svg)

## The two files you configure

| File | Role |
|---|---|
| `profiles/media-opt.yaml` | what the pipeline **runs with**: paths, volumes, limits, layout, reservoirs, tip classes |
| `experiment.yaml` | the **declared contract**: experiment identity, components, tolerances, failure triage, open questions. It mirrors the profile, and the `config` stage fails on any drift. |

Your data goes in `input/design.csv`, `input/stock_high_S1.csv`, `input/stock_low_S1.csv` and,
optionally, `input/components.csv` (ranges, used for stock planning).

## Commands

```text
python harness.py check                    preflight: config drift + feasibility preview (changes nothing)
python harness.py run                      full gated cycle → verdict (archives previous output/ first)
python harness.py run --from dispense      resume from a stage
python harness.py status                   last verdict; STALE if any input changed since
python harness.py plan-stocks              propose stocks from ranges (input/components.csv)
python harness.py suggest-stocks           propose stocks that make the current design fit
python harness.py adopt-stocks --from DIR  dry-run diff; add --yes to replace the stock CSVs
python harness.py archive | orphans        snapshot outputs / list stale generated files
```

## Working with an AI agent

`CLAUDE.md` and `.claude/skills/run-robotics-agent/` tell Claude Code (or another agent) the rules:
- fail loud, and never hand-edit generated files;
- never loosen a tolerance to get a pass;
- ask before changing stocks, limits or design content;
- state flags up front.

Open the repo in Claude Code and say *"run the robotics agent"*.

## Status

- **Specs and decisions:** in `sdd/`.
- **Open questions** (in `experiment.yaml › open_questions`):
  - edge-well policy;
  - the smallest volume the Vantage liquid class can dispense (`hard_min_transfer_volume`, assumed 1 µL);
  - similar-volume grouping across the 8 channels.
- **Hand-added part of each well:** whether it contains any varied component is not modelled. See [ASSUMPTIONS.md](docs/ASSUMPTIONS.md).
