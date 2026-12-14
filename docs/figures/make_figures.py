"""SVG figures for the README and docs (hand-laid, no plotting library needed).

Run from the repo root:
    python pipeline/harness.py run              # once, so output/ holds the demo worklists
    python docs/figures/make_figures.py

Writes next to this file:
    01_pipeline.svg     inputs → 8 stages → verdict → outputs
    02_wireframe.svg    which file each stage reads and writes
    03_worked_well.svg  one well: targets → stock tier → µL (read from the demo run in output/)
    04_optimizer.svg    how 8-channel column actions are formed
    05_onboarding.svg   what a new scientist edits, runs and never touches
    06_campaigns.svg    the two Dec-2026 campaigns — ONLY if CAMPAIGN1_DIR and CAMPAIGN2_DIR point at
                        the (private) campaign folders; otherwise the committed SVG is left as is.
"""
from pathlib import Path
from html import escape
import csv

import os

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
REE = Path(os.environ.get("CAMPAIGN1_DIR", "/nonexistent"))
GP = Path(os.environ.get("CAMPAIGN2_DIR", "/nonexistent"))

TEAL, TEAL_L, TEAL_XL = "#0f6e63", "#8cc7bd", "#e6f2ef"
AMBER, AMBER_L = "#d08a1e", "#fbf0dc"
RED, RED_L = "#b3261e", "#f8e3e1"
GREY, INK, MUT, LINE = "#e3e7e4", "#1d2420", "#5b665f", "#b7c0bb"
CTRL1, CTRL2 = "#5b4bb7", "#b5569a"
GPC, GPC_L = "#3f86b8", "#e3eef6"
ART = "#4fa596"
FONT = "-apple-system, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "'SF Mono', Menlo, Consolas, monospace"


class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.parts = w, h, []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill="white", stroke=LINE, sw=1.2, rx=10, dash=None, opacity=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' fill-opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{o} stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, s, size=14, weight="normal", fill=INK, anchor="start", mono=False, italic=False):
        fam = MONO if mono else FONT
        st = ' font-style="italic"' if italic else ""
        self.add(f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{fill}" text-anchor="{anchor}"{st}>{escape(s)}</text>')

    def lines(self, x, y, items, size=13, lh=None, **kw):
        lh = lh or size * 1.4
        for i, s in enumerate(items):
            if isinstance(s, tuple):          # (text, overrides)
                self.text(x, y + i * lh, s[0], size=size, **{**kw, **s[1]})
            else:
                self.text(x, y + i * lh, s, size=size, **kw)
        return y + len(items) * lh

    def arrow(self, x1, y1, x2, y2, color=MUT, sw=1.8, dash=None, marker="arr"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{d} marker-end="url(#{marker})"/>')

    def path(self, d, color=MUT, sw=1.8, dash=None, marker="arr"):
        dd = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{dd}{m}/>')

    def circle(self, cx, cy, r, fill, stroke="none", sw=1):
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def pill(self, x, y, s, fill, color="white", size=12, pad=9, h=22, mono=False, weight="bold"):
        w = int(len(s) * size * (0.62 if mono else 0.58)) + 2 * pad
        self.rect(x, y, w, h, fill=fill, stroke="none", rx=h / 2)
        self.text(x + w / 2, y + h / 2 + size * 0.36, s, size=size, fill=color, anchor="middle", weight=weight, mono=mono)
        return x + w

    def num(self, cx, cy, n, fill=TEAL, r=13):
        self.circle(cx, cy, r, fill)
        self.text(cx, cy + 5, str(n), size=13, weight="bold", fill="white", anchor="middle")

    def save(self, name):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}">'
                '<defs>'
                f'<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUT}"/></marker>'
                f'<marker id="arrT" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{TEAL}"/></marker>'
                f'<marker id="arrA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{AMBER}"/></marker>'
                f'<marker id="arrR" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{RED}"/></marker>'
                '</defs>'
                f'<rect width="{self.w}" height="{self.h}" fill="white"/>')
        (OUT / f"{name}.svg").write_text(head + "\n".join(self.parts) + "</svg>\n", encoding="utf-8")


# =========================================================================== #
# P1 — pipeline
# =========================================================================== #
def fig_pipeline():
    s = SVG(1440, 960)
    s.text(40, 52, "Robotics agent pipeline", size=28, weight="bold")
    s.text(40, 80, "Media design + stock layout  →  checked Hamilton Vantage worklists.  One command, eight stages, three possible verdicts.",
           size=15, fill=MUT)

    # ---- inputs ----------------------------------------------------------
    s.text(40, 128, "YOU PROVIDE", size=12, weight="bold", fill=MUT)
    inputs = [
        ("input/design.csv", ["one row per condition:", "Condition_ID, component cols,", "is_control"], TEAL),
        ("input/stock_high_S1.csv", ["+ stock_low_S1.csv", "Well, Component, Concentration", "(HIGH and LOW tier per component)"], TEAL),
        ("profiles/media-opt.yaml", ["what the pipeline RUNS with:", "volumes, limits, layout,", "reservoirs, tip classes"], TEAL),
        ("experiment.yaml", ["declared contract: identity,", "components, tolerances,", "open questions (mirrors profile)"], TEAL),
        ("input/components.csv", ["optional: ranges + max stock", "conc → plan stock tiers", "before a design exists"], AMBER),
    ]
    y = 142
    for name, sub, col in inputs:
        s.rect(40, y, 270, 100, fill="white", stroke=col, sw=1.6, dash=None if col == TEAL else "5 4")
        s.text(56, y + 26, name, size=14, weight="bold", mono=True, fill=col)
        s.lines(56, y + 50, sub, size=12.5, lh=17, fill=MUT)
        y += 112

    # ---- harness ---------------------------------------------------------
    hx, hy, hw, hh = 350, 118, 760, 560
    s.rect(hx, hy, hw, hh, fill="#f6f8f7", stroke=LINE, sw=1.2, rx=16)
    s.text(hx + 24, hy + 34, "python pipeline/harness.py run", size=17, weight="bold", mono=True)
    s.text(hx + 24, hy + 56, "archives the previous output/ first  ·  stops at the first failing gate  ·  writes run_summary.json + manifest (sha256 of every input)",
           size=12, fill=MUT)
    for xx in (hx + 24,):
        s.rect(xx, hy + 70, 14, 14, fill=AMBER_L, stroke=AMBER, sw=1.6, rx=3)
        s.text(xx + 22, hy + 82, "gate: failure stops the run", size=12, fill=MUT)
        s.rect(xx + 220, hy + 70, 14, 14, fill="white", stroke=LINE, sw=1.4, rx=3, dash="4 3")
        s.text(xx + 242, hy + 82, "advisory: reports, never blocks", size=12, fill=MUT)

    stages = [
        ("1", "config", "validate_config.py", "", ["experiment.yaml must", "match the profile", "(no drift)"], True),
        ("2", "feasibility", "feasibility.py", "", ["will each recipe fit?", "picks HIGH/LOW tier;", "excludes + flags misfits"], False),
        ("3", "design", "build_design.py", "Stage 1", ["randomized layout:", "4 reps on one plate,", "controls on every plate,", "row B empty, seed 42"], True),
        ("4", "dispense", "run_all_plates.py", "Stage 2", ["vol = target × well_vol", "        ÷ stock conc", "tier per well, reservoir", "map, worklists, flags"], True),
        ("5", "optimize", "optimize_transfers.py", "Stage 3", ["8-channel column moves;", "relabels, never changes", "a volume; tip classes"], True),
        ("6", "validate", "test_worklist.py", "", ["back-calc every dose", "vs design (±1 %),", "layout, optimizer rules"], True),
        ("7", "volumes", "check_volumes.py", "", ["reservoir depletion,", "dense-recipe audit"], False),
        ("8", "dashboard", "dashboard.py", "", ["dashboard.html: stages,", "flags, open questions,", "run_log.md"], False),
    ]
    bw, bh, gx, gy = 172, 186, 14, 40
    x0, y0 = hx + 24, hy + 110
    pos = []
    for i, (n, name, mod, tag, sub, gate) in enumerate(stages):
        r, c = divmod(i, 4)
        c = c if r == 0 else 3 - c                       # snake: second row runs right → left
        x, y = x0 + c * (bw + gx), y0 + r * (bh + gy)
        pos.append((x, y))
        s.rect(x, y, bw, bh, fill=AMBER_L if gate else "white", stroke=AMBER if gate else LINE, sw=1.8 if gate else 1.4,
               dash=None if gate else "5 4")
        s.num(x + 24, y + 26, n, fill=TEAL)
        s.text(x + 44, y + 31, name, size=17, weight="bold")
        if tag:
            s.text(x + bw - 14, y + bh - 14, tag, size=11.5, fill=AMBER, anchor="end", weight="bold")
        s.text(x + 14, y + 58, mod, size=10.5, fill=TEAL, mono=True)
        s.lines(x + 14, y + 84, sub, size=12.5, lh=18, fill=INK)
    for i in range(7):
        (xa, ya), (xb, yb) = pos[i], pos[i + 1]
        if i == 3:
            s.path(f"M{xa + bw / 2},{ya + bh} L{xa + bw / 2},{yb - 4}", color=MUT)
        elif i < 3:
            s.arrow(xa + bw, ya + bh / 2, xb - 3, yb + bh / 2)
        else:
            s.arrow(xa, ya + bh / 2, xb + bw + 3, yb + bh / 2)
    # stage-group labels
    s.text(x0, y0 + 2 * bh + gy + 28, "Low-level stage runner (used by the harness):  python pipeline/run_harness.py --stage 1|2|3",
           size=12, fill=MUT, mono=True)

    # ---- verdict ---------------------------------------------------------
    vx = 1150
    s.text(vx, 128, "VERDICT (exit code)", size=12, weight="bold", fill=MUT)
    verdicts = [("PASS", "0", TEAL, TEAL_XL, ["all checks green,", "nothing flagged"]),
                ("PASS_WITH_FLAGS", "2", AMBER, AMBER_L, ["wells excluded, sub-10 µL", "doses or approved overfill:", "state them up front"]),
                ("FAIL", "1", RED, RED_L, ["a gate failed, a control was", "excluded, or > 25 % of wells", "excluded → triage"])]
    y = 142
    for name, code, col, bg, sub in verdicts:
        s.rect(vx, y, 250, 90, fill=bg, stroke=col, sw=1.8)
        s.text(vx + 16, y + 26, name, size=16, weight="bold", fill=col)
        s.text(vx + 234, y + 26, f"exit {code}", size=12, fill=col, anchor="end", mono=True)
        s.lines(vx + 16, y + 48, sub, size=12.5, lh=16, fill=INK)
        y += 100
    bx = vx - 22
    s.path(f"M{hx + hw},{hy + 236} L{bx},{hy + 236}", marker=None)
    s.path(f"M{bx},{142 + 45} L{bx},{142 + 2 * 100 + 45}", marker=None)
    for k in range(3):
        s.arrow(bx, 142 + k * 100 + 45, vx - 3, 142 + k * 100 + 45)

    s.text(vx, 470, "YOU GET  (output/)", size=12, weight="bold", fill=MUT)
    outs = [("transfer_instructions_*_optimized.xlsx", "load into the Vantage"),
            ("stock_S*_final.csv", "what to put in each reservoir"),
            ("flags.csv", "every excluded well / flagged dose"),
            ("design_repair_report.md", "what would make it fit"),
            ("dashboard.html", "one-page status"),
            ("run_summary.json · run_manifest.json", "provenance")]
    y = 492
    for f, d in outs:
        s.text(vx, y, f, size=10.5, mono=True, fill=TEAL, weight="bold")
        s.text(vx, y + 15, d, size=12, fill=MUT)
        y += 35

    # ---- bottom panels ---------------------------------------------------
    by = 712
    # stock planning
    s.rect(40, by, 420, 220, fill="white", stroke=AMBER, sw=1.6, dash="5 4", rx=14)
    s.text(60, by + 32, "Before the run: stock planning", size=16, weight="bold", fill=AMBER)
    s.lines(60, by + 60, [("No design yet:", {"weight": "bold"}),
                          ("harness.py plan-stocks  → output/stock_plan/", {"mono": True, "fill": TEAL}),
                          ("Design exists but does not fit:", {"weight": "bold"}),
                          ("harness.py suggest-stocks  → output/stock_proposal/", {"mono": True, "fill": TEAL}),
                          ("Both only propose. adopt-stocks --from <dir> is a dry-run", {}),
                          ("diff; adding --yes replaces the stock CSVs (ask first).", {}),
                          ("Solubility caps are placeholders: proposals are unconstrained.", {"fill": MUT, "italic": True})],
            size=12, lh=21)
    s.arrow(175, by, 175, 694, color=AMBER, dash="5 4", marker="arrA")

    # triage ladder
    tx = 490
    s.rect(tx, by, 560, 220, fill="white", stroke=RED, sw=1.6, rx=14)
    s.text(tx + 20, by + 32, "If a recipe does not fit: infeasibility triage ladder", size=16, weight="bold", fill=RED)
    steps = [("Analyze", "feasibility.py → design_repair_report.md"),
             ("Constrained repair", "budget tier choice · flag < 10 µL · exclude + flag"),
             ("Ask the scientist", "Round A: edit targets or stocks (suggest-stocks first);"),
             ("", "Round B: raise well_volume / params; or accept partial"),
             ("Fail loud", "leave as is; no bench-ready claim")]
    yy, k = by + 64, 0
    for head, body in steps:
        if head:
            k += 1
            s.num(tx + 34, yy - 5, k, fill=RED, r=11)
            s.text(tx + 54, yy, head, size=13, weight="bold")
        s.text(tx + 196, yy, body, size=12.5, fill=INK)
        yy += 30
    s.path(f"M{tx + 280},{by} L{tx + 280},{hy + hh + 4}", color=RED, dash="5 4", marker="arrR")
    s.text(tx + 290, by - 10, "feeds back into design / stocks / params", size=11, fill=RED)

    # bench
    s.rect(1080, by, 320, 220, fill=TEAL_XL, stroke=TEAL, sw=1.6, rx=14)
    s.text(1100, by + 32, "At the bench (scientist decides)", size=16, weight="bold", fill=TEAL)
    s.lines(1100, by + 60, ["1  Fill reservoirs from stock_S*_final.csv",
                            "2  Hand-load the fixed base; leave row B",
                            "    and every excluded well empty",
                            "3  Load the optimized xlsx per tip class;",
                            "    physical plate k goes to dest_1",
                            "4  Log deviations in notes/run_log.md",
                            ("No live robot control: files only.", {"fill": MUT, "italic": True})],
            size=12.5, lh=21)
    s.save("01_pipeline")


# =========================================================================== #
# P2 — campaigns
# =========================================================================== #
def read_assigned(folder):
    with open(folder / "input/design_assigned.csv", newline="") as f:
        return list(csv.DictReader(f))


def read_excluded(folder):
    with open(folder / "output/flags.csv", newline="") as f:
        return {(int(r["plate"]), r["well"]) for r in csv.DictReader(f) if r["type"] == "excluded_well"}


def mini_plate(s, x, y, rows, plate, colour_of, excluded=(), overfill=(), pitch=11.5, r=4.3, label=None):
    w, h = 12 * pitch + 14, 8 * pitch + 14
    s.rect(x, y, w, h, fill="white", stroke=LINE, sw=1, rx=6)
    occ = {r_["Well"]: r_["Condition_ID"] for r_ in rows if int(r_["Plate"]) == plate}
    for ri, R in enumerate("ABCDEFGH"):
        for c in range(12):
            wname = f"{R}{c + 1}"
            cx, cy = x + 7 + pitch * c + pitch / 2, y + 7 + pitch * ri + pitch / 2
            if R == "B":
                s.circle(cx, cy, r, GREY)
                continue
            cid = occ.get(wname)
            s.circle(cx, cy, r, colour_of(cid) if cid else "white", stroke="#d3d9d5" if not cid else "none", sw=0.7)
            if (plate, wname) in excluded:
                d = r + 0.6
                s.add(f'<path d="M{cx - d},{cy - d} L{cx + d},{cy + d} M{cx - d},{cy + d} L{cx + d},{cy - d}" stroke="{RED}" stroke-width="1.8"/>')
            if cid in overfill:
                s.circle(cx, cy, r + 1.8, "none", stroke=AMBER, sw=1.6)
    if label:
        s.text(x + w / 2, y + h + 15, label, size=11.5, fill=MUT, anchor="middle")
    return w, h


def ctrl_or(base):
    def f(cid):
        if cid == "ctrl_media":
            return CTRL1
        if cid == "MP_succinate":
            return CTRL2
        return base(cid)
    return f


def fig_campaigns():
    s = SVG(1440, 1300)
    s.text(40, 52, "Two robotic campaigns built and verified", size=28, weight="bold")
    s.text(40, 80, "Dec 4, 2026  ·  M. extorquens AM1 ΔmxaF media optimization  ·  Hamilton Vantage", size=15, fill=MUT)
    kx = 40
    for big, small in [("213", "conditions"), ("932", "wells"), ("12", "plates"), ("3,720", "doses back-checked (campaign 1)"),
                       ("0.04 %", "max dose error vs ±1 % tolerance (campaign 1)")]:
        s.text(kx, 128, big, size=30, weight="bold", fill=TEAL)
        s.text(kx, 150, small, size=12.5, fill=MUT)
        kx += max(150, len(small) * 7 + 30)

    # ---- shared setup band ----------------------------------------------
    by = 178
    s.rect(40, by, 1360, 300, fill="#f6f8f7", stroke=LINE, rx=16)
    s.text(62, by + 32, "SHARED SETUP  (same profile parameters for both campaigns)", size=13, weight="bold", fill=MUT)

    # well bar
    wx, wy, ww, wh = 70, by + 58, 64, 210
    robot_h = wh * 1050 / 1500
    s.rect(wx, wy, ww, robot_h, fill=TEAL, stroke="none", rx=4)
    for i, (lab, col) in enumerate([("culture", "#c9b27a"), ("fixed comp.", "#d9c895"), ("trace metals", "#e8dcb4")]):
        s.rect(wx, wy + robot_h + i * (wh - robot_h) / 3, ww, (wh - robot_h) / 3, fill=col, stroke="white", sw=1, rx=0)
        s.text(wx + ww + 8, wy + robot_h + (i + 0.62) * (wh - robot_h) / 3, f"150 µL {lab}", size=11.5, fill=MUT)
    s.text(wx + ww / 2, wy + robot_h / 2 - 6, "1050", size=16, weight="bold", fill="white", anchor="middle")
    s.text(wx + ww / 2, wy + robot_h / 2 + 12, "µL robot", size=11, fill="white", anchor="middle")
    s.text(wx + ww + 8, wy + 16, "1500 µL well", size=13, weight="bold")
    s.text(wx + ww + 8, wy + 34, "robot pipettes 6", size=11.5, fill=MUT)
    s.text(wx + ww + 8, wy + 50, "components + water", size=11.5, fill=MUT)
    s.text(wx + ww + 8, wy + 74, "450 µL hand-added", size=11.5, fill=MUT)
    s.text(wx + ww + 8, wy + 90, "after (fixed_base)", size=11.5, fill=MUT)

    # dose rule
    cx = 300
    s.rect(cx, by + 52, 330, 226, fill="white", stroke=LINE, rx=12)
    s.text(cx + 18, by + 80, "Dose rule", size=15, weight="bold")
    s.text(cx + 18, by + 108, "vol = target × 1500 µL ÷ stock", size=13.5, mono=True, fill=TEAL, weight="bold")
    s.lines(cx + 18, by + 136, ["Each component has a HIGH and a LOW stock.",
                                "stock_selection: budget picks the tier per",
                                "well so the doses fit 1050 µL; every",
                                "transfer ≥ 10 µL (hard floor 1 µL, flagged).",
                                "A recipe that cannot fit is excluded and",
                                "flagged, never silently overfilled."], size=12.5, lh=19)

    # reservoirs
    rx_ = 650
    s.rect(rx_, by + 52, 360, 226, fill="white", stroke=LINE, rx=12)
    s.text(rx_ + 18, by + 80, "Source reservoirs (one per stock)", size=15, weight="bold")
    comps = ["Phosphates", "NH4SO4", "CoCl2", "Succinate", "Methanol", "PQQ"]
    for i, c in enumerate(comps):
        yy = by + 98 + i * 22
        s.rect(rx_ + 18, yy, 70, 17, fill=TEAL, stroke="none", rx=3)
        s.text(rx_ + 53, yy + 13, f"S{i + 1} high", size=10.5, fill="white", anchor="middle", weight="bold")
        s.rect(rx_ + 94, yy, 70, 17, fill=TEAL_L, stroke="none", rx=3)
        s.text(rx_ + 129, yy + 13, f"S{i + 7} low", size=10.5, fill=INK, anchor="middle", weight="bold")
        s.text(rx_ + 172, yy + 13, c, size=12)
    s.rect(rx_ + 18, by + 98 + 6 * 22, 146, 17, fill="#cfe3f0", stroke="none", rx=3)
    s.text(rx_ + 91, by + 98 + 6 * 22 + 13, "S13 water (+S14)", size=10.5, anchor="middle", weight="bold")
    s.text(rx_ + 172, by + 98 + 6 * 22 + 13, "200 mL each, 30 mL dead", size=12, fill=MUT)

    # layout + robot
    lx = 1030
    s.rect(lx, by + 52, 350, 226, fill="white", stroke=LINE, rx=12)
    s.text(lx + 18, by + 80, "Layout and robot runs", size=15, weight="bold")
    s.lines(lx + 18, by + 106, ["4 replicates per design, same plate,",
                                "random wells (seed 42)",
                                "2 controls × 4 on every plate:"], size=12.5, lh=19)
    s.circle(lx + 26, by + 162, 6, CTRL1); s.text(lx + 38, by + 166, "ctrl_media", size=12.5)
    s.circle(lx + 136, by + 162, 6, CTRL2); s.text(lx + 148, by + 166, "MP_succinate", size=12.5)
    s.circle(lx + 26, by + 186, 6, GREY); s.text(lx + 38, by + 190, "row B empty (calibration standards)", size=12.5)
    s.lines(lx + 18, by + 216, ["3 tip-class runs: 0–50 · 50–300 · 300–1000 µL",
                                "8-channel optimizer (labels only, never volumes)"], size=12.5, lh=19)

    # ---- campaign columns -------------------------------------------------
    ree, gp = read_assigned(REE), read_assigned(GP)
    gp_ex = read_excluded(GP)
    col_w, top = 670, 504

    def flow_box(x, y, w, h, title, lines_, col, bg="white", step=None):
        s.rect(x, y, w, h, fill=bg, stroke=col, sw=1.6, rx=12)
        s.text(x + 18, y + 24, step, size=11, weight="bold", fill=col)
        s.text(x + 18, y + 46, title, size=15, weight="bold")
        s.lines(x + 18, y + 70, lines_, size=12.5, lh=18)

    for ci, (x, name, sub, col) in enumerate([(40, "Campaign 1 · DBTL1 + DBTL3", "ART + Latin hypercube", TEAL),
                                              (730, "Campaign 2 · gpCAM round 2", "Gaussian-process design", GPC)]):
        s.rect(x, top, col_w, 34, fill=col, stroke="none", rx=10)
        s.text(x + 18, top + 23, name, size=16, weight="bold", fill="white")
        s.text(x + col_w - 18, top + 23, sub, size=12, fill="white", anchor="end")

    # campaign 1 flow
    x, y = 40, top + 50
    flow_box(x, y, col_w, 104, "69 DBTL1 + 70 DBTL3 designs + 2 controls = 141 conditions",
             ["DBTL1: MPOB_xx, Latin hypercube.  DBTL3: ART2_xx, ART recommendations",
              "trained on DBTL2 data only."], TEAL, step="1  DESIGN SOURCE")
    y += 116
    flow_box(x, y, col_w, 104, "Profile choices specific to this campaign",
             ["plate_groups: [MPOB, ART2]  → the two cycles never share a plate",
              "overfill_conditions: [MPOB_027], max_overfill_pct 2.0  (approved Dec 4)"], TEAL, step="2  SETUP")
    y += 116
    s.rect(x, y, col_w, 300, fill="white", stroke=TEAL, sw=1.6, rx=12)
    s.text(x + 18, y + 24, "3  LAYOUT · 8 plates · 620 wells", size=11, weight="bold", fill=TEAL)
    c1 = ctrl_or(lambda cid: TEAL if cid.startswith("MPOB") else ART)
    for p in range(1, 9):
        r_, c_ = divmod(p - 1, 4)
        px, py = x + 22 + c_ * 160, y + 36 + r_ * 112
        mini_plate(s, px, py, ree, p, c1, overfill={"MPOB_027"}, pitch=9.6, r=3.6)
        s.text(px + 65, py + 8 * 9.6 + 30, f"P{p}", size=11.5, fill=MUT, anchor="middle")
    ly = y + 282
    s.circle(x + 26, ly - 4, 5, TEAL); s.text(x + 36, ly, "MPOB (plates 1–4)", size=12)
    s.circle(x + 166, ly - 4, 5, ART); s.text(x + 176, ly, "ART2 (plates 5–8)", size=12)
    s.circle(x + 306, ly - 4, 5, "none", stroke=AMBER, sw=1.6); s.text(x + 316, ly, "MPOB_027 overfill", size=12)
    s.circle(x + 448, ly - 4, 5, CTRL1); s.circle(x + 462, ly - 4, 5, CTRL2); s.text(x + 474, ly, "controls", size=12)
    s.circle(x + 552, ly - 4, 5, GREY); s.text(x + 562, ly, "row B", size=12)
    y += 312
    flow_box(x, y, col_w, 142, "PASS_WITH_FLAGS · 0 excluded · 4 wells overfilled",
             ["MPOB_027 needs 1067 µL of the 1050 µL budget (+1.6 %). Dispensed as an",
              "approved overfill: ~1517 µL well, concentrations ~1.2 % below design.",
              "Every other dose back-calculates within 0.04 % of design (3,720 doses",
              "checked; tolerance ±1 %)."], AMBER, bg=AMBER_L, step="4  RESULT")

    # campaign 2 flow
    x, y = 730, top + 50
    flow_box(x, y, col_w, 104, "70 gpCAM designs + 2 controls = 72 conditions",
             ["35 exploit (q-NEI) + 35 explore (information gain), GP_01–GP_70,",
              "transcribed from the design PDF; PQQ converted µM → mM before building."], GPC, step="1  DESIGN SOURCE")
    y += 116
    flow_box(x, y, col_w, 104, "Profile choices specific to this campaign",
             ["plate_groups removed: one design set, one group",
              "overfill_conditions: [ ]  (approvals are per design; none for gpCAM)"], GPC, step="2  SETUP")
    y += 116
    s.rect(x, y, col_w, 300, fill="white", stroke=GPC, sw=1.6, rx=12)
    s.text(x + 18, y + 24, "3  LAYOUT · 4 plates · 312 wells (296 dispensed)", size=11, weight="bold", fill=GPC)
    c2 = ctrl_or(lambda cid: GPC)
    for p in range(1, 5):
        px = x + 18 + (p - 1) * 160
        mini_plate(s, px, y + 36, gp, p, c2, excluded=gp_ex, pitch=9.6, r=3.6)
        s.text(px + 65, y + 36 + 8 * 9.6 + 30, f"P{p}", size=11.5, fill=MUT, anchor="middle")
    s.lines(x + 22, y + 168, ["Same layout rules, one design group. The 16 crossed wells belong to",
                              "GP_59, GP_58, GP_49 and GP_52: left empty at the bench, listed in flags.csv,",
                              "and counted against the 25 % exclusion limit (5 % here)."], size=12.5, lh=19, fill=INK)
    ly = y + 282
    s.circle(x + 26, ly - 4, 5, GPC); s.text(x + 36, ly, "GP designs", size=12)
    s.add(f'<path d="M{x + 140},{ly - 9} l10,10 M{x + 140},{ly + 1} l10,-10" stroke="{RED}" stroke-width="1.8"/>')
    s.text(x + 158, ly, "excluded + flagged (16 wells)", size=12)
    s.circle(x + 380, ly - 4, 5, CTRL1); s.circle(x + 394, ly - 4, 5, CTRL2); s.text(x + 406, ly, "controls", size=12)
    s.circle(x + 484, ly - 4, 5, GREY); s.text(x + 494, ly, "row B", size=12)
    y += 312
    s.rect(x, y, col_w, 142, fill=RED_L, stroke=RED, sw=1.6, rx=12)
    s.text(x + 18, y + 24, "4  RESULT", size=11, weight="bold", fill=RED)
    s.text(x + 18, y + 46, "PASS_WITH_FLAGS · 4 designs do not fit 1050 µL", size=15, weight="bold")
    bars = [("GP_59", 23.7), ("GP_58", 12.3), ("GP_49", 5.0), ("GP_52", 2.7)]
    for i, (g, pct) in enumerate(bars):
        yy = y + 64 + i * 15
        s.text(x + 60, yy + 9, g, size=10.5, anchor="end", mono=True)
        s.rect(x + 66, yy, pct * 9, 9, fill=RED, stroke="none", rx=2)
        s.text(x + 72 + pct * 9, yy + 9, f"−{pct} %", size=10.5, fill=RED, weight="bold")
    s.lines(x + 330, y + 74, ["Reduction each design needs to fit,",
                              "even with the best HIGH/LOW choice.",
                              "Options: scale targets down, stronger",
                              "stocks, or leave out (decision pending)."], size=12, lh=16, fill=INK)

    s.text(40, 1282, "Plate maps drawn from each campaign's input/design_assigned.csv; excluded wells from output/flags.csv.  "
                     "Top-5 validation plate (fixed column layout) not shown.", size=11.5, fill=MUT)
    s.save("06_campaigns")


# =========================================================================== #
# P3 — onboarding
# =========================================================================== #
def fig_onboarding():
    s = SVG(1440, 1060)
    s.text(40, 52, "Onboarding a new scientist: what you edit, run, and never touch", size=28, weight="bold")
    s.text(40, 80, "The pipeline code stays the same. A new campaign is new inputs plus a few profile parameters.", size=15, fill=MUT)

    # ---- left: steps ------------------------------------------------------
    steps = [
        ("Start a campaign folder", ["Clone this repo (or copy your last campaign folder) to",
                                     "<project>_<MMDDYYYY>. One folder per campaign keeps inputs, outputs",
                                     "and approvals together. pip install -r pipeline/requirements.txt"],
         None),
        ("Fill in who and what: experiment.yaml", ["experiment: name, cycle, owner, objective, organism, assay,",
                                                   "design_method.  components + units.  open_questions you know of."],
         None),
        ("Stocks: components.csv → plan-stocks", ["List ranges + max stock conc, then plan, review, adopt. Or explore",
                                                  "by hand in stock_planner_web/index.html, or write the stock CSVs yourself."],
         "python harness.py plan-stocks"),
        ("Design: input/design.csv", ["Condition_ID, one column per component (final in-well conc, same",
                                      "names + units as the stocks), is_control TRUE for each control."],
         None),
        ("Volumes and layout: profiles/media-opt.yaml", ["well_volume, fixed_base_volume, reservoir + dead volume, tip classes,",
                                                         "replicates, rows_reserved, plate_groups. Mirror in experiment.yaml."],
         None),
        ("Preflight", ["Config drift + feasibility preview. Changes nothing. Fix until CONFIG OK."],
         "python harness.py check"),
        ("Run the cycle", ["Archives old outputs, runs 8 stages, prints a verdict."],
         "python harness.py run"),
        ("Read the verdict", ["dashboard.html, flags.csv, design_repair_report.md.",
                              "Flags or FAIL → triage ladder (targets, stocks, then params)."],
         None),
        ("Bench", ["Reservoirs from stock_S*_final.csv; hand-add fixed base;",
                   "load *_optimized.xlsx per tip class; log deviations in run_log.md."],
         None),
    ]
    x, y = 40, 112
    for i, (title, body, cmd) in enumerate(steps):
        h = 42 + 18 * len(body) + (32 if cmd else 0)
        s.rect(x, y, 660, h, fill="white", stroke=LINE, sw=1.2, rx=10)
        s.num(x + 24, y + 22, i + 1, fill=TEAL if i < 5 else (AMBER if i < 8 else TEAL))
        s.text(x + 46, y + 27, title, size=15, weight="bold")
        s.lines(x + 46, y + 48, body, size=12.5, lh=18, fill=INK)
        if cmd:
            s.pill(x + 46, y + 42 + 18 * len(body), cmd, fill=INK, size=11.5, mono=True, weight="normal")
        if i < len(steps) - 1:
            s.arrow(x + 24, y + h, x + 24, y + h + 9, sw=1.4)
        y += h + 10
    s.text(40, y + 14, "Or open Claude Code in the folder and say \"run the robotics agent\": it reads CLAUDE.md +",
           size=12, fill=MUT, italic=True)
    s.text(40, y + 30, "experiment.yaml, runs the same commands, and asks before changing stocks or limits.", size=12, fill=MUT, italic=True)

    # ---- right: file map --------------------------------------------------
    rx = 740
    groups = [
        ("EDIT — you own these", TEAL, TEAL_XL, [
            ("input/design.csv", "recipes: one row per condition"),
            ("input/stock_high_S1.csv · stock_low_S1.csv", "HIGH / LOW stock per component"),
            ("input/components.csv", "ranges + max stock conc (stock planning)"),
            ("profiles/media-opt.yaml", "params + layout the pipeline runs with"),
            ("experiment.yaml", "identity, components, controls, open questions"),
            ("notes/run_log.md", "bench deviations and decisions"),
        ]),
        ("ASK FIRST — shared code and rules", AMBER, AMBER_L, [
            ("pipeline/*.py", "prefer a YAML/CSV change over code"),
            ("tests/", "44+ tests; run python -m pytest tests -q"),
            ("CLAUDE.md", "agent rules of conduct"),
        ]),
        ("NEVER HAND-EDIT — regenerate by re-running", RED, RED_L, [
            ("input/design_assigned.csv · plate*.csv · plate_maps.txt", "Stage 1 layout"),
            ("output/*", "worklists, stock maps, flags, dashboard, logs"),
        ]),
    ]
    y = 112
    for title, col, bg, rows in groups:
        h = 46 + 42 * len(rows)
        s.rect(rx, y, 660, h, fill=bg, stroke=col, sw=1.6, rx=12)
        s.text(rx + 20, y + 28, title, size=14, weight="bold", fill=col)
        yy = y + 54
        for f, d in rows:
            s.text(rx + 20, yy, f, size=12, mono=True, weight="bold", fill=INK)
            s.text(rx + 20, yy + 17, d, size=12, fill=MUT)
            yy += 42
        y += h + 14

    # what-to-change table
    s.text(rx, y + 14, "IF YOUR EXPERIMENT DIFFERS…  change these (profile AND experiment.yaml, then check)", size=12, weight="bold", fill=MUT)
    table = [("different well volume / hand-added part", "well_volume, fixed_base_volume"),
             ("different components", "components.csv, stock CSVs, design columns"),
             ("different reservoirs", "source_well_volume, dead_volume, source_layout"),
             ("different tips / channels", "max_tip_volume, tip_ranges_uL"),
             ("replicates, reserved rows, grouping", "layout: replicates, seed, rows_reserved, plate_groups"),
             ("controls", "design.csv rows with is_control = TRUE"),
             ("a recipe slightly over budget", "overfill_conditions + max_overfill_pct (approve each)")]
    yy = y + 28
    for i, (a, b) in enumerate(table):
        if i % 2 == 0:
            s.rect(rx, yy, 660, 28, fill="#f6f8f7", stroke="none", rx=4)
        s.text(rx + 12, yy + 19, a, size=12.5)
        s.text(rx + 262, yy + 19, b, size=11, mono=True, fill=TEAL)
        yy += 28
    s.save("05_onboarding")


# =========================================================================== #
# 02 — wireframe: files ↔ stages
# =========================================================================== #
def fig_wireframe():
    s = SVG(1440, 1010)
    s.text(40, 52, "Wireframe: what each stage reads and writes", size=28, weight="bold")
    s.text(40, 80, "Every path comes from profiles/media-opt.yaml. Stages talk only through files, so any stage can be rerun on its own "
                   "(python harness.py run --from <stage>).", size=15, fill=MUT)
    cols = [(40, 380, "READS"), (450, 470, "STAGE  ·  module"), (950, 450, "WRITES")]
    for x, w, h in cols:
        s.text(x, 122, h, size=12, weight="bold", fill=MUT)
    rows = [
        ("config", "validate_config.py", True, ["experiment.yaml", "profiles/media-opt.yaml", "input/design.csv · stock_*_S1.csv"],
         ["output/config_check.json"], "experiment.yaml mirrors the profile; ranges match the design"),
        ("feasibility", "feasibility.py", False, ["input/design.csv", "input/stock_high_S1.csv · stock_low_S1.csv", "params: well_volume, fixed_base_volume"],
         ["output/design_repair_report.md / .json"], "per well: HIGH/LOW tier that fits; what cannot fit"),
        ("design", "build_design.py", True, ["input/design.csv", "layout: replicates, seed,", "        rows_reserved, plate_groups"],
         ["input/design_assigned.csv", "input/plate{k}.csv · plate_maps.txt"], "randomized wells; controls on every plate"),
        ("dispense", "run_all_plates.py → media_transfer.py", True, ["input/plate{k}.csv", "input/stock_high_S1.csv · stock_low_S1.csv"],
         ["output/transfer_instructions_plate{k}.csv/.xlsx", "output/stock_S*_final.csv · reservoir_volumes.csv", "output/flags.csv · run_manifest.json"], "µL per well and component; source assignment"),
        ("optimize", "optimize_transfers.py", True, ["output/transfer_instructions_plate{k}.csv"],
         ["output/*_plate{k}_optimized.xlsx", "output/…_all_<tip class>_optimized.xlsx  (one per tip size)"], "8-channel column actions; relabels source rows"),
        ("validate", "test_worklist.py", True, ["worklists (raw + optimized)", "stock_all_final.csv · design_assigned.csv", "flags.csv"],
         ["output/logs/validate.log"], "back-calculates every dose; layout + optimizer legality"),
        ("volumes", "check_volumes.py", False, ["worklists · stock_all_final.csv"],
         ["output/logs/volumes.log"], "reservoir depletion; dense recipes"),
        ("dashboard", "dashboard.py", False, ["experiment.yaml · output/* · notes/run_log.md"],
         ["output/dashboard.html"], "one static status page"),
    ]
    y, rh = 136, 96
    for i, (name, mod, gate, reads, writes, what) in enumerate(rows):
        yy = y + i * rh
        s.rect(40, yy, 380, rh - 14, fill="white", stroke=LINE, rx=8)
        s.lines(54, yy + 24, reads, size=11, lh=18, mono=True, fill=INK)
        s.rect(450, yy, 470, rh - 14, fill=AMBER_L if gate else "white", stroke=AMBER if gate else LINE, sw=1.6,
               dash=None if gate else "5 4", rx=8)
        s.num(476, yy + 26, i + 1)
        s.text(498, yy + 31, name, size=16, weight="bold")
        s.text(610, yy + 31, mod, size=11, mono=True, fill=TEAL)
        s.text(476, yy + 60, what, size=12.5, fill=INK)
        s.rect(950, yy, 450, rh - 14, fill=TEAL_XL, stroke=TEAL_L, rx=8)
        s.lines(964, yy + 24, writes, size=11, lh=18, mono=True, fill=TEAL)
        s.arrow(420, yy + (rh - 14) / 2, 447, yy + (rh - 14) / 2)
        s.arrow(920, yy + (rh - 14) / 2, 947, yy + (rh - 14) / 2)
    yb = y + 8 * rh + 6
    s.rect(40, yb, 1360, 92, fill="#f6f8f7", stroke=LINE, rx=10)
    s.text(60, yb + 28, "harness.py wraps all eight", size=14, weight="bold")
    s.lines(60, yb + 52, ["before: copies output/ to output/archive/<timestamp>/   ·   after: output/run_summary.json, run_history.jsonl, logs/<stage>.log",
                          "verdict: PASS (0) · PASS_WITH_FLAGS (2) · FAIL (1)   ·   status: STALE if any input's sha256 changed since the last run"],
            size=12.5, lh=20, fill=INK)
    s.save("02_wireframe")


# =========================================================================== #
# 03 — one well, worked example (from the demo run)
# =========================================================================== #
def fig_worked_well():
    ass = ROOT / "input/design_assigned.csv"
    if not ass.exists():
        print("03_worked_well.svg: run `python pipeline/harness.py run` first — skipped")
        return
    rows = read_assigned(ROOT)
    r0 = next(r for r in rows if r["Condition_ID"].startswith("DEMO"))
    plate, well, cid = int(r0["Plate"]), r0["Well"], r0["Condition_ID"]
    comps = [k for k in r0 if k not in ("Condition_ID", "Plate", "Well", "Replicate")]
    stocks = {}
    for tier in ("high", "low"):
        with open(ROOT / f"input/stock_{tier}_S1.csv", newline="") as f:
            for r in csv.DictReader(f):
                stocks[(tier, r["Component"])] = float(r["Concentration"])
    vols = {}
    with open(ROOT / f"output/transfer_instructions_plate{plate}.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["Dest_Well"] != well:
                continue
            sp = r["Source_Plate"]
            parts = sp.split("_", 2)                     # S5_high_Methanol / S13_water
            key = ("water", "water") if parts[1] == "water" else (parts[1], parts[2])
            vols.setdefault(key, [0.0, sp])[0] += float(r["Transfer_Vol"])
    import yaml
    prof = yaml.safe_load(open(ROOT / "profiles/media-opt.yaml"))["params"]
    wv, fb = float(prof["well_volume"]), float(prof["fixed_base_volume"])

    s = SVG(1440, 640)
    s.text(40, 52, "One well, worked through", size=28, weight="bold")
    s.text(40, 80, f"{cid}, plate {plate} well {well}, from the demo run in this repo. Each component: "
                   f"µL = target × {wv:g} µL ÷ stock concentration.", size=15, fill=MUT)
    hdr = ["component", "target (mM)", "stock used", "stock (mM)", "calculation", "µL"]
    xs = [40, 200, 330, 500, 620, 1010]
    for x, h in zip(xs, hdr):
        s.text(x, 128, h, size=12, weight="bold", fill=MUT)
    y = 146
    palette = ["#0f6e63", "#2f8f7f", "#5aa898", "#3f86b8", "#7aa9cf", "#b5569a"]
    seg = []
    for i, c in enumerate(comps):
        target = float(r0[c])
        hit = [(k, v) for k, v in vols.items() if k[1] == c]
        if i % 2 == 0:
            s.rect(30, y - 4, 1040, 40, fill="#f6f8f7", stroke="none", rx=6)
        s.text(40, y + 21, c, size=14, weight="bold")
        s.text(200, y + 21, f"{target:.6g}", size=14, mono=True)
        if hit:
            (tier, _), (v, sp) = hit[0]
            conc = stocks[(tier, c)]
            s.pill(330, y + 5, f"{tier.upper()} · {sp.split('_')[0]}", fill=TEAL if tier == "high" else TEAL_L,
                   color="white" if tier == "high" else INK, size=11)
            s.text(500, y + 21, f"{conc:g}", size=14, mono=True)
            s.text(620, y + 21, f"{target:.4g} × {wv:g} ÷ {conc:g}", size=13, mono=True, fill=MUT)
            s.text(1060, y + 21, f"{v:.2f}", size=15, mono=True, weight="bold", anchor="end")
            seg.append((c, v, palette[i % len(palette)]))
        else:
            s.text(330, y + 21, "target 0 → no transfer", size=13, fill=MUT)
            s.text(1060, y + 21, "0", size=15, mono=True, anchor="end")
        y += 40
    wvol = vols.get(("water", "water"), [0.0, ""])[0]
    s.text(40, y + 21, "Water", size=14, weight="bold")
    s.text(330, y + 21, "tops the robot part up to well_volume − fixed_base_volume", size=13, fill=MUT)
    s.text(1060, y + 21, f"{wvol:.2f}", size=15, mono=True, weight="bold", anchor="end")
    seg.append(("Water", wvol, "#cfe3f0"))
    y += 40
    total = sum(v for _, v, _ in seg)
    s.add(f'<line x1="620" y1="{y + 4}" x2="1070" y2="{y + 4}" stroke="{INK}" stroke-width="1"/>')
    s.text(620, y + 28, "pipetted by the robot", size=14, weight="bold")
    s.text(1060, y + 28, f"{total:.2f}", size=15, mono=True, weight="bold", anchor="end")
    s.text(620, y + 54, "hand-added after the run (fixed_base_volume)", size=14, fill=MUT)
    s.text(1060, y + 54, f"{fb:.2f}", size=15, mono=True, anchor="end", fill=MUT)
    s.text(620, y + 80, "final well volume", size=14, weight="bold")
    s.text(1060, y + 80, f"{total + fb:.2f}", size=15, mono=True, weight="bold", anchor="end")

    # stacked bar
    bx, by_, bw, bh = 1160, 120, 90, 440
    sc = bh / (total + fb)
    yy = by_ + bh
    s.rect(bx, by_, bw, fb * sc, fill="#e8dcb4", stroke="white", rx=0)
    s.text(bx + bw + 10, by_ + fb * sc / 2 + 5, f"{fb:g} µL by hand", size=12, fill=MUT)
    for name, v, col in seg:
        h = v * sc
        yy -= h
        s.rect(bx, yy, bw, h, fill=col, stroke="white", sw=1, rx=0)
        if h > 8:
            s.text(bx + bw + 10, yy + h / 2 + 4, f"{name} {v:.0f}", size=10.5, fill=INK)
    s.text(bx + bw / 2, by_ - 12, f"{total + fb:g} µL", size=13, weight="bold", anchor="middle")
    s.lines(40, 590, ["Tier choice (stock_selection: budget): for each well the engine tries HIGH/LOW combinations and keeps one where every dose is",
                      "≥ min_transfer_volume and the doses fit the budget. Validation then recomputes concentration = Σ(µL × stock) ÷ well_volume for every dose."],
            size=12.5, lh=19, fill=MUT)
    s.save("03_worked_well")


# =========================================================================== #
# 04 — 8-channel optimizer
# =========================================================================== #
def fig_optimizer():
    s = SVG(1440, 720)
    s.text(40, 52, "How the optimizer turns single transfers into 8-channel actions", size=28, weight="bold")
    s.text(40, 80, "Channel k sits over row k. A reservoir holds one stock in every row, so the optimizer can relabel each transfer's "
                   "source row to match its destination row.", size=15, fill=MUT)
    R = "ABCDEFGH"
    # before
    s.text(40, 128, "BEFORE  (worklist from Stage 2)", size=12, weight="bold", fill=MUT)
    vols = [42.1, None, 18.7, 55.0, 23.4, 61.9, 30.2, 47.5]
    y = 146
    for i, v in enumerate(vols):
        if v is None:
            continue
        s.rect(40, y, 420, 30, fill="white", stroke=LINE, rx=5)
        s.text(54, y + 20, f"S1_high_Phosphates  A1  →  dest_1  {R[i]}3   {v:5.1f} µL", size=12.5, mono=True)
        y += 36
    s.text(40, y + 18, "7 transfers = 7 aspirate + 7 dispense cycles", size=13, fill=RED, weight="bold")

    # middle picture
    mx = 560
    s.text(mx, 128, "ONE COLUMN ACTION", size=12, weight="bold", fill=MUT)
    s.rect(mx, 146, 70, 8 * 44 + 20, fill="#eaf4f1", stroke=TEAL, sw=1.6, rx=8)
    s.text(mx + 35, 146 + 8 * 44 + 42, "reservoir S1", size=12, anchor="middle", fill=MUT)
    s.text(mx + 35, 146 + 8 * 44 + 58, "(one stock, all rows)", size=11, anchor="middle", fill=MUT)
    dx = mx + 300
    s.rect(dx, 146, 70, 8 * 44 + 20, fill="white", stroke=LINE, sw=1.4, rx=8)
    s.text(dx + 35, 146 + 8 * 44 + 42, "dest_1 column 3", size=12, anchor="middle", fill=MUT)
    for i, v in enumerate(vols):
        cy = 166 + i * 44
        s.text(mx - 12, cy + 5, R[i], size=12, anchor="end", fill=MUT)
        s.circle(mx + 35, cy, 14, TEAL if v else "#cfe0db")
        s.circle(dx + 35, cy, 14, GREY if v is None else TEAL_XL, stroke=LINE)
        if v is None:
            s.text(dx + 35, cy + 4, "B", size=11, anchor="middle", fill=MUT)
            s.text((mx + dx) / 2 + 35, cy + 4, "row B reserved: channel 2 idle", size=11.5, fill=MUT, anchor="middle")
            continue
        s.arrow(mx + 52, cy, dx + 16, cy, color=TEAL, sw=1.6, marker="arrT")
        s.text((mx + dx) / 2 + 35, cy - 5, f"ch{i + 1} · {v:.1f} µL", size=11, anchor="middle", fill=TEAL)
    # after
    ax = 1030
    s.text(ax, 128, "AFTER  (optimized worklist)", size=12, weight="bold", fill=MUT)
    y = 146
    for i, v in enumerate(vols):
        if v is None:
            continue
        s.rect(ax, y, 370, 30, fill=TEAL_XL, stroke=TEAL_L, rx=5)
        s.text(ax + 12, y + 20, f"S1_high_Phosphates  {R[i]}1  →  {R[i]}3   {v:5.1f} µL", size=12.5, mono=True)
        y += 36
    s.text(ax, y + 18, "consecutive rows = 1 aspirate + 1 dispense", size=13, fill=TEAL, weight="bold")
    s.text(ax, y + 38, "only the source row changed (A1 → C1, D1, …)", size=12.5, fill=MUT)

    yb = 586
    s.rect(40, yb, 1360, 110, fill="#f6f8f7", stroke=LINE, rx=10)
    s.text(60, yb + 30, "Rules the optimizer keeps (and test_worklist.py re-checks)", size=14, weight="bold")
    s.lines(60, yb + 56, ["· volumes, destinations and stocks never change; only Source_Well rows are relabeled within the same reservoir column",
                          "· a group = same source plate + column and same destination plate + column, packed up to 8 channels",
                          "· runs again per tip class (0–50, 50–300, 300–1000 µL) so one robot run uses one tip size"],
            size=12.5, lh=19, fill=INK)
    log = ROOT / "output/logs/optimize.log"
    if log.exists():
        import re
        lines_ = []
        for l in log.read_text().splitlines():
            m = re.search(r"_all_([0-9.]+)-([0-9.]+)uL_optimized\.csv: (\d+) transfers → (\d+) actions", l)
            if m:
                lines_.append(f"{m[1]}–{m[2]} µL: {m[3]} → {m[4]}")
        if lines_:
            s.text(1380, yb + 30, "demo run, transfers → actions:  " + "   ·   ".join(lines_), size=11.5, fill=TEAL, anchor="end")
    s.save("04_optimizer")



if __name__ == "__main__":
    fig_pipeline()
    fig_wireframe()
    fig_worked_well()
    fig_optimizer()
    fig_onboarding()
    if (REE / "input/design_assigned.csv").exists() and (GP / "input/design_assigned.csv").exists():
        fig_campaigns()
    else:
        print("06_campaigns.svg: campaign folders not set (CAMPAIGN1_DIR / CAMPAIGN2_DIR) — kept as committed")
    print("wrote", *sorted(p.name for p in OUT.glob("*.svg")))
