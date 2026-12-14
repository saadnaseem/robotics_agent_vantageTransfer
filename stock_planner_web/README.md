# Stock concentration planner

Browser-based planner for picking **two stock concentrations** (high + low) per
component when preparing media on a high-throughput liquid handler. The
constraint that motivates the tool: the robot can only dispense between
`Vmin` and `Vmax` µL per stock, so a single stock can only reach a
`Vmax/Vmin` ≈ 95× dynamic range in the final medium. Two stocks extend that
to ~9000× with sensible overlap.

Open `index.html` in a browser — no build step, no dependencies.

## Files

| File | Role |
|---|---|
| `index.html` | The app. Open in any modern browser. |
| `core.js` | Pure logic (no DOM): math + CSV parser + plate-CSV builder. Shared with `tests.html`. |
| `tests.html` | In-browser unit tests (42 tests). Open it to see the green bar. |
| `example_components.csv` | Editable input template — drop in your own components. |
| `Media_component_concentration_range_REE.csv` | Real input example (REE experiment). |
| `24-well_stock_plate_high.csv` / `24-well_stock_plate_low.csv` | Output template + most recent submit. |

## Workflow

1. Set the global parameters in the sticky header: **Vf** (final media volume,
   µL), **Vmin** / **Vmax** (robot dispense limits, µL), and **Overlap** (×) —
   how much the two stock bands should overlap at the crossover (default 1.2).
2. Either click **Import CSV** (or drag-drop a CSV onto the page) or use
   **+ Component** to add rows manually.
3. Each component card shows two log-scale sliders for the low and high
   stocks plus a coverage bar. Auto-suggest fills both sliders with values
   that geometrically center the two reachable bands on the target range.
   Drag a slider to override manually.
4. Click **Submit → download plate CSVs**. Two files download:
   `24-well_stock_plate_high.csv` (row A) and `24-well_stock_plate_low.csv`
   (row C). If any component has an uncovered range you'll be asked to
   confirm before download.

## Input CSV format

Required columns (case-insensitive, spaces or underscores both accepted):

| Header | Aliases | Meaning |
|---|---|---|
| `Component` | `component`, `name` | Component name. |
| `Low Concentration`  | `low_final_conc`,  `low_conc`,  `low` | Lowest final-media concentration you want to reach. |
| `High Concentration` | `high_final_conc`, `high_conc`, `high` | Highest final-media concentration you want to reach. |

Optional columns:

| Header | Aliases | Meaning |
|---|---|---|
| `Units` | `unit` | Display only (defaults to `mM`). The math is unit-agnostic; just be consistent within a row. |
| `Max Stock Conc` | `max_stock_conc`, `max_stock`, `Max_solubility`, `max_solubility`, `solubility` | Solubility ceiling for the stock you can physically prepare. The planner clips suggestions at this value. Empty cells = no ceiling. |
| `Dilution Factor` | `dilution_factor`, `df` | Preserved on the row but **not used** by the planner. |

Lines starting with `#` are ignored; quoted fields with embedded commas are
supported; column order does not matter; CRLF and BOM are tolerated.

## Output CSV format

Both plate files have the same schema:

```
Well,Component,Concentration
A1,Phosphates,204.1
A2,NH4SO4,72.55
...
```

- **High plate** (`24-well_stock_plate_high.csv`): suggested high stocks, row
  A wells 1–6; wraps into row B if you have 7–12 components.
- **Low plate** (`24-well_stock_plate_low.csv`): suggested low stocks, row C
  wells 1–6; wraps into row D for 7–12 components.
- More than 12 components is rejected with an error.

## The math

For one component, conservation of mass gives `V_s = C_f · V_f / C_s`,
where `C_f` is the desired final concentration in the well and `C_s` is the
stock concentration. The reachable range of a single stock is therefore

```
C_f ∈ [Vmin · C_s / Vf,  Vmax · C_s / Vf]
```

— a fixed `Vmax/Vmin`-fold band.

`suggestStocks` chooses two stocks by:

1. Setting the crossover at the geometric mean `√(Cmin · Cmax)` of the target.
2. Sizing the **low** stock so its reachable max sits at `crossover · √overlap`.
3. Sizing the **high** stock so its reachable min sits at `crossover / √overlap`.
4. Clipping the high stock at `Max Stock Conc` if provided.

When `Cmax / Cmin ≤ Vmax / Vmin` (a single stock would suffice), the planner
returns one stock centered on the target and flags it as `singleStock`.

## Running the tests

Open `tests.html` in a browser. Headless via a local server:

```bash
python3 -m http.server 8765 --directory stock_planner_web
# then visit http://localhost:8765/tests.html
```

## What's next

Generating per-well **target-concentration assignments** and a Hamilton
worklist (which stock + how many µL into which destination well) is not
included in this app — pending design decisions on plate layout for the
destination side.

> Copied from [saadnaseem/media_optimization_workflow](https://github.com/saadnaseem/media_optimization_workflow) (`Stock_concentrations/`). `pipeline/stock_planner.py` is its Python port plus a shared well budget.
