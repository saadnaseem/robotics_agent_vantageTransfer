"""
stock_planner.py — recommend a HIGH and a LOW stock concentration per component from target ranges
(spec sdd/specs/004-stock-planner-from-ranges).

Part 1 is a faithful Python port of the browser planner's pure logic
(github.com/saadnaseem/media_optimization_workflow › Stock_concentrations/core.js):
reachable_range, volume_for, suggest_stocks, coverage, parse_components_csv, build_plate_csv, fmt_num.

Part 2 adds what the browser tool does not do: the SHARED WELL BUDGET. The browser tool sizes each
component with the full Vmax independently, so ten components can each look fine and still overflow
one well together. Here each component i gets its own volume ceiling Vmax_i, chosen so that the sum of
all components' worst-case volumes fits in (well_volume − fixed_base) × headroom:

    two stocks covering a ratio r = Cmax/Cmin need  Vmax_i >= Vmin · sqrt(overlap · r)
    one stock (r <= overlap)                    needs Vmax_i >= Vmin · r
    a solubility cap that clips the HIGH stock  needs Vmax_i >= Cmax · Vf / cap

Slack is shared out in proportion to need (capped at the robot's single-dose maximum). If even the
minimum needs do not fit, the plan is INFEASIBLE and the report gives the well volume / range cuts
that would fit. Then concentrations are rounded to a preparable precision without losing coverage.

CLI (writes only output/stock_plan/, never input/):
    python stock_planner.py [--components ../input/components.csv] [--profile ../profiles/media-opt.yaml]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

DEFAULTS = {"overlap": 1.2, "headroom": 0.9, "sig_figs": 3, "components_file": "input/components.csv"}


# =========================================================================== #
# Part 1 — port of core.js (keep behaviour identical; see tests/test_stock_planner.py)
# =========================================================================== #
def reachable_range(Cs: float, Vf: float, Vmin: float, Vmax: float) -> tuple[float, float]:
    if not Vf > 0:
        raise ValueError("Vf must be > 0")
    if not (Vmin > 0 and Vmax > Vmin):
        raise ValueError("Need 0 < Vmin < Vmax")
    if not Cs > 0:
        raise ValueError("Cs must be > 0")
    return (Vmin * Cs / Vf, Vmax * Cs / Vf)


def volume_for(Cf: float, Cs: float, Vf: float) -> float:
    if not Cs > 0:
        raise ValueError("Cs must be > 0")
    return Cf * Vf / Cs


def suggest_stocks(Cmin: float, Cmax: float, Vf: float, Vmin: float, Vmax: float,
                   CsMax: float | None = None, overlap: float = 1.2) -> dict:
    """Two stocks whose reachable bands cover [Cmin, Cmax] (crossover at the geometric mean)."""
    if not (Cmin > 0 and Cmax >= Cmin):
        raise ValueError("Need 0 < Cmin <= Cmax")
    if not (Vf > 0 and Vmin > 0 and Vmax > Vmin):
        raise ValueError("Invalid volumes")
    if CsMax is not None and not CsMax > 0:
        raise ValueError("CsMax must be > 0 if provided")
    if not overlap >= 1:
        raise ValueError("overlap must be >= 1")

    warnings: list[str] = []
    crossover = math.sqrt(Cmin * Cmax)

    if Cmin == Cmax:                                         # single-point target, middle volume
        Cs = Cmin * Vf / ((Vmin + Vmax) / 2)
        clipped = False
        if CsMax is not None and Cs > CsMax:
            Cs, clipped = CsMax, True
            warnings.append("Solubility-clipped at CsMax.")
        reach = reachable_range(Cs, Vf, Vmin, Vmax)
        return {"single_stock": True, "CsLow": Cs, "CsHigh": Cs, "crossover": Cmin, "reach_low": reach,
                "reach_high": reach, "clipped_low": clipped, "clipped_high": clipped, "warnings": warnings}

    if Cmax / Cmin <= Vmax / Vmin:                           # one stock spans the range
        Cs1 = math.sqrt(Cmin * Cmax) * Vf / math.sqrt(Vmin * Vmax)
        clip1 = False
        if CsMax is not None and Cs1 > CsMax:
            Cs1, clip1 = CsMax, True
            warnings.append("Solubility-clipped: lowest target conc may need >Vmax volume.")
        r1 = reachable_range(Cs1, Vf, Vmin, Vmax)
        return {"single_stock": True, "CsLow": Cs1, "CsHigh": Cs1, "crossover": crossover, "reach_low": r1,
                "reach_high": r1, "clipped_low": clip1, "clipped_high": clip1, "warnings": warnings}

    half_ov = math.sqrt(overlap)
    CsLow = (crossover * half_ov) * Vf / Vmax
    CsHigh = (crossover / half_ov) * Vf / Vmin
    clip_low = clip_high = False
    if CsMax is not None and CsHigh > CsMax:
        CsHigh, clip_high = CsMax, True
    if CsMax is not None and CsLow > CsMax:
        CsLow, clip_low = CsMax, True
    reach_low = reachable_range(CsLow, Vf, Vmin, Vmax)
    reach_high = reachable_range(CsHigh, Vf, Vmin, Vmax)
    if clip_high and reach_high[1] < Cmax:
        warnings.append(f"High stock clipped at CsMax — top of target (above {reach_high[1]:.4g}) is unreachable.")
    if clip_low and reach_low[1] < reach_high[0]:
        warnings.append("Low stock clipped at CsMax — bands no longer meet at the crossover; gap likely.")
    return {"single_stock": False, "CsLow": CsLow, "CsHigh": CsHigh, "crossover": crossover,
            "reach_low": reach_low, "reach_high": reach_high, "clipped_low": clip_low,
            "clipped_high": clip_high, "warnings": warnings}


def coverage(Cmin: float, Cmax: float, CsLow: float, CsHigh: float, Vf: float, Vmin: float, Vmax: float) -> dict:
    """Merged covered intervals and uncovered gaps of [Cmin, Cmax]."""
    bands = []
    if CsLow > 0:
        bands.append(reachable_range(CsLow, Vf, Vmin, Vmax))
    if CsHigh > 0 and CsHigh != CsLow:
        bands.append(reachable_range(CsHigh, Vf, Vmin, Vmax))
    bands.sort(key=lambda b: b[0])
    merged: list[list[float]] = []
    for b in bands:
        if not merged or b[0] > merged[-1][1]:
            merged.append([b[0], b[1]])
        else:
            merged[-1][1] = max(merged[-1][1], b[1])
    covered = [[max(lo, Cmin), min(hi, Cmax)] for lo, hi in merged if min(hi, Cmax) >= max(lo, Cmin)]
    gaps: list[list[float]] = []
    if Cmin == Cmax:
        if not covered:
            gaps.append([Cmin, Cmax])
    else:
        cursor = Cmin
        for lo, hi in covered:
            if lo > cursor:
                gaps.append([cursor, lo])
            cursor = max(cursor, hi)
        if cursor < Cmax:
            gaps.append([cursor, Cmax])
    return {"covered": covered, "gaps": gaps, "bands": merged}


_ALIASES = {
    "component": "component", "name": "component",
    "low_concentration": "low_final_conc", "low_final_conc": "low_final_conc", "low_conc": "low_final_conc",
    "low": "low_final_conc",
    "high_concentration": "high_final_conc", "high_final_conc": "high_final_conc", "high_conc": "high_final_conc",
    "high": "high_final_conc",
    "units": "units", "unit": "units",
    "max_stock_conc": "max_stock_conc", "max_stock": "max_stock_conc", "max_solubility": "max_stock_conc",
    "solubility": "max_stock_conc",
    "dilution_factor": "dilution_factor", "df": "dilution_factor",
}


def norm_header(h) -> str:
    k = re.sub(r"[\s\-]+", "_", str(h or "").strip().lower())
    return _ALIASES.get(k, k)


def split_csv_line(line: str) -> list[str]:
    out, cur, in_q, i = [], "", False, 0
    while i < len(line):
        c = line[i]
        if in_q:
            if c == '"' and i + 1 < len(line) and line[i + 1] == '"':
                cur += '"'
                i += 1
            elif c == '"':
                in_q = False
            else:
                cur += c
        elif c == '"':
            in_q = True
        elif c == ",":
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return out


def _num(s: str) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return float("nan")


def parse_components_csv(text: str) -> dict:
    """{'rows': [{name, Cmin, Cmax, units, CsMax, dilution_factor}], 'errors': [{line, name, errors}]}."""
    if not isinstance(text, str):
        raise TypeError("CSV must be a string")
    text = text.lstrip("﻿")
    lines = [l for l in re.split(r"\r\n|\r|\n", text) if l.strip() and not re.match(r"^\s*#", l)]
    if not lines:
        raise ValueError("Empty CSV")
    header = [norm_header(h) for h in split_csv_line(lines[0])]
    for req in ("component", "low_final_conc", "high_final_conc"):
        if req not in header:
            raise ValueError(f"Missing required column: {req}")
    idx = {k: (header.index(k) if k in header else -1)
           for k in ("component", "low_final_conc", "high_final_conc", "units", "max_stock_conc", "dilution_factor")}
    rows, errors = [], []
    for n, line in enumerate(lines[1:], start=2):
        cols = [s.strip() for s in split_csv_line(line)]
        get = lambda k: cols[idx[k]] if 0 <= idx[k] < len(cols) else ""  # noqa: E731
        name, lo, hi = get("component"), _num(get("low_final_conc")), _num(get("high_final_conc"))
        units = get("units") or "mM"
        cs_max = _num(get("max_stock_conc")) if get("max_stock_conc") != "" else None
        df = _num(get("dilution_factor")) if get("dilution_factor") != "" else None
        errs = []
        if not name:
            errs.append("missing component name")
        if not (math.isfinite(lo) and lo > 0):
            errs.append("low_final_conc must be a positive number")
        if not (math.isfinite(hi) and hi > 0):
            errs.append("high_final_conc must be a positive number")
        if math.isfinite(lo) and math.isfinite(hi) and hi < lo:
            errs.append("high_final_conc < low_final_conc")
        if cs_max is not None and not (math.isfinite(cs_max) and cs_max > 0):
            errs.append("max_stock_conc must be a positive number")
        if df is not None and not (math.isfinite(df) and df > 0):
            errs.append("dilution_factor must be a positive number")
        if errs:
            errors.append({"line": n, "name": name, "errors": errs})
            continue
        rows.append({"name": name, "Cmin": lo, "Cmax": hi, "units": units, "CsMax": cs_max, "dilution_factor": df})
    return {"rows": rows, "errors": errors}


def csv_escape(s) -> str:
    s = "" if s is None else str(s)
    return '"' + s.replace('"', '""') + '"' if re.search(r'[",\n]', s) else s


def fmt_num(x) -> str:
    """Plain decimal, ~6 significant figures. Matches JS Number(x.toPrecision(6)).toString() except that values
    below 1e-6 stay plain decimals (JS switches to exponent form) so stock CSVs are always readable."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(x):
        return ""
    if x == 0:
        return "0"
    v = float(f"{x:.6g}")
    if v == int(v) and abs(v) < 1e21:
        return str(int(v))
    return format(Decimal(repr(v)), "f")                    # never exponential (JS prints 0.00001)


def build_plate_csv(components: list[dict], plate: str, wells_per_row: int = 6) -> str:
    """Stock-plate CSV. Browser layout: wells_per_row=6 (HIGH rows A,B / LOW rows C,D).
    Harness seed layout: wells_per_row=12 (HIGH row A, LOW row C, columns 1–12)."""
    if plate not in ("high", "low"):
        raise ValueError("plate must be 'high' or 'low'")
    rows = ["A", "B"] if plate == "high" else ["C", "D"]
    if wells_per_row == 12:
        rows = rows[:1]
    max_n = len(rows) * wells_per_row
    if len(components) > max_n:
        raise ValueError(f"Too many components for the stock plate (max {max_n} for {plate} plate, got {len(components)}).")
    lines = ["Well,Component,Concentration"]
    taken = {c.get("well_" + plate) for c in components if c.get("well_" + plate)}
    if len(taken) != sum(1 for c in components if c.get("well_" + plate)):
        raise ValueError(f"two components were given the same {plate} well")
    free = (f"{r}{k}" for r in rows for k in range(1, wells_per_row + 1))
    for c in components:
        well = c.get("well_" + plate)
        if not well:                                  # first free position that no kept component occupies
            well = next(w for w in free if w not in taken)
            taken.add(well)
        lines.append(f"{well},{csv_escape(c['name'])},{fmt_num(c['CsHigh'] if plate == 'high' else c['CsLow'])}")
    return "\n".join(lines) + "\n"


# =========================================================================== #
# Part 2 — shared well budget, rounding, plan
# =========================================================================== #
@dataclass
class ComponentPlan:
    name: str
    units: str
    Cmin: float
    Cmax: float
    cap: float | None
    vmax_i: float = 0.0              # this component's volume ceiling (µL)
    need_uL: float = 0.0             # minimum ceiling needed to cover the range
    CsHigh: float = 0.0
    CsLow: float = 0.0
    single_stock: bool = False
    reach_high: tuple = ()
    reach_low: tuple = ()
    worst_case_uL: float = 0.0       # largest single dose over the range (legacy HIGH-first rule)
    gaps: list = field(default_factory=list)
    clipped: bool = False
    rounded: bool = False
    flags: list = field(default_factory=list)


def min_volume_needed(Cmin: float, Cmax: float, Vf: float, Vmin: float, overlap: float, cap: float | None) -> float:
    """Smallest per-component volume ceiling that lets ≤ 2 stocks cover [Cmin, Cmax]."""
    r = Cmax / Cmin
    need = Vmin * r if r <= overlap else Vmin * math.sqrt(overlap * r)
    if Cmin == Cmax:
        need = Vmin * 1.0001                                 # point target: any ceiling > Vmin
    if cap is not None:
        need = max(need, Cmax * Vf / cap)                    # HIGH clipped at cap must still reach Cmax
    return need


def worst_case_dose(Cmin: float, Cmax: float, CsLow: float, CsHigh: float, Vf: float, Vmin: float) -> float:
    """Largest dose (µL) over [Cmin, Cmax] when HIGH is used whenever its dose >= Vmin, else LOW."""
    threshold = Vmin * CsHigh / Vf                           # smallest conc HIGH can dose
    worst = Cmax * Vf / CsHigh if Cmax >= threshold else Cmax * Vf / CsLow
    if Cmin < threshold:                                     # LOW used just below the threshold
        worst = max(worst, min(threshold, Cmax) * Vf / CsLow)
    return worst


def allocate(needs: list[float], budget: float, vmax_global: float) -> list[float] | None:
    """Share `budget` so each component gets >= its need, proportionally to need, none above vmax_global."""
    if sum(needs) > budget + 1e-9 or any(n > vmax_global + 1e-9 for n in needs):
        return None
    alloc = list(needs)
    free = [i for i in range(len(needs))]
    for _ in range(len(needs) + 1):                          # water-fill with ceiling at vmax_global
        slack = budget - sum(alloc)
        base = sum(needs[i] for i in free)
        if slack <= 1e-9 or not free or base <= 0:
            break
        k = slack / base
        nxt = []
        for i in free:
            alloc[i] = min(vmax_global, alloc[i] + needs[i] * k)
            if alloc[i] < vmax_global - 1e-9:
                nxt.append(i)
        free = nxt
    return alloc


def _round_sig(x: float, sig: int, mode: str) -> float:
    if x <= 0:
        return x
    e = math.floor(math.log10(x)) - sig + 1
    q = 10.0 ** e
    f = {"near": round, "up": math.ceil, "down": math.floor}[mode]
    return float(f"{f(x / q) * q:.{sig}g}")


def plan_component(row: dict, vmax_i: float, Vf: float, Vmin: float, overlap: float, sig: int) -> ComponentPlan:
    p = ComponentPlan(row["name"], row.get("units", "mM"), row["Cmin"], row["Cmax"], row.get("CsMax"), vmax_i=vmax_i)
    s = suggest_stocks(row["Cmin"], row["Cmax"], Vf, Vmin, vmax_i, row.get("CsMax"), overlap)
    p.CsHigh, p.CsLow, p.single_stock = s["CsHigh"], s["CsLow"], s["single_stock"]
    p.clipped = s["clipped_high"] or s["clipped_low"]
    p.flags += s["warnings"]

    def evaluate(hi, lo):
        cov = coverage(p.Cmin, p.Cmax, lo, hi, Vf, Vmin, vmax_i)
        return cov["gaps"], worst_case_dose(p.Cmin, p.Cmax, lo, hi, Vf, Vmin)

    gaps0, worst0 = evaluate(p.CsHigh, p.CsLow)
    best = None
    for mh, ml in (("near", "near"), ("up", "down"), ("up", "up"), ("down", "down"), ("down", "up")):
        hi = p.cap if s["clipped_high"] and p.cap is not None else _round_sig(p.CsHigh, sig, mh)   # a binding cap is kept exactly
        lo = hi if p.single_stock else _round_sig(p.CsLow, sig, ml)
        if p.cap is not None and (hi > p.cap or lo > p.cap):
            continue
        g, w = evaluate(hi, lo)
        if len(g) <= len(gaps0) and w <= max(worst0, vmax_i) + 1e-9:
            best = (hi, lo, g, w)
            break
    if best:
        p.CsHigh, p.CsLow, gaps, worst = best
        p.rounded = True
    else:
        gaps, worst = gaps0, worst0
        p.flags.append(f"kept unrounded: rounding to {sig} sig figs would open a gap or exceed the volume ceiling")
    p.gaps, p.worst_case_uL = gaps, worst
    p.reach_high = reachable_range(p.CsHigh, Vf, Vmin, vmax_i)
    p.reach_low = reachable_range(p.CsLow, Vf, Vmin, vmax_i)
    if p.cap is None:
        p.flags.append("solubility cap unknown — confirm this stock can be prepared (placeholder)")
    if gaps:
        p.flags.append("uncovered part of the range: " + ", ".join(f"[{a:.4g}, {b:.4g}]" for a, b in gaps))
    return p


def anchored_stocks(Cmin: float, Cmax: float, Vf: float, Vmin: float, vmax_i: float,
                    cap: float | None, overlap: float) -> tuple[float, float]:
    """Best-effort pair when vmax_i is below the need: HIGH puts Cmax exactly at vmax_i (so the top never
    overflows its share), LOW meets HIGH's floor with `overlap`; what is lost is the BOTTOM of the range
    (doses < Vmin → the flagged sub-minimum zone)."""
    hi = Cmax * Vf / vmax_i
    if cap is not None:
        hi = min(hi, cap)
    hi_floor = Vmin * hi / Vf
    lo = hi_floor * overlap * Vf / vmax_i
    return hi, min(lo, hi)


def plan_stocks(rows: list[dict], well_volume: float, fixed_base: float, vmin: float, vmax_global: float,
                overlap: float = 1.2, headroom: float = 0.9, sig_figs: int = 3, max_components: int = 12,
                hard_min: float = 1.0) -> dict:
    """Plan stocks for all components under the shared well budget. Returns a JSON-able report."""
    if len(rows) > max_components:
        raise ValueError(f"{len(rows)} components exceed the {max_components} source columns of a stock plate")
    names = [r["name"] for r in rows]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"duplicate component(s): {dup}")
    Vf = well_volume
    budget = (well_volume - fixed_base) * headroom
    vmax_global = min(vmax_global, well_volume - fixed_base)
    needs = [min_volume_needed(r["Cmin"], r["Cmax"], Vf, vmin, overlap, r.get("CsMax")) for r in rows]
    alloc = allocate(needs, budget, vmax_global)
    base = {"well_volume_uL": well_volume, "fixed_base_uL": fixed_base, "budget_uL": round(budget, 2),
            "headroom": headroom, "vmin_uL": vmin, "vmax_global_uL": vmax_global, "overlap": overlap,
            "sig_figs": sig_figs, "hard_min_uL": hard_min}
    if alloc is None:
        best = best_effort(rows, needs, budget, Vf, vmin, vmax_global, overlap, sig_figs, hard_min)
        if best is not None and best["worst_case_total_uL"] > (well_volume - fixed_base) + 1e-6:
            best = None                                  # even the best-effort corner would overflow the well
        if best is not None:
            total_need = sum(needs)
            return {**base, **best, "total_need_uL": round(total_need, 2),
                    "needs_uL": {r["name"]: round(n, 2) for r, n in zip(rows, needs)},
                    "remedies": [f"full coverage at >= {vmin:g} µL would need well_volume >= "
                                 f"{math.ceil(fixed_base + total_need / headroom)} µL (current {well_volume:g})",
                                 "or narrow the ranges / raise solubility caps",
                                 "this is a worst-case-corner check — run `harness.py suggest-stocks` to score the real design"]}
        total_need = sum(needs)
        over_single = [r["name"] for r, n in zip(rows, needs) if n > vmax_global]
        min_wv = fixed_base + total_need / headroom
        shrink = budget / total_need
        return {**base, "status": "INFEASIBLE", "components": [],
                "needs_uL": {r["name"]: round(n, 2) for r, n in zip(rows, needs)},
                "total_need_uL": round(total_need, 2),
                "remedies": [f"raise well_volume to >= {math.ceil(min_wv)} µL (current {well_volume:g})",
                             f"or narrow ranges / raise caps so the summed need ({total_need:.0f} µL) fits {budget:.0f} µL "
                             f"(≈{100 * (1 - shrink):.0f}% less volume)"]
                + ([f"single components need more than one dose allows: {over_single}"] if over_single else [])}
    plans = [plan_component(r, a, Vf, vmin, overlap, sig_figs) for r, a in zip(rows, alloc)]
    for p, n in zip(plans, needs):
        p.need_uL = n
    worst_total = sum(p.worst_case_uL for p in plans)
    gaps = any(p.gaps for p in plans)
    uncapped = any(p.cap is None for p in plans)
    status = "GAPS" if gaps else "NEEDS_CAPS" if uncapped else "OK"
    if worst_total > (well_volume - fixed_base) + 1e-6:
        status = "INFEASIBLE"
    return {**base, "status": status, "worst_case_total_uL": round(worst_total, 1),
            "components": [{k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(p).items()} for p in plans]}


def best_effort(rows, needs, budget, Vf, vmin, vmax_global, overlap, sig, hard_min) -> dict | None:
    """Share the budget in proportion to need; anchor each component's top at its share."""
    hard = [r["Cmax"] * Vf / r["CsMax"] if r.get("CsMax") else 0.0 for r in rows]   # cap-forced minimum
    if sum(hard) > budget or any(h > vmax_global for h in hard):
        return None
    # Water-fill from the top: components with small needs keep their full need (no gap at all);
    # only the largest needs are capped at a common level L. This minimises how many ranges lose coverage.
    padded = [n * 1.02 for n in needs]               # 2 % margin so a fully met need still rounds cleanly
    def total(level):
        return sum(max(h, min(n, level)) for h, n in zip(hard, padded))
    lo_l, hi_l = 0.0, max(padded)
    for _ in range(60):
        mid = (lo_l + hi_l) / 2
        lo_l, hi_l = (mid, hi_l) if total(mid) <= budget else (lo_l, mid)
    shares = [min(vmax_global, max(h, min(n, lo_l))) for h, n in zip(hard, padded)]
    if sum(s_ * 1.02 if h and s_ <= h * 1.0001 else s_ for s_, h in zip(shares, hard)) <= budget:
        shares = [s_ * 1.02 if h and s_ <= h * 1.0001 else s_ for s_, h in zip(shares, hard)]   # margin for cap-forced shares too
    plans = []
    for r, share, need in zip(rows, shares, needs):
        if share >= need - 1e-9:                       # need fully met: the normal (browser-tool) math applies
            p = plan_component(r, share, Vf, vmin, overlap, sig)
            p.need_uL = need
            plans.append(p)
            continue
        p = ComponentPlan(r["name"], r.get("units", "mM"), r["Cmin"], r["Cmax"], r.get("CsMax"), vmax_i=share, need_uL=need)
        hi, lo = anchored_stocks(r["Cmin"], r["Cmax"], Vf, vmin, share, r.get("CsMax"), overlap)
        hi_r, lo_r = _round_sig(hi, sig, "up"), _round_sig(lo, sig, "up")      # up = smaller doses, top stays in share
        if r.get("CsMax") is not None and hi_r > r["CsMax"]:
            hi_r = r["CsMax"]                        # cap binds: use the cap itself (rounding down would open a top gap)
        p.CsHigh, p.CsLow, p.rounded = hi_r, min(lo_r, hi_r), True
        cov = coverage(p.Cmin, p.Cmax, p.CsLow, p.CsHigh, Vf, vmin, share)
        p.gaps = cov["gaps"]
        p.worst_case_uL = worst_case_dose(p.Cmin, p.Cmax, p.CsLow, p.CsHigh, Vf, vmin)
        p.reach_high = reachable_range(p.CsHigh, Vf, vmin, share)
        p.reach_low = reachable_range(p.CsLow, Vf, vmin, share)
        if p.gaps and p.gaps[-1][1] >= p.Cmax - 1e-12 and p.gaps[-1][0] < p.Cmax:
            p.flags.append(f"TOP of range above {p.gaps[-1][0]:.4g} {p.units} not reachable within {share:.0f} µL")
        low_floor = vmin * p.CsLow / Vf
        if p.Cmin < low_floor:
            lowest_ok = hard_min * p.CsLow / Vf
            p.flags.append(f"targets below {low_floor:.4g} {p.units} need < {vmin:g} µL (sub-minimum, flagged)"
                           + ("" if p.Cmin >= lowest_ok else f"; below {lowest_ok:.4g} even < {hard_min:g} µL hard floor"))
        if p.cap is None:
            p.flags.append("solubility cap unknown — confirm this stock can be prepared (placeholder)")
        plans.append(p)
    worst_total = sum(p.worst_case_uL for p in plans)
    return {"status": "BEST_EFFORT", "worst_case_total_uL": round(worst_total, 1),
            "over_headroom": worst_total > budget + 1e-6,
            "components": [{k2: (list(v) if isinstance(v, tuple) else v) for k2, v in asdict(p).items()} for p in plans]}


def report_markdown(rep: dict) -> str:
    L = [f"# Stock plan — {rep['status']}", "",
         f"Well {rep['well_volume_uL']:g} µL − fixed base {rep['fixed_base_uL']:g} µL, headroom {rep['headroom']:g} "
         f"⇒ shared budget **{rep['budget_uL']:g} µL**; dose limits {rep['vmin_uL']:g}–{rep['vmax_global_uL']:g} µL; "
         f"band overlap {rep['overlap']:g}×.", ""]
    if rep["status"] == "INFEASIBLE" and not rep["components"]:
        L += ["**The ranges cannot share one well with two stocks per component.**", "",
              "| Component | Minimum volume needed (µL) |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in rep["needs_uL"].items()]
        L += ["", f"Total need {rep['total_need_uL']} µL > budget {rep['budget_uL']} µL.", ""] + [f"- {r}" for r in rep["remedies"]]
        return "\n".join(L) + "\n"
    if rep["status"] == "BEST_EFFORT":
        L += ["**⚠ BEST EFFORT — the full ranges cannot all be covered at ≥ "
              f"{rep['vmin_uL']:g} µL if every component sits at its worst dose at once** "
              f"(needs {rep['total_need_uL']} µL > {rep['budget_uL']} µL). The tops of all ranges stay dispensable; "
              "the low ends fall into the flagged sub-minimum zone (see Flags).", ""] + [f"- {r}" for r in rep["remedies"]] + [""]
    L += [f"Worst-case total if every component sits at its largest dose: **{rep['worst_case_total_uL']} µL** "
          f"(must stay ≤ {rep['well_volume_uL'] - rep['fixed_base_uL']:g} µL).", "",
          "| Component | Range | Cap | HIGH stock | LOW stock | Volume ceiling µL | Worst dose µL | Flags |",
          "|---|---|---|---|---|---|---|---|"]
    for c in rep["components"]:
        cap = "TODO" if c["cap"] is None else f"{c['cap']:g}"
        low = "(single stock)" if c["single_stock"] else fmt_num(c["CsLow"])
        L.append(f"| {c['name']} | {c['Cmin']:g}–{c['Cmax']:g} {c['units']} | {cap} | {fmt_num(c['CsHigh'])} | {low} | "
                 f"{c['vmax_i']:.0f} | {c['worst_case_uL']:.0f} | {'; '.join(c['flags']) or '—'} |")
    L += ["", "Proposed files (NOT adopted): `stock_high_S1.csv`, `stock_low_S1.csv`. Review, then "
              "`python harness.py adopt-stocks --from <this folder> --yes`."]
    return "\n".join(L) + "\n"


def write_plan(rep: dict, out_dir: Path, current_wells: dict | None = None) -> list[Path]:
    """Write the report and, unless INFEASIBLE, the two seed-schema stock CSVs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    (out_dir / "stock_plan.json").write_text(json.dumps(rep, indent=2) + "\n")
    (out_dir / "stock_plan.md").write_text(report_markdown(rep))
    written += [out_dir / "stock_plan.json", out_dir / "stock_plan.md"]
    for stale in ("stock_high_S1.csv", "stock_low_S1.csv"):
        (out_dir / stale).unlink(missing_ok=True)            # never leave an adoptable file from an older plan
    if not rep["components"]:
        return written
    comps = []
    for c in rep["components"]:
        w = (current_wells or {}).get(c["name"], {})
        comps.append({**c, "well_high": w.get("high"), "well_low": w.get("low")})
    for plate in ("high", "low"):
        p = out_dir / f"stock_{plate}_S1.csv"
        p.write_text(build_plate_csv(comps, plate, wells_per_row=12))
        written.append(p)
    rows = ["Component,Units,Cmin,Cmax,Cap,CsHigh,CsLow,SingleStock,VolumeCeiling_uL,WorstDose_uL,Gaps,Flags"]
    for c in rep["components"]:
        rows.append(",".join(csv_escape(x) for x in (
            c["name"], c["units"], fmt_num(c["Cmin"]), fmt_num(c["Cmax"]), "" if c["cap"] is None else fmt_num(c["cap"]),
            fmt_num(c["CsHigh"]), fmt_num(c["CsLow"]), c["single_stock"], f"{c['vmax_i']:.1f}",
            f"{c['worst_case_uL']:.1f}", json.dumps(c["gaps"]), " | ".join(c["flags"]))))
    (out_dir / "stock_plan.csv").write_text("\n".join(rows) + "\n")
    written.append(out_dir / "stock_plan.csv")
    return written


def planner_settings(yaml_path: Path = ROOT / "experiment.yaml") -> dict:
    try:
        cfg = yaml.safe_load(yaml_path.read_text()) or {}
    except (OSError, yaml.YAMLError):
        cfg = {}
    return {**DEFAULTS, **(cfg.get("stock_planner") or {})}


def current_well_map(high_csv: Path, low_csv: Path) -> dict:
    """{component: {'high': well, 'low': well}} from existing stock files (keeps deck positions stable)."""
    out: dict = {}
    for tier, path in (("high", high_csv), ("low", low_csv)):
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            parts = split_csv_line(line)
            if len(parts) >= 2 and parts[1].strip():
                out.setdefault(parts[1].strip(), {})[tier] = parts[0].strip()
    return out


def main(argv: list[str] | None = None) -> int:
    from profile import default_profile_path, load_profile

    ap = argparse.ArgumentParser(description="Recommend HIGH/LOW stocks from component ranges (spec 004)")
    ap.add_argument("--components", type=Path, default=ROOT / planner_settings()["components_file"])
    ap.add_argument("--profile", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None, help="default: <outputs>/stock_plan")
    args = ap.parse_args(argv)

    profile = load_profile((args.profile or default_profile_path(ROOT)).resolve(), root=ROOT)
    p, s = profile["params"], planner_settings()
    parsed = parse_components_csv(args.components.read_text())
    for e in parsed["errors"]:
        print(f"  row error line {e['line']} ({e['name'] or '?'}): {'; '.join(e['errors'])}")
    if parsed["errors"]:
        print("FAIL  fix the components file first")
        return 1
    rep = plan_stocks(parsed["rows"], p["well_volume"], p["fixed_base_volume"], p["min_transfer_volume"],
                      p["max_tip_volume"], s["overlap"], s["headroom"], int(s["sig_figs"]), p["source_columns"],
                      p.get("hard_min_transfer_volume", 1.0))
    rep["components_file"] = str(args.components)
    out = args.out or profile["outputs"]["directory"] / "stock_plan"
    write_plan(rep, out, current_well_map(profile["inputs"]["stock_high"], profile["inputs"]["stock_low"]))
    print(report_markdown(rep))
    print(f"Wrote {out}/ (inputs untouched)")
    return {"OK": 0, "NEEDS_CAPS": 2, "GAPS": 2, "BEST_EFFORT": 2, "INFEASIBLE": 1}[rep["status"]]


if __name__ == "__main__":
    sys.exit(main())
