"""
dashboard.py — build a static, self-contained status page: output/dashboard.html

Reads (never modifies) experiment.yaml, output/run_manifest.json, output/config_check.json,
output/test_report.json, and the presence/freshness of input/ and output/ files.

Status rule (from experiment.yaml › dashboard): a stage that has not run, or whose output
files are missing, shows PENDING (placeholder) — never green.

Run:
    cd pipeline
    python dashboard.py               # build from what is on disk
    python dashboard.py --run-tests   # also run test_worklist.py and record output/test_report.json
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INPUT, OUTPUT = ROOT / "input", ROOT / "output"
YAML_PATH = ROOT / "experiment.yaml"
MANIFEST = OUTPUT / "run_manifest.json"
CONFIG_CHECK = OUTPUT / "config_check.json"
TEST_REPORT = OUTPUT / "test_report.json"
SUMMARY = OUTPUT / "run_summary.json"
FLAGS = OUTPUT / "flags.csv"
REPAIR = OUTPUT / "design_repair_report.json"
DASHBOARD = OUTPUT / "dashboard.html"

PENDING, DONE, WARN, FAIL = "pending", "done", "warn", "fail"


def read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_tests() -> dict:
    """Run test_worklist.py and persist a small report (dashboard-only side effect)."""
    proc = subprocess.run([sys.executable, "test_worklist.py"], cwd=HERE, capture_output=True, text=True)
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    report = {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "exit_code": proc.returncode,
        "passed": proc.returncode == 0,
        "summary": next((l for l in reversed(lines) if "checks passed" in l), lines[-1] if lines else ""),
        "tail": lines[-15:],
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    TEST_REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


# --------------------------------------------------------------------------- #
# Stage status derivation
# --------------------------------------------------------------------------- #
def plate_numbers() -> list[int]:
    nums = []
    for p in INPUT.glob("plate*.csv"):
        m = re.fullmatch(r"plate(\d+)", p.stem)
        if m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def stale_inputs(manifest: dict | None) -> list[str]:
    """Inputs whose current sha256 differs from the one recorded in the manifest."""
    if not manifest:
        return []
    out = []
    for inp in manifest.get("inputs", []):
        p = ROOT / inp["path"]
        if p.exists() and sha256(p) != inp.get("sha256"):
            out.append(inp["path"])
    return out


def newest(paths) -> float:
    ts = [p.stat().st_mtime for p in paths if p.exists()]
    return max(ts) if ts else 0.0


def oldest(paths) -> float:
    ts = [p.stat().st_mtime for p in paths if p.exists()]
    return min(ts) if ts else 0.0


def manifest_foreign_paths(manifest: dict) -> list[str]:
    """Worklist/target paths in the manifest that do not resolve under this repo."""
    out = []
    for s in manifest.get("summaries", []):
        for key in ("worklist", "target_file"):
            v = s.get(key)
            if v and ROOT.resolve() not in Path(v).resolve().parents:
                out.append(v)
    return out


def stage_statuses(cfg: dict, manifest, cfg_check, test_report, summary=None, flags=None) -> list[dict]:
    """A stage is DONE only if its outputs exist, are newer than its inputs, and nothing upstream
    is FAIL/PENDING. Downstream of a problem is PENDING ('blocked'), never green."""
    plates = plate_numbers()
    n = len(plates)
    rows = []
    blocked_by = None

    def add(sid, status, detail, optional=False):
        nonlocal blocked_by
        stage = next((s for s in cfg["pipeline"]["stages"] if s["id"] == sid), {})
        if blocked_by and status in (DONE, WARN) and sid != "dashboard":
            status, detail = PENDING, f"blocked: upstream stage '{blocked_by}' is not clean (was: {detail})"
        if blocked_by is None and status in (FAIL, PENDING) and not optional:
            blocked_by = sid
        rows.append({"id": sid, "name": stage.get("name", sid), "command": stage.get("command", ""),
                     "status": status, "detail": detail, "optional": optional})

    design_inputs = [INPUT / "design.csv", INPUT / "stock_high_S1.csv", INPUT / "stock_low_S1.csv"]

    if cfg_check is None:
        add("config", PENDING, "validate_config.py has not been run")
    elif CONFIG_CHECK.stat().st_mtime < max(newest([YAML_PATH]), newest(design_inputs)):
        add("config", PENDING, "STALE — experiment.yaml or inputs changed since validate_config.py ran")
    elif not cfg_check.get("ok"):
        errs = cfg_check.get("errors", [])
        add("config", FAIL, f"{len(errs)} error(s): " + "; ".join(errs[:3]))
    elif cfg_check.get("warnings") or cfg_check.get("todos"):
        add("config", WARN, f"{len(cfg_check.get('warnings', []))} warning(s), {len(cfg_check.get('todos', []))} TODO(s)")
    else:
        add("config", DONE, "no drift")

    repair = read_json(REPAIR)
    if repair is None:
        add("feasibility", PENDING, "run `python harness.py check`")
    elif REPAIR.stat().st_mtime < newest(design_inputs):
        add("feasibility", PENDING, "STALE — design/stock inputs changed since the report")
    elif repair.get("status") == "FEASIBLE":
        add("feasibility", DONE, "every condition fits, no sub-minimum transfers")
    else:
        add("feasibility", WARN, f"{repair.get('status')}: {repair.get('remaining_infeasible', 0)} condition(s) cannot be "
            f"dispensed (wells excluded + flagged); sub-min conditions: {len(repair.get('sub_min_conditions', {}))}")

    gen1 = [INPUT / "design_assigned.csv", INPUT / "plate_maps.txt"] + [INPUT / f"plate{k}.csv" for k in plates]
    if not plates or not all(p.exists() for p in gen1):
        add("design", PENDING, "run build_design.py")
    elif oldest(gen1) < newest(design_inputs):
        add("design", PENDING, "STALE — design.csv / stock files are newer than the plate layout; rerun build_design.py")
    else:
        add("design", DONE, f"{n} plate target table(s)")

    if manifest is None:
        add("dispense", PENDING, "run run_all_plates.py")
    else:
        summ = manifest.get("summaries", [])
        clean = sum(1 for s in summ if s.get("clean"))
        stale = stale_inputs(manifest)
        foreign = manifest_foreign_paths(manifest)
        if clean < len(summ):
            add("dispense", FAIL, f"{clean}/{len(summ)} plates clean (see per-plate table)")
        elif stale:
            add("dispense", PENDING, "STALE — inputs changed since this run: " + ", ".join(stale))
        elif n and len(summ) != n:
            add("dispense", PENDING, f"manifest covers {len(summ)} plate(s) but input has {n}")
        elif foreign:
            add("dispense", WARN, f"manifest paths point outside this repo (e.g. {foreign[0]}); regenerate for clean provenance")
        else:
            n_ex = int((flags["type"] == "excluded_well").sum()) if flags is not None and "type" in flags else 0
            n_sub = int((flags["type"] == "sub_min_transfer").sum()) if flags is not None and "type" in flags else 0
            if n_ex or n_sub:
                add("dispense", WARN, f"{clean}/{len(summ)} plates clean — FLAGGED: {n_ex} well(s) EXCLUDED, "
                                      f"{n_sub} sub-minimum transfer(s) (see flags panel)")
            else:
                add("dispense", DONE, f"{clean}/{len(summ)} plates clean")

    opt = sorted(OUTPUT.glob("transfer_instructions_plate*_optimized.xlsx"))
    raw = sorted(p for p in OUTPUT.glob("transfer_instructions_plate*.csv"))
    if not opt:
        add("optimize", PENDING, "run optimize_transfers.py per plate")
    elif n and len(opt) != n:
        add("optimize", FAIL, f"{len(opt)}/{n} plates optimized — a plate has no loadable file")
    elif oldest(opt) < newest(raw):
        add("optimize", PENDING, "STALE — a worklist CSV is newer than its optimized file")
    else:
        add("optimize", DONE, f"{len(opt)} optimized file(s)")

    wl = opt + raw
    sres = {r["id"]: r for r in (summary or {}).get("stages", [])}
    try:
        s_time = datetime.fromisoformat(summary["finished_at"]).timestamp() if summary else 0
    except (KeyError, ValueError):
        s_time = 0
    if "validate" in sres and s_time >= newest(wl):
        v = sres["validate"]
        add("validate", DONE if v["ok"] else FAIL, v["last_line"] or "see log")
    elif test_report is None:
        add("validate", PENDING, "run test_worklist.py (or dashboard.py --run-tests)")
    else:
        try:
            rep_time = datetime.fromisoformat(test_report["generated_at"]).timestamp()
        except (KeyError, ValueError):
            rep_time = 0
        if wl and rep_time < newest(wl):
            add("validate", PENDING, "STALE — worklists are newer than the last test report; rerun dashboard.py --run-tests")
        elif test_report.get("passed"):
            add("validate", DONE, test_report.get("summary", "ALL CHECKS PASSED"))
        else:
            add("validate", FAIL, test_report.get("summary", "checks failed"))

    vol = sres.get("volumes")
    if vol and s_time >= newest(wl):
        add("volumes", DONE if vol["ok"] else WARN, ("advisory: " if not vol["ok"] else "") + (vol["last_line"] or ""), optional=True)
    else:
        add("volumes", PENDING, "optional audit; run `python harness.py run` or check_volumes.py", optional=True)
    add("dashboard", DONE, "this page")
    return rows


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
def esc(x) -> str:
    return html.escape(str(x))


def badge(status: str) -> str:
    return f'<span class="b {status}">{status.upper()}</span>'


def table(headers, rows) -> str:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def build_html(cfg: dict, stages, manifest, cfg_check, test_report, summary=None, flags=None) -> str:
    exp = cfg["experiment"]
    params = (manifest or {}).get("params", {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = {s: sum(1 for r in stages if r["status"] == s) for s in (DONE, WARN, FAIL, PENDING)}
    required = [r for r in stages if not r.get("optional")]
    blocking = (cfg_check or {}).get("blocking_open_questions", [])
    ready = (all(r["status"] in (DONE, WARN) for r in required)
             and not blocking and bool(cfg_check and cfg_check.get("ok")))
    flagged = any(r["id"] in ("dispense", "feasibility") and r["status"] == WARN for r in required)
    # The harness verdict is authoritative: no summary, a FAIL, or a partial run is never "ready".
    ready = ready and bool(summary) and summary.get("verdict") != "FAIL" and not summary.get("partial_run")
    overall = (FAIL if any(r["status"] == FAIL for r in required) else
               PENDING if any(r["status"] == PENDING for r in required) else
               WARN if any(r["status"] == WARN for r in required) else DONE)
    verdict = (summary or {}).get("verdict")
    banner = ('<div class="card ok">READY for bench review (the scientist still decides).</div>' if ready and not flagged else
              '<div class="card nr"><b>READY FOR REVIEW — WITH FLAGS.</b> Excluded wells are NOT dispensed; sub-minimum '
              'transfers are less accurate. Review the flags panel before the bench.</div>' if ready else
              '<div class="card nr"><b>NOT READY FOR THE ROBOT.</b> ' +
              (f"Blocking open questions: {esc(', '.join(blocking))}. " if blocking else "") +
              "Resolve failed/pending required stages first.</div>")
    notes_path = ROOT / cfg["dashboard"].get("notes_file", "notes/run_log.md")
    notes_html = (f"<pre>{esc(notes_path.read_text()[:5000])}</pre>" if notes_path.exists()
                  else f"<p class='ph'>{esc(cfg['dashboard']['notes_placeholder'])}</p>")

    flags_html = "<p class='ph'>no flags (file output/flags.csv not present or empty)</p>"
    if flags is not None and len(flags):
        ex = flags[flags["type"] == "excluded_well"]
        sm = flags[flags["type"] == "sub_min_transfer"]
        parts = []
        if len(ex):
            parts.append(f"<b>{len(ex)} EXCLUDED well(s) — not dispensed</b>" + table(
                ["Plate", "Well", "Why"], [[esc(r.plate), esc(r.well), esc(r.detail)] for r in ex.itertuples()]))
        if len(sm):
            parts.append(f"<b>{len(sm)} sub-minimum transfer(s) — less accurate</b>" + table(
                ["Plate", "Well", "Component", "µL"], [[esc(r.plate), esc(r.well), esc(r.component), esc(r.volume_uL)]
                                                     for r in sm.itertuples()]))
        flags_html = "".join(parts) or flags_html
    if verdict:
        flags_html = f"<p>Last harness verdict: <b>{esc(verdict)}</b> ({esc(summary.get('finished_at', ''))})</p>" + flags_html

    stage_rows = [[badge(r["status"]), esc(r["name"]), f"<code>{esc(r['command'])}</code>", esc(r["detail"])]
                  for r in stages]

    plate_rows = []
    for s in (manifest or {}).get("summaries", []):
        ft = s.get("failed_transfers", 0)
        plate_rows.append([esc(Path(s.get("worklist", "?")).name), esc(s.get("dest_wells", "?")), esc(s.get("transfers", "?")),
                           esc(s.get("source_wells_used", "?")), esc(s.get("new_wells", "?")), esc(s.get("stock_fallbacks", "?")),
                           esc(ft if isinstance(ft, int) else len(ft)), badge(DONE if s.get("clean") else FAIL)])
    plate_html = (table(["Worklist", "Dest wells", "Transfers", "Src wells used", "New wells", "Fallbacks", "Failed", "Clean"], plate_rows)
                  if plate_rows else '<p class="ph">No worklists yet — run Stage 2 (placeholder).</p>')

    lim_rows = []
    for ykey, v in cfg["limits"].items():
        lim_rows.append([esc(ykey), esc(v), esc(params.get(ykey.replace("_uL", ""), "—")) if params else "—"])
    lim_html = table(["Limit (experiment.yaml)", "Declared", "Last run (manifest)"], lim_rows)

    oq_rows = [[esc(q["id"]), esc(q["question"]), esc(q.get("blocks", "")), esc(q.get("owner", ""))]
               for q in cfg.get("open_questions", [])]
    todos = (cfg_check or {}).get("todos", [])
    todo_html = ("<ul>" + "".join(f"<li><code>{esc(t)}</code></li>" for t in todos) + "</ul>") if todos else "<p class='ph'>none recorded</p>"

    warn_html = ""
    if cfg_check and cfg_check.get("warnings"):
        warn_html = "<ul>" + "".join(f"<li>{esc(w)}</li>" for w in cfg_check["warnings"]) + "</ul>"

    test_tail = ""
    if test_report and not test_report.get("passed"):
        test_tail = "<pre>" + esc("\n".join(test_report.get("tail", []))) + "</pre>"

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Robotics Agent Dashboard</title>
<style>
:root{{--bg:#fafaf7;--fg:#1c1c1a;--mut:#6b6b66;--card:#fff;--line:#e3e3dc;--done:#2e7d32;--warn:#b26a00;--fail:#c62828;--pend:#757575}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bt:#111;--bg:#161614;--fg:#ece9e6;--mut:#9a9a92;--card:#1f1f1c;--line:#34342f;--done:#66bb6a;--warn:#ffb74d;--fail:#ef5350;--pend:#9e9e9e}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1000px;margin:0 auto;padding:24px 16px 64px}}
h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:16px;margin:28px 0 8px}}
.sub{{color:var(--mut);margin:0 0 16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:12px;overflow-x:auto}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}}
.kpi b{{display:block;font-size:24px}} .kpi span{{color:var(--mut);font-size:13px}}
table{{border-collapse:collapse;width:100%;font-size:14px}} th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.03em}}
code,pre{{font:12.5px ui-monospace,monospace}} pre{{white-space:pre-wrap}}
.b{{display:inline-block;padding:1px 8px;border-radius:99px;font-size:11px;font-weight:700;color:var(--bt,#fff)}}
.b.done{{background:var(--done)}} .b.warn{{background:var(--warn)}} .b.fail{{background:var(--fail)}} .b.pending{{background:var(--pend)}}
.ph{{color:var(--mut);font-style:italic}} .nr{{border-color:var(--fail);border-width:2px}} .ok{{border-color:var(--done)}}
</style></head><body><main>
<h1>{esc(exp['name'])} {badge(overall)}</h1>
<p class="sub">{esc(exp['objective'].strip().splitlines()[0])} · built {esc(now)} · profile <code>{esc(exp['profile'])}</code></p>

{banner}
<div class="grid">
<div class="card kpi"><b>{counts[DONE]}</b><span>stages done</span></div>
<div class="card kpi"><b>{counts[WARN]}</b><span>warnings</span></div>
<div class="card kpi"><b>{counts[FAIL]}</b><span>failed</span></div>
<div class="card kpi"><b>{counts[PENDING]}</b><span>pending</span></div>
<div class="card kpi"><b>{len(plate_numbers())}</b><span>destination plates</span></div>
</div>

<h2>Flags (review before the bench)</h2><div class="card">{flags_html}</div>

<h2>Pipeline stages</h2><div class="card">{table(["Status","Stage","Command (from pipeline/)","Detail"], stage_rows)}{test_tail}</div>

<h2>Per-plate worklists</h2><div class="card">{plate_html}</div>

<h2>Limits: declared vs last run</h2><div class="card">{lim_html}</div>

<h2>Config warnings</h2><div class="card">{warn_html or "<p class='ph'>none</p>"}</div>

<h2>Open questions</h2><div class="card">{table(["ID","Question","Blocks","Owner"], oq_rows) if oq_rows else "<p class='ph'>none</p>"}</div>

<h2>Unfilled placeholders (TODO)</h2><div class="card">{todo_html}</div>

<h2>Run notes</h2><div class="card">{notes_html}</div>
</main></body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--run-tests", action="store_true", help="run test_worklist.py and record the result")
    args = ap.parse_args()

    if not YAML_PATH.exists():
        print(f"experiment.yaml not found at {YAML_PATH}")
        return 1
    cfg = yaml.safe_load(YAML_PATH.read_text())
    test_report = run_tests() if args.run_tests else read_json(TEST_REPORT)
    manifest, cfg_check = read_json(MANIFEST), read_json(CONFIG_CHECK)
    summary = read_json(SUMMARY)
    try:
        flags = pd.read_csv(FLAGS) if FLAGS.exists() else None
    except (OSError, pd.errors.EmptyDataError):
        flags = None
    stages = stage_statuses(cfg, manifest, cfg_check, test_report, summary, flags)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    DASHBOARD.write_text(build_html(cfg, stages, manifest, cfg_check, test_report, summary, flags))
    for r in stages:
        print(f"  {r['status']:<8}{r['id']:<10}{r['detail']}")
    print(f"Wrote {DASHBOARD.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
