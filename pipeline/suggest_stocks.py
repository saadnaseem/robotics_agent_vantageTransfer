"""
suggest_stocks.py — propose HIGH/LOW stock concentrations that make THIS design dispensable
(spec sdd/specs/003-stock-suggest-from-design).

Scoring uses the engine's own rule (feasibility.plan_well), vectorised over all conditions and all
stock-tier combinations so a candidate stock set is scored in milliseconds. `plan_many` is tested to
give the same answer as plan_well for every condition, so the proposal's predicted counts are what
`harness.py run` will produce after adoption.

Search (bounded, deterministic):
    seeds   = current stocks, and the spec-004 range plan for the design's observed ranges
    round k = try every single move: one component's HIGH or LOW stock × or ÷ a step factor
              (rounded to 3 significant figures, within solubility caps, HIGH > every target, LOW < HIGH);
              keep the best move if it improves the score; stop when no move helps or after max_rounds
    score   = (excluded wells, sub-minimum transfers, shortfall µL, sub-min water top-ups, stocks changed)
              — lexicographic, lower is better

Never edits input/. Writes output/stock_proposal.csv and output/stock_proposal/ (seed-schema CSVs + report).
Adopt with: python harness.py adopt-stocks --from ../output/stock_proposal --yes

CLI:  python suggest_stocks.py [--profile ../profiles/media-opt.yaml] [--components ../input/components.csv]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

import feasibility
import media_transfer as mt
import stock_planner as sp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULTS = {"max_rounds": 5, "step_factors": [1.25, 1.5, 2, 3], "sig_figs": 3}
EPS = 1e-6
_ROUND2 = np.vectorize(lambda x: round(float(x), 2) if np.isfinite(x) else x, otypes=[float])


# --------------------------------------------------------------------------- #
# Vectorised plan_well
# --------------------------------------------------------------------------- #
@dataclass
class Plans:
    feasible: np.ndarray        # (n_cond,) bool
    n_sub: np.ndarray           # (n_cond,) int — component doses < vmin
    deficit: np.ndarray         # (n_cond,) float — Σ (vmin − dose) over sub-min doses
    total: np.ndarray           # (n_cond,) float — Σ doses (µL)
    low: np.ndarray             # (n_cond, n_comp) bool — LOW stock chosen


class Scorer:
    """Scores stock sets against a fixed design with the engine's per-well rule."""

    def __init__(self, targets: np.ndarray, comps: list[str], wells: np.ndarray, well_volume: float,
                 fixed_base: float, vmin: float, hard_min: float, allow_sub_min: bool, is_control=None):
        self.T = np.nan_to_num(np.asarray(targets, dtype=float))
        self.comps, self.wells = comps, np.asarray(wells, dtype=float)
        self.V, self.budget, self.vmin = well_volume, well_volume - fixed_base, vmin
        self.floor = hard_min if allow_sub_min else vmin
        m = len(comps)
        if m > 14:
            raise ValueError(f"{m} components: the exhaustive per-well search supports at most 14")
        idx = np.arange(2 ** m)
        # bit j of combo i (comp 0 = most significant) — same order as itertools.product(high, low)
        self.B = ((idx[:, None] >> (m - 1 - np.arange(m))[None, :]) & 1).astype(float)   # 1 = LOW
        self.nz = self.T > EPS
        self.is_control = np.zeros(self.T.shape[0], bool) if is_control is None else np.asarray(is_control, bool)

    def plan_many(self, tiers: dict) -> Plans:
        T, nz, B, V = self.T, self.nz, self.B, self.V
        def vols(level):
            conc = np.array([tiers.get(c, {}).get(level) or np.nan for c in self.comps], dtype=float)
            with np.errstate(divide="ignore", invalid="ignore"):
                raw = T * V / conc[None, :]
            v = _ROUND2(raw)                     # Python round(x, 2), exactly as plan_well does
            exists = np.isfinite(conc)[None, :] & np.ones_like(T, dtype=bool)
            return np.where(nz, v, 0.0), exists
        vh, eh = vols("high")
        vl, el = vols("low")
        ok_h = ~nz | (eh & (vh >= self.floor - EPS) & (vh <= self.budget + EPS))
        ok_l = ~nz | (el & (vl >= self.floor - EPS) & (vl <= self.budget + EPS))
        pref_low = nz & ~(eh & (vh >= self.vmin - EPS)) & el            # greedy rule: HIGH if >= vmin, else LOW
        vh = np.where(eh, vh, 0.0)                       # a missing tier must never leak NaN into the matmuls
        vl = np.where(el, vl, 0.0)
        vh0, vl0 = np.where(ok_h, vh, 0.0), np.where(ok_l, vl, 0.0)
        nb = 1.0 - B
        invalid = ((~ok_h).astype(float) @ nb.T + (~ok_l).astype(float) @ B.T) > 0
        # doses are exact multiples of 0.01 µL: sum in integer centi-µL so the total equals round(sum, 2)
        ch, cl = np.rint(vh0 * 100), np.rint(vl0 * 100)
        total = (ch @ nb.T + cl @ B.T) / 100.0
        sub_h = (nz & eh & (vh < self.vmin - EPS)).astype(float)
        sub_l = (nz & el & (vl < self.vmin - EPS)).astype(float)
        n_sub = sub_h @ nb.T + sub_l @ B.T
        deficit = np.round(np.where(sub_h > 0, self.vmin - vh, 0.0) @ nb.T + np.where(sub_l > 0, self.vmin - vl, 0.0) @ B.T, 4)
        moved = (pref_low & nz).astype(float) @ nb.T + (~pref_low & nz).astype(float) @ B.T
        feas = ~invalid & (total <= self.budget + EPS)
        # zero-target components: both tiers "valid" with 0 µL; force the HIGH bit so they never count as moved
        zero_low = ((~nz).astype(float) @ B.T) > 0
        feas &= ~zero_low
        INF = np.inf
        key1 = np.where(feas, n_sub, INF)
        m1 = key1.min(axis=1, keepdims=True)
        sel = feas & (key1 == m1)
        key2 = np.where(sel, deficit, INF)
        sel &= key2 == key2.min(axis=1, keepdims=True)
        key3 = np.where(sel, moved, INF)
        sel &= key3 == key3.min(axis=1, keepdims=True)
        key4 = np.where(sel, total, INF)
        sel &= key4 == key4.min(axis=1, keepdims=True)
        any_ok = sel.any(axis=1)
        best = np.argmax(sel, axis=1)                                    # first combo meeting all keys
        rows = np.arange(T.shape[0])
        return Plans(feasible=any_ok, n_sub=np.where(any_ok, n_sub[rows, best], 0).astype(int),
                     deficit=np.where(any_ok, deficit[rows, best], 0.0),
                     total=np.where(any_ok, total[rows, best], 0.0), low=B[best].astype(bool) & nz)

    def score(self, tiers: dict, baseline: dict | None = None) -> dict:
        p = self.plan_many(tiers)
        w = self.wells
        water = self.budget - p.total
        water_small = p.feasible & (water > EPS) & (water < self.vmin - EPS)
        changed = 0
        if baseline is not None:
            changed = sum(1 for c in self.comps for lvl in ("high", "low")
                          if not _same(tiers.get(c, {}).get(lvl), baseline.get(c, {}).get(lvl)))
        excluded = float((w * ~p.feasible).sum())
        sub_min = float((w * (p.n_sub + water_small)).sum())
        shortfall = float((w * p.deficit).sum())
        ctrl_excluded = float((w * (~p.feasible & self.is_control)).sum())   # an excluded control FAILs the harness
        return {"key": (ctrl_excluded, excluded, sub_min, round(shortfall, 2), float((w * water_small).sum()), changed),
                "excluded_wells": int(excluded), "sub_min_transfers": int(sub_min),
                "sub_min_water": int((w * water_small).sum()), "shortfall_uL": round(shortfall, 2),
                "stocks_changed": changed, "infeasible_conditions": np.flatnonzero(~p.feasible).tolist()}


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1.0)


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #
def bounds_ok(tiers: dict, comp: str, max_target: float, cap: float | None) -> bool:
    h, l = tiers[comp].get("high"), tiers[comp].get("low")
    if h is not None and (h <= max_target * (1 + 1e-9) or (cap is not None and h > cap * (1 + 1e-12))):
        return False
    if l is not None and (l <= 0 or (h is not None and l > h) or (cap is not None and l > cap * (1 + 1e-12))):
        return False
    return True


def search(scorer: Scorer, start: dict, baseline: dict, max_target: dict, caps: dict,
           max_rounds: int, factors: list[float], sig: int) -> tuple[dict, dict, list[dict]]:
    cur = {c: dict(v) for c, v in start.items()}
    cur_score = scorer.score(cur, baseline)
    log = []
    for rnd in range(1, max_rounds + 1):
        best = None
        for comp in scorer.comps:
            for lvl in ("high", "low"):
                base = cur[comp].get(lvl)
                if base is None:
                    continue
                for f in factors:
                    for direction in (f, 1 / f):
                        cand_val = sp._round_sig(base * direction, sig, "near")
                        if _same(cand_val, base):
                            continue
                        cand = {c: dict(v) for c, v in cur.items()}
                        cand[comp][lvl] = cand_val
                        if not bounds_ok(cand, comp, max_target[comp], caps.get(comp)):
                            continue
                        s = scorer.score(cand, baseline)
                        if s["key"] < (best[0]["key"] if best else cur_score["key"]):
                            best = (s, cand, comp, lvl, base, cand_val)
        if best is None:
            log.append({"round": rnd, "move": None, "note": "no single move improves the score — stopped"})
            break
        s, cand, comp, lvl, old, new = best
        log.append({"round": rnd, "move": f"{comp} {lvl.upper()} {sp.fmt_num(old)} → {sp.fmt_num(new)}",
                    "excluded_wells": s["excluded_wells"], "sub_min_transfers": s["sub_min_transfers"]})
        cur, cur_score = cand, s
    else:
        log.append({"round": max_rounds, "move": None, "note": f"stopped after max_rounds={max_rounds}"})
    return cur, cur_score, log


# --------------------------------------------------------------------------- #
# Inputs / outputs
# --------------------------------------------------------------------------- #
def load_inputs(profile: dict, components_csv: Path | None):
    params = profile["params"]
    design = pd.read_csv(profile["inputs"]["design"])
    design.columns = [c.strip() for c in design.columns]
    comps = [c for c in design.columns if c not in ("Condition_ID", "is_control")]
    high = mt.load_seed_plate(profile["inputs"]["stock_high"], params["high_plate_name"], params, "high")
    low = mt.load_seed_plate(profile["inputs"]["stock_low"], params["low_plate_name"], params, "low")
    tiers = feasibility.tiers_from_lookup(mt.build_stock_lookup(high, low, params["high_plate_name"], params["low_plate_name"]))
    tiers = {c: {"high": tiers.get(c, {}).get("high"), "low": tiers.get(c, {}).get("low")} for c in comps}
    caps, units = {}, {}
    if components_csv and components_csv.exists():
        parsed = sp.parse_components_csv(components_csv.read_text())
        for r in parsed["rows"]:
            caps[r["name"]], units[r["name"]] = r["CsMax"], r["units"]
    # wells per condition = how often it appears in the layout (controls are on every plate)
    assigned = profile["outputs"]["design_assigned"]
    if Path(assigned).exists():
        counts = pd.read_csv(assigned)["Condition_ID"].astype(str).value_counts()
        wells = design["Condition_ID"].astype(str).map(counts).fillna(profile["layout"]["replicates"]).to_numpy()
    else:
        wells = np.full(len(design), profile["layout"]["replicates"], dtype=float)
    return design, comps, tiers, caps, units, wells


def planner_seed(design: pd.DataFrame, comps: list[str], caps: dict, units: dict, params: dict) -> dict | None:
    rows = []
    for c in comps:
        v = design[c][design[c] > 0]
        if v.empty:
            continue
        rows.append({"name": c, "Cmin": float(v.min()), "Cmax": float(v.max()), "units": units.get(c, "mM"), "CsMax": caps.get(c)})
    s = sp.planner_settings()
    rep = sp.plan_stocks(rows, params["well_volume"], params["fixed_base_volume"], params["min_transfer_volume"],
                         params["max_tip_volume"], s["overlap"], s["headroom"], int(s["sig_figs"]),
                         params["source_columns"], params.get("hard_min_transfer_volume", 1.0))
    if not rep["components"]:
        return None
    seed = {c["name"]: {"high": c["CsHigh"], "low": c["CsLow"]} for c in rep["components"]}   # single stock: LOW = HIGH
    return {c: seed.get(c, {"high": None, "low": None}) for c in comps}


def suggest(profile: dict, components_csv: Path | None, settings: dict | None = None) -> dict:
    settings = {**DEFAULTS, **(settings or {})}
    params = profile["params"]
    design, comps, baseline, caps, units, wells = load_inputs(profile, components_csv)
    from build_design import is_control_value
    ctrl = design["is_control"].map(is_control_value).to_numpy() if "is_control" in design else None
    scorer = Scorer(design[comps].to_numpy(), comps, wells, params["well_volume"], params["fixed_base_volume"],
                    params["min_transfer_volume"], params.get("hard_min_transfer_volume", 1.0),
                    bool(params.get("allow_sub_min_transfers", False)), ctrl)
    max_target = {c: float(design[c].max()) for c in comps}
    base_score = scorer.score(baseline, baseline)
    seeds = {"current stocks": baseline}
    ps = planner_seed(design, comps, caps, units, params)
    if ps and all(bounds_ok(ps, c, max_target[c], caps.get(c)) for c in comps):
        seeds["range plan (spec 004)"] = ps
    seed_scores = {name: scorer.score(t, baseline) for name, t in seeds.items()}
    # Search from EVERY seed; the score's last key is "stocks changed", so among equally good results the
    # one closest to today's stocks wins (cheapest to prepare).
    results = {name: search(scorer, t, baseline, max_target, caps, int(settings["max_rounds"]),
                            list(settings["step_factors"]), int(settings["sig_figs"])) for name, t in seeds.items()}
    start_name = min(results, key=lambda n: results[n][1]["key"])
    best, best_score, log = results[start_name]
    alternatives = {n: {**_public(res[1]), "stocks": res[0]} for n, res in results.items() if n != start_name}
    if best_score["key"] >= base_score["key"]:                       # never propose something worse than today
        best, best_score = baseline, base_score
    ids = design["Condition_ID"].astype(str).tolist()
    is_ctrl = design["is_control"].astype(str).str.strip().str.lower().isin(["true", "t", "1", "yes", "y", "control", "ctrl"]) \
        if "is_control" in design else pd.Series(False, index=design.index)
    left = [ids[i] for i in best_score["infeasible_conditions"]]
    ctrl_left = [ids[i] for i in best_score["infeasible_conditions"] if is_ctrl.iloc[i]]
    status = ("CURRENT_OK" if base_score["excluded_wells"] == 0 and base_score["sub_min_transfers"] == 0 else
              "FEASIBLE" if best_score["excluded_wells"] == 0 and best_score["sub_min_transfers"] == 0 else
              "FEASIBLE_WITH_FLAGS" if best_score["excluded_wells"] == 0 else "PARTIAL")
    remedies = []
    if left:
        rep = feasibility.run_iterations(design[design["Condition_ID"].astype(str).isin(left)],
                                         {c: best[c] for c in comps}, params["well_volume"], params["fixed_base_volume"],
                                         params["min_transfer_volume"], params.get("hard_min_transfer_volume", 1.0))
        remedies = rep.get("advice", [])
    return {"status": status, "seed_used": start_name, "baseline": _public(base_score), "proposal": _public(best_score),
            "seeds": {k: _public(v) for k, v in seed_scores.items()}, "rounds": log, "alternatives": alternatives, "remaining_infeasible": left,
            "controls_infeasible": ctrl_left, "remedies": remedies, "caps": caps, "units": units,
            "baseline_stocks": baseline, "proposed_stocks": best, "components": comps,
            "settings": settings, "params_used": {k: params.get(k) for k in (
                "well_volume", "fixed_base_volume", "min_transfer_volume", "hard_min_transfer_volume",
                "allow_sub_min_transfers")}}


def _public(score: dict) -> dict:
    return {k: v for k, v in score.items() if k not in ("key", "infeasible_conditions")}


def report_markdown(r: dict) -> str:
    b, p = r["baseline"], r["proposal"]
    L = [f"# Stock proposal — {r['status']}", "",
         f"Scored with the engine's own per-well rule on the current design (seed: {r['seed_used']}). "
         "Predicted numbers = what `harness.py run` reports after adoption.", "",
         "| | Excluded wells | Sub-min transfers (incl. water) | Shortfall µL | Stocks changed |", "|---|---|---|---|---|",
         f"| Current stocks | {b['excluded_wells']} | {b['sub_min_transfers']} | {b['shortfall_uL']} | 0 |",
         f"| **Proposal** | **{p['excluded_wells']}** | **{p['sub_min_transfers']}** | {p['shortfall_uL']} | {p['stocks_changed']} |", ""]
    for name, s in r["seeds"].items():
        L.append(f"- start *{name}*: {s['excluded_wells']} excluded, {s['sub_min_transfers']} sub-min before search")
    for name, a in r.get("alternatives", {}).items():
        L.append(f"- alternative (search from *{name}*): {a['excluded_wells']} excluded, {a['sub_min_transfers']} sub-min, "
                 f"{a['stocks_changed']} stocks changed — in stock_proposal.json › alternatives")
    L += ["", "| Component | HIGH now → proposed | LOW now → proposed | Cap |", "|---|---|---|---|"]
    for c in r["components"]:
        bh, bl = r["baseline_stocks"][c]["high"], r["baseline_stocks"][c]["low"]
        ph, pl = r["proposed_stocks"][c]["high"], r["proposed_stocks"][c]["low"]
        arrow = lambda a, z: sp.fmt_num(a) if _same(a, z) else f"{sp.fmt_num(a)} → **{sp.fmt_num(z)}**"  # noqa: E731
        cap = r["caps"].get(c)
        L.append(f"| {c} | {arrow(bh, ph)} | {arrow(bl, pl)} | {'TODO (placeholder)' if cap is None else sp.fmt_num(cap)} |")
    L += ["", "**Search log**", ""] + [f"- round {x['round']}: {x['move'] or x['note']}"
                                         + (f" → {x['excluded_wells']} excluded, {x['sub_min_transfers']} sub-min" if x.get("move") else "")
                                         for x in r["rounds"]]
    if r["status"] == "PARTIAL":
        L += ["", f"## ⚠ NOT FULLY RESOLVED — {len(r['remaining_infeasible'])} condition(s) still cannot be dispensed",
              "Changing stocks alone cannot fit these; options (scientist decides): lower the targets, raise "
              "well_volume, or accept them as excluded (flagged).", ""]
        if r["controls_infeasible"]:
            L.append(f"**Control condition(s) affected: {r['controls_infeasible']} — the harness will FAIL until fixed.**")
        L += ["| Condition | Needed µL | Budget µL | Reduction needed |", "|---|---|---|---|"]
        for a in r["remedies"]:
            L.append(f"| {a['condition']} | {a['needed_uL']} | {a['budget_uL']:g} | {a['required_reduction_pct']}% |")
    if any(v is None for v in r["caps"].values()) or not r["caps"]:
        L += ["", "⚠ Solubility caps are placeholders (blank in `input/components.csv`): confirm every proposed stock can be prepared."]
    if r["status"] == "CURRENT_OK":
        L += ["", "Current stocks already fit every well with no sub-minimum transfers — nothing to adopt."]
    else:
        L += ["", "Adopt (archives current stock files first): `python harness.py adopt-stocks --from ../output/stock_proposal --yes`"]
    return "\n".join(L) + "\n"


def write_outputs(r: dict, profile: dict) -> Path:
    out = profile["outputs"]["directory"]
    d = out / "stock_proposal"
    d.mkdir(parents=True, exist_ok=True)
    for stale in ("stock_high_S1.csv", "stock_low_S1.csv"):
        (d / stale).unlink(missing_ok=True)
    (d / "stock_proposal.json").write_text(json.dumps(r, indent=2, default=float) + "\n")
    (d / "stock_proposal.md").write_text(report_markdown(r))
    rows = ["Component,current_high,current_low,proposed_high,proposed_low,cap,change_reason"]
    for c in r["components"]:
        b, p = r["baseline_stocks"][c], r["proposed_stocks"][c]
        reason = "unchanged" if _same(b["high"], p["high"]) and _same(b["low"], p["low"]) else "search move (see log)"
        cap = r["caps"].get(c)
        rows.append(",".join(sp.csv_escape(x) for x in (c, sp.fmt_num(b["high"]), sp.fmt_num(b["low"]), sp.fmt_num(p["high"]),
                                                        sp.fmt_num(p["low"]), "" if cap is None else sp.fmt_num(cap), reason)))
    (out / "stock_proposal.csv").write_text("\n".join(rows) + "\n")
    if r["status"] != "CURRENT_OK":
        wells = sp.current_well_map(profile["inputs"]["stock_high"], profile["inputs"]["stock_low"])
        comps = [{"name": c, "CsHigh": r["proposed_stocks"][c]["high"], "CsLow": r["proposed_stocks"][c]["low"],
                  "well_high": wells.get(c, {}).get("high"), "well_low": wells.get(c, {}).get("low")}
                 for c in r["components"]]
        hi = [x for x in comps if x["CsHigh"] is not None]
        lo = [{**x, "CsLow": x["CsLow"] if x["CsLow"] is not None else x["CsHigh"]} for x in hi]   # one LOW row per component
        (d / "stock_high_S1.csv").write_text(sp.build_plate_csv(hi, "high", wells_per_row=12))
        (d / "stock_low_S1.csv").write_text(sp.build_plate_csv(lo, "low", wells_per_row=12))
    return d


def main(argv: list[str] | None = None) -> int:
    from profile import default_profile_path, load_profile
    ap = argparse.ArgumentParser(description="Propose stock concentrations for the current design (spec 003)")
    ap.add_argument("--profile", type=Path, default=None)
    ap.add_argument("--components", type=Path, default=ROOT / sp.planner_settings().get("components_file", "input/components.csv"))
    args = ap.parse_args(argv)
    profile = load_profile((args.profile or default_profile_path(ROOT)).resolve(), root=ROOT)
    settings = {**DEFAULTS, **{k: v for k, v in sp.planner_settings().items() if k in DEFAULTS}}
    r = suggest(profile, args.components, settings)
    d = write_outputs(r, profile)
    print(report_markdown(r))
    print(f"Wrote {d}/ and {profile['outputs']['directory'] / 'stock_proposal.csv'} (inputs untouched)")
    return {"CURRENT_OK": 0, "FEASIBLE": 0, "FEASIBLE_WITH_FLAGS": 2, "PARTIAL": 2}[r["status"]]


if __name__ == "__main__":
    sys.exit(main())
