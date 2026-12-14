# Tech stack & standards — Robotics Worklist Harness

> Status: approved · Last updated: 2026-10-05
> The **how**. Entries marked (derived) cite the file that proves them. This document is the
> authority for every `plan.md`; deviations need an ADR in `decisions.md`.

## 1. Language & runtime
- Language / version: **Python ≥ 3.11** (local evidence: Python 3.13.5). [ASSUMED: floor 3.11 for agent/CI portability; USER-approved]
- Strictness settings: type hints encouraged on new/changed public functions; no mypy gate yet. [ASSUMED]
- Runtime / platform / supported versions: macOS / Linux CLI; Windows best-effort only. [ASSUMED]

## 2. Frameworks
- Application: plain Python modules/scripts (no web framework). [DERIVED: pipeline/*.py]
- UI: none (v1) beyond the static read-only `output/dashboard.html` status page (ADR-005). [USER: non-goal]
- API: none (v1).
- Background jobs / scheduling: none.

## 3. Data layer
- Database: none.
- Query layer / ORM: none.
- Migrations: N/A.
- Caching: N/A.
- File / blob storage: project-local `input/` and `output/` CSV/XLSX; generated paths gitignored. [DERIVED: .gitignore, input/README.md, output/README.md]

## 4. Auth & authorization
- Authentication: N/A (local filesystem tool).
- Authorization model: N/A.
- Session / token handling: N/A.

## 5. External services
| Service | Purpose | Failure posture |
|---|---|---|
| Hamilton Vantage (offline) | Consumes optimized `.xlsx` worklists at the bench | Out of process; harness never talks to the robot. Invalid worklists must fail validation before bench use. [DERIVED: README.md] |

## 6. Build & dependencies
- Package manager / lockfile policy: `pip` + pinned `pipeline/requirements.txt`. No lockfile required in v1; pins are the contract. [DERIVED: pipeline/requirements.txt]
- Current deps: `pandas==2.3.3`, `numpy==2.1.3`, `openpyxl==3.1.5`, `python-calamine==0.7.0`. [DERIVED]
- Planned adds (approved): `PyYAML`, `pytest` (pinned when introduced). [USER-approved]
- Build command: `pip install -r pipeline/requirements.txt`
- Dependency policy: **ask before adding**; small pure libraries OK if pinned and justified; disqualify unmaintained, heavy, or unclear-license packages. Maintainer approves. [USER-approved]

## 7. Testing strategy
- Frameworks: **`pytest`** for unit and integration tests; existing end-to-end chemistry checks from `pipeline/test_worklist.py` retained or ported. [USER-approved; DERIVED: test_worklist.py]
- Layers and split:
  - **Unit:** pure helpers (well parsing, dilution math, overflow naming, YAML schema load/validate).
  - **Integration:** Stage 1→2→3 on fixture inputs under `tests/fixtures/` (or committed minimal design/stock samples).
  - **E2E / chemistry:** back-calculation, volume conservation, optimizer invariance, column-move legality (today’s `test_worklist.py` suite).
- Coverage bar: no numeric % gate yet; **every new pure function and every YAML schema field** has at least one test. [ASSUMED]
- Always requires a test: dilution/volume logic changes; schema changes; any bug fix that regressed a check.
- Run tests: `cd pipeline && pytest` (after pytest landing); until then `python test_worklist.py` remains valid. [ASSUMED: pytest root may move to repo root — decide in feature plan]

## 8. Code conventions
- Directory layout (current → target direction):
  - `pipeline/` — engine and runners [DERIVED]
  - `input/` — maintained design + stock seeds; generated layouts [DERIVED]
  - `output/` — generated worklists and manifests [DERIVED]
  - `sdd/` — constitution and feature specs [DERIVED]
  - Future: project **profile YAML** (path finalized in feature spec); `tests/` for pytest. [PROPOSED]
- Naming: snake_case modules/functions; stable stage names (build_design / run_all / optimize).
- Module boundaries: dilution/transfer engine (`media_transfer.py`) stays importable and free of hard-coded cycle paths; runners load config. [DERIVED: media_transfer.py docstring]
- Error handling: fail early with clear messages; write no partial “ready for robot” artifacts on validation failure. [ALIGNED: mission principles]
- Logging: stdout progress lines + `output/run_manifest.json` provenance. [DERIVED: run_all_plates.py, run_manifest.json]
- Configuration & secrets: project params via YAML/profile (target); no secrets expected in v1. Do not commit credentials.
- Format / lint: no formatter enforced yet. [ASSUMED: defer ruff/black until first harness feature lands]

## 9. Security bar
- Input validation: schema-validate YAML; reject design/stock inconsistencies before writing outputs (components missing from stocks, targets above stock, etc.). [DERIVED: build_design.py validation]
- Secret handling: none expected; if API keys appear later, env vars only — never in YAML committed to the repo.
- Authorization checks: N/A.
- Never logged: none today; never log credentials.
- Dependency / vulnerability scanning: deferred with CI. [ASSUMED]

## 10. Accessibility & i18n
- Standard: N/A (no UI).
- Non-negotiables: N/A.
- Localization: English-only docs and error messages in v1. [ASSUMED]

## 11. Observability
- Log format: human-readable stdout (`[OK]`, check summaries).
- Metrics / tracing: none beyond `run_manifest.json` (params, input sha256, plate summaries). [DERIVED]
- Error reporting: non-zero exit codes on failure.
- Every new stage/job must emit: success/failure on stdout and, when it produces artifacts, a manifest entry or equivalent fingerprint.

## 12. Performance budgets
| Surface | Budget | Measured by |
|---|---|---|
| Full media-opt cycle (≤10 destination plates) | Completes in **< 5 minutes** on a laptop | Wall clock of Stage 1+2+3 |
| Unit test suite | **< 60 seconds** | `pytest` duration |
| Correctness | Overrides speed | Chemistry checks must pass; no “fast but approximate” mode |

## 13. Environments & delivery
- Local: clone/copy repo → `pip install -r pipeline/requirements.txt` → run stages / pytest.
- CI: **deferred**; introduce when git remote + first harness PR exist. [USER-approved]
- Staging / production: N/A — bench consumption of files is “production.”
- Deploy & rollback: regenerate outputs from inputs; delete `output/*` and re-run. No deploy pipeline.

## Pre-merge gate (the exact command sequence)

```bash
pip install -r pipeline/requirements.txt
cd pipeline && python test_worklist.py   # until pytest lands
# after pytest lands:
# pytest
```

[ASSUMED: exact pytest path finalized in the harness feature plan.]

## Assumptions
- [ASSUMED: Python ≥ 3.11 floor; 3.13 OK for local]
- [ASSUMED: no formatter/linter gate until explicitly added]
- [ASSUMED: pytest becomes the single entrypoint; `test_worklist.py` logic is not discarded]
- [ASSUMED: git init happens soon; CI after first feature]

## Changelog
- 2026-10-05 — created from approved interview defaults (Python floor, pytest, git/CI deferral, dep policy, PyYAML).
