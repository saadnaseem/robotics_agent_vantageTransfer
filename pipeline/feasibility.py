"""
feasibility.py — per-well stock selection that respects the well's volume budget.

Why this exists
---------------
The legacy ("greedy") rule picks HIGH stock when its volume is >= min_transfer_volume, otherwise
LOW. A target just under the HIGH threshold then needs a LOW-stock volume that is ~10-30x larger,
and the sum of doses can exceed what the well can hold (well_volume - fixed_base_volume).

`plan_well` instead searches the stock-tier combinations for each well and picks the best one that
FITS. Policy (agreed with the scientist):

  1. Prefer assignments with NO transfer below min_transfer_volume (accurate pipetting).
  2. If none fits and sub-min transfers are allowed, use as few / as small a shortfall as possible,
     never below hard_min_transfer_volume. Every sub-min transfer is FLAGGED.
  3. Among equals, stay as close as possible to the greedy choice (so unaffected wells are unchanged).
  4. If nothing fits, the well is infeasible: it is EXCLUDED and FLAGGED (never silently overfilled).

CLI (analysis only — changes nothing):
    python feasibility.py            # iterations report -> output/design_repair_report.{json,md}

The report runs a bounded number of repair iterations (default 3) and stops, flagging clearly,
when the design still cannot be dispensed. It never edits design.csv.
"""

from __future__ import annotations

import itertools
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


@dataclass
class WellPlan:
    feasible: bool
    levels: dict = field(default_factory=dict)      # comp -> 'high' | 'low'
    volumes: dict = field(default_factory=dict)     # comp -> uL (rounded to 2 dp)
    sub_min: list = field(default_factory=list)     # comps dosed below min_transfer_volume
    switched: list = field(default_factory=list)    # comps whose tier differs from the greedy choice
    total: float = 0.0
    reason: str = ""
    needed_min_total: float = 0.0                   # smallest achievable total (when infeasible)


def stock_conc(entry_list):
    """Numeric concentration of the first well of a tier (engine convention), or None."""
    if not entry_list:
        return None
    first = entry_list[0] if isinstance(entry_list, list) else entry_list
    c = first.get("conc")
    if isinstance(c, str):
        try:
            c = float(c.lower().replace("x", "").strip())
        except ValueError:
            return None
    try:
        c = float(c)
    except (TypeError, ValueError):
        return None
    return c if c > 0 else None


def tiers_from_lookup(stock_lookup: dict) -> dict:
    """{comp: {'high': conc|None, 'low': conc|None}} from media_transfer.build_stock_lookup()."""
    return {comp: {lvl: stock_conc(t.get(lvl)) for lvl in ("high", "low")}
            for comp, t in stock_lookup.items()}


def preferred_level(vols: dict, vmin: float, eps: float = 1e-6):
    """Greedy rule: HIGH if its volume >= vmin, else LOW if available, else HIGH."""
    h, l = vols.get("high"), vols.get("low")
    if h is not None and h >= vmin - eps:
        return "high"
    if l is not None:
        return "low"
    return "high" if h is not None else None


def plan_well(targets: dict, tiers: dict, well_volume: float, budget: float, vmin: float,
              hard_min: float, allow_sub_min: bool, eps: float = 1e-6) -> WellPlan:
    """Choose a stock tier per component so that sum(volumes) <= budget (see module doc).

    targets : {component: target conc}   (0 / NaN components are skipped)
    tiers   : {component: {'high': conc|None, 'low': conc|None}}
    """
    comps = [c for c, t in targets.items() if pd.notna(t) and t > eps]
    floor = hard_min if allow_sub_min else vmin
    options, preferred = {}, {}
    for c in comps:
        t = tiers.get(c)
        if t is None:
            return WellPlan(False, reason=f"{c}: not on any stock plate")
        vols = {lvl: round(targets[c] * well_volume / conc, 2)
                for lvl, conc in t.items() if conc}
        preferred[c] = preferred_level(vols, vmin, eps)
        options[c] = [(lvl, v) for lvl, v in vols.items() if v >= floor - eps and v <= budget + eps]
        if not options[c]:
            return WellPlan(False, reason=f"{c}: no stock gives a dose in [{floor:g}, {budget:g}] uL "
                                          f"(doses: {vols})")
    if not comps:
        return WellPlan(True)

    min_total = round(sum(min(v for _, v in options[c]) for c in comps), 2)
    best, best_score = None, None
    for combo in itertools.product(*(options[c] for c in comps)):
        total = round(sum(v for _, v in combo), 2)
        if total > budget + eps:
            continue
        n_sub = sum(1 for _, v in combo if v < vmin - eps)
        deficit = sum(vmin - v for _, v in combo if v < vmin - eps)
        moved = sum(1 for c, (lvl, _) in zip(comps, combo) if lvl != preferred[c])
        score = (n_sub, round(deficit, 4), moved, total)
        if best_score is None or score < best_score:
            best, best_score = combo, score
    if best is None:
        return WellPlan(False, needed_min_total=min_total,
                        reason=f"needs >= {min_total:g} uL but only {budget:g} uL fit "
                               f"({min_total - budget:.1f} uL over even with the smallest doses)")
    levels = {c: lvl for c, (lvl, _) in zip(comps, best)}
    volumes = {c: v for c, (_, v) in zip(comps, best)}
    return WellPlan(True, levels, volumes,
                    sub_min=[c for c in comps if volumes[c] < vmin - eps],
                    switched=[c for c in comps if levels[c] != preferred[c]],
                    total=round(sum(volumes.values()), 2))


def greedy_total(targets: dict, tiers: dict, well_volume: float, vmin: float) -> float:
    """Sum of doses under the legacy greedy rule (ignores components with no stock)."""
    tot = 0.0
    for c, t in targets.items():
        if pd.isna(t) or t <= 1e-6 or c not in tiers:
            continue
        vols = {lvl: round(t * well_volume / conc, 2) for lvl, conc in tiers[c].items() if conc}
        lvl = preferred_level(vols, vmin)
        if lvl:
            tot += vols[lvl]
    return round(tot, 2)


# --------------------------------------------------------------------------- #
# Repair iterations (analysis only)
# --------------------------------------------------------------------------- #
def run_iterations(design: pd.DataFrame, tiers: dict, well_volume: float, fixed_base: float,
                   vmin: float, hard_min: float, max_iterations: int = 3) -> dict:
    """Bounded repair loop over design conditions. Returns a JSON-able report. Never edits the design."""
    budget = well_volume - fixed_base
    comps = [c for c in design.columns if c not in ("Condition_ID", "is_control") and c in tiers]
    conds = {str(r["Condition_ID"]): {c: float(r[c]) for c in comps} for _, r in design.iterrows()}

    def evaluate(allow_sub_min: bool, greedy: bool):
        infeasible, sub_min = {}, {}
        for cid, tg in conds.items():
            if greedy:
                tot = greedy_total(tg, tiers, well_volume, vmin)
                if tot > budget + 1e-6:
                    infeasible[cid] = {"needed_uL": tot}
                continue
            p = plan_well(tg, tiers, well_volume, budget, vmin, hard_min, allow_sub_min)
            if not p.feasible:
                infeasible[cid] = {"needed_uL": p.needed_min_total or None, "reason": p.reason}
            elif p.sub_min:
                sub_min[cid] = {c: p.volumes[c] for c in p.sub_min}
        return infeasible, sub_min

    iters = []
    schedule = [
        ("baseline: greedy stock choice (legacy rule)", True, False),
        ("iteration 1: budget-aware stock choice, no sub-minimum transfers", False, False),
        ("iteration 2: budget-aware, sub-minimum transfers allowed and flagged", False, True),
    ][: max_iterations + 1]
    prev = None
    for name, greedy, allow in schedule:
        inf, sub = evaluate(allow, greedy)
        iters.append({"step": name, "infeasible_conditions": len(inf), "sub_min_conditions": len(sub),
                      "sub_min_transfers": sum(len(v) for v in sub.values()),
                      "improved": None if prev is None else len(inf) < prev})
        prev = len(inf)
        last_inf, last_sub = inf, sub

    # Iteration 3 (proposal only): uniform down-scaling of the leftover conditions, a few shrink steps.
    proposal = []
    for cid in sorted(last_inf):
        need = last_inf[cid].get("needed_uL")
        if not need or max_iterations < 3:
            continue
        scale, ok_plan = round(0.995 * budget / need, 4), None
        for _ in range(5):
            scaled = {c: v * scale for c, v in conds[cid].items()}
            plan = plan_well(scaled, tiers, well_volume, budget, vmin, hard_min, True)
            if plan.feasible:
                ok_plan = plan
                break
            scale = round(scale * 0.99, 4)
        proposal.append({"condition": cid, "scale": scale if ok_plan else None,
                         "feasible_after_scaling": bool(ok_plan),
                         "sub_min_after_scaling": sorted(ok_plan.sub_min) if ok_plan else [],
                         "scaled_targets": {c: round(v * scale, 6) for c, v in conds[cid].items()} if ok_plan else {}})
    if proposal:
        iters.append({"step": "iteration 3: PROPOSAL only — uniformly scale leftover conditions (design not changed)",
                      "infeasible_conditions": sum(1 for p_ in proposal if not p_["feasible_after_scaling"]),
                      "sub_min_conditions": sum(1 for p_ in proposal if p_["sub_min_after_scaling"]),
                      "sub_min_transfers": sum(len(p_["sub_min_after_scaling"]) for p_ in proposal),
                      "improved": None, "proposal_only": True})

    # Final analysis for what is left: how far off, and what stock would fix it (advice only).
    advice = []
    if last_inf:
        for cid in sorted(last_inf, key=lambda k: -(last_inf[k].get("needed_uL") or 0)):
            need = last_inf[cid].get("needed_uL")
            advice.append({"condition": cid, "needed_uL": need, "budget_uL": budget,
                           "required_reduction_pct": round(100 * (1 - budget / need), 1) if need else None,
                           "reason": last_inf[cid].get("reason", "")})
    return {
        "well_volume_uL": well_volume, "fixed_base_uL": fixed_base, "budget_uL": budget,
        "min_transfer_uL": vmin, "hard_min_transfer_uL": hard_min,
        "conditions": len(conds), "iterations": iters,
        "remaining_infeasible": len(last_inf), "remaining_infeasible_ids": sorted(last_inf),
        "sub_min_conditions": last_sub, "advice": advice, "proposal": proposal,
        "status": "FEASIBLE" if not last_inf and not last_sub else
                  "FEASIBLE_WITH_FLAGS" if not last_inf else "PARTIAL",
    }


def report_markdown(rep: dict) -> str:
    L = [f"# Design feasibility report — {rep['status']}", "",
         f"Budget per well: **{rep['budget_uL']:g} µL** (well {rep['well_volume_uL']:g} − fixed base "
         f"{rep['fixed_base_uL']:g}). Min transfer {rep['min_transfer_uL']:g} µL; hard floor "
         f"{rep['hard_min_transfer_uL']:g} µL. {rep['conditions']} conditions.", "",
         "| Step | Infeasible conditions | Conditions with sub-min doses | Sub-min transfers |", "|---|---|---|---|"]
    for it in rep["iterations"]:
        L.append(f"| {it['step']} | {it['infeasible_conditions']} | {it['sub_min_conditions']} | {it['sub_min_transfers']} |")
    L.append("")
    if rep["status"] == "PARTIAL":
        L += [f"## ⚠ NOT FULLY RESOLVED — {rep['remaining_infeasible']} condition(s) cannot be dispensed", "",
              "Try first: `python harness.py suggest-stocks` — proposes stock concentrations that fit this design "
              "(scored with the same rule; adopt with `adopt-stocks --yes`).", "",
              "These wells are EXCLUDED from the worklists and flagged (never overfilled). The design was NOT changed.",
              "To fix: lower these targets, prepare stronger stocks, or raise well_volume (scientist decision).", "",
              "| Condition | Needed µL (smallest possible) | Budget µL | Reduction needed |", "|---|---|---|---|"]
        for a in rep["advice"]:
            if a["needed_uL"] is None:      # a single dose is outside the dispensable range
                L.append(f"| {a['condition']} | n/a | {a['budget_uL']:g} | n/a — {a['reason']} |")
            else:
                L.append(f"| {a['condition']} | {a['needed_uL']} | {a['budget_uL']:g} | {a['required_reduction_pct']}% |")
        L.append("")
    if rep.get("proposal"):
        L += ["### Proposal (NOT applied): uniform scale factor per leftover condition", "",
              "| Condition | Scale | Feasible after scaling |", "|---|---|---|"]
        for p_ in rep["proposal"]:
            L.append(f"| {p_['condition']} | {p_['scale']} | {p_['feasible_after_scaling']} |")
        L += ["", "Scaling changes the experiment (concentrations drop proportionally) — scientist decides. "
                  "Full scaled targets: `output/design_repair_report.json › proposal`.", ""]
    n_sub_now = rep["iterations"][2]["sub_min_transfers"] if len(rep["iterations"]) > 2 else 0
    if n_sub_now:
        L += [f"## Flagged: {n_sub_now} sub-minimum transfer(s) in "
              f"{rep['iterations'][2]['sub_min_conditions']} condition(s)", "",
              "Pipetting below the minimum is less accurate but allowed (agreed); verify at the bench.", ""]
    return "\n".join(L) + "\n"


def analyze_profile(profile: dict) -> dict:
    """Run feasibility iterations for a loaded harness profile. Writes report under outputs.directory.

    Never edits design.csv. Returns the report dict (same shape as run_iterations).
    """
    import media_transfer as mt

    params = profile["params"]
    design_path = profile["inputs"]["design"]
    high = mt.load_seed_plate(profile["inputs"]["stock_high"], params["high_plate_name"], params, "high")
    low = mt.load_seed_plate(profile["inputs"]["stock_low"], params["low_plate_name"], params, "low")
    tiers = tiers_from_lookup(
        mt.build_stock_lookup(high, low, params["high_plate_name"], params["low_plate_name"])
    )
    design = pd.read_csv(design_path)
    design.columns = [c.strip() for c in design.columns]
    rep = run_iterations(
        design,
        tiers,
        params["well_volume"],
        params["fixed_base_volume"],
        params["min_transfer_volume"],
        params.get("hard_min_transfer_volume", 1.0),
    )
    out_dir = Path(profile["outputs"]["directory"])
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "design_repair_report.json").write_text(json.dumps(rep, indent=2) + "\n")
    (out_dir / "design_repair_report.md").write_text(report_markdown(rep))
    print(report_markdown(rep))
    print(f"Wrote {out_dir / 'design_repair_report.md'}")
    return rep


def main() -> int:
    """`python feasibility.py` — report for the default profile (changes nothing but the report files)."""
    from profile import default_profile_path, load_profile
    rep = analyze_profile(load_profile(default_profile_path(ROOT), root=ROOT))
    return 0 if rep["status"] != "PARTIAL" else 2


if __name__ == "__main__":
    sys.exit(main())
