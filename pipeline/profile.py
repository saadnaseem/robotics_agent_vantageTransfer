"""Load and validate project profile YAML for the robotics worklist harness."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from media_transfer import DEFAULT_PARAMS

ROOT_DEFAULT = Path(__file__).resolve().parent.parent

REQUIRED_TOP = ("project", "inputs", "outputs", "params", "layout", "limitations")
REQUIRED_PROJECT = ("id", "description")
REQUIRED_INPUTS = ("design", "stock_high", "stock_low")
REQUIRED_OUTPUTS = (
    "directory",
    "layout_directory",
    "design_assigned",
    "plate_pattern",
    "plate_maps",
    "worklist_pattern",
    "optimized_pattern",
    "manifest",
)
REQUIRED_LAYOUT = ("replicates", "seed", "rows_reserved")

# Params keys we accept in YAML (subset/override of DEFAULT_PARAMS + nested water_source).
ALLOWED_PARAM_KEYS = set(DEFAULT_PARAMS.keys())


class ProfileError(ValueError):
    """Invalid project profile (schema or paths)."""

    def __init__(self, message: str, *, code: str = "profile_invalid", field: str | None = None):
        super().__init__(message)
        self.code = code
        self.field = field


def _require_keys(obj: dict, keys: tuple[str, ...], prefix: str) -> None:
    if not isinstance(obj, dict):
        raise ProfileError(f"'{prefix}' must be a mapping", field=prefix)
    missing = [k for k in keys if k not in obj]
    if missing:
        field = f"{prefix}.{missing[0]}"
        raise ProfileError(f"Missing required field '{field}'", field=field)
    unknown = [k for k in obj if k not in keys and not (prefix == "params")]
    # params allow only ALLOWED_PARAM_KEYS; handled separately
    if prefix != "params" and unknown:
        # allow extra keys only nowhere — strict
        # for project/inputs/outputs/layout use exact key sets; limitations is a list
        allowed = set(keys)
        extras = [k for k in obj if k not in allowed]
        if extras:
            field = f"{prefix}.{extras[0]}"
            raise ProfileError(f"Unknown field '{field}'", field=field)


def _resolve(root: Path, p: str | Path) -> Path:
    path = Path(p)
    return path if path.is_absolute() else (root / path).resolve()


def validate_raw(data: Any) -> dict:
    """Validate raw YAML mapping; raise ProfileError on failure."""
    if not isinstance(data, dict):
        raise ProfileError("Profile root must be a mapping", field="<root>")

    unknown_top = [k for k in data if k not in REQUIRED_TOP]
    if unknown_top:
        raise ProfileError(f"Unknown field '{unknown_top[0]}'", field=unknown_top[0])
    for key in REQUIRED_TOP:
        if key not in data:
            raise ProfileError(f"Missing required field '{key}'", field=key)

    _require_keys(data["project"], REQUIRED_PROJECT, "project")
    _require_keys(data["inputs"], REQUIRED_INPUTS, "inputs")
    _require_keys(data["outputs"], REQUIRED_OUTPUTS, "outputs")

    layout = data["layout"]
    if not isinstance(layout, dict):
        raise ProfileError("'layout' must be a mapping", field="layout")
    layout_allowed = set(REQUIRED_LAYOUT) | {"n_plates", "plate_groups"}
    for k in REQUIRED_LAYOUT:
        if k not in layout:
            raise ProfileError(f"Missing required field 'layout.{k}'", field=f"layout.{k}")
    layout_extra = [k for k in layout if k not in layout_allowed]
    if layout_extra:
        raise ProfileError(f"Unknown field 'layout.{layout_extra[0]}'", field=f"layout.{layout_extra[0]}")
    params = data["params"]
    if not isinstance(params, dict):
        raise ProfileError("'params' must be a mapping", field="params")
    for k in params:
        if k not in ALLOWED_PARAM_KEYS:
            raise ProfileError(f"Unknown field 'params.{k}'", field=f"params.{k}")

    if not isinstance(data["limitations"], list):
        raise ProfileError("'limitations' must be a list", field="limitations")
    for i, item in enumerate(data["limitations"]):
        if not isinstance(item, str):
            raise ProfileError(f"'limitations[{i}]' must be a string", field=f"limitations[{i}]")

    if not isinstance(data["project"]["id"], str) or not data["project"]["id"].strip():
        raise ProfileError("'project.id' must be a non-empty string", field="project.id")
    if not isinstance(layout["replicates"], int) or layout["replicates"] < 1:
        raise ProfileError("'layout.replicates' must be a positive int", field="layout.replicates")
    groups = layout.get("plate_groups")
    if groups is not None and (not isinstance(groups, list) or not groups
                               or not all(isinstance(g, str) and g.strip() for g in groups)
                               or len(set(groups)) != len(groups)):
        raise ProfileError("'layout.plate_groups' must be a list of distinct Condition_ID prefixes",
                           field="layout.plate_groups")
    if groups is not None and layout.get("n_plates") is not None:
        raise ProfileError("'layout.n_plates' cannot be combined with 'layout.plate_groups'", field="layout.n_plates")
    if not isinstance(layout["seed"], int):
        raise ProfileError("'layout.seed' must be an int", field="layout.seed")
    if not isinstance(layout["rows_reserved"], list) or not all(
        isinstance(r, str) for r in layout["rows_reserved"]
    ):
        raise ProfileError("'layout.rows_reserved' must be a list of strings", field="layout.rows_reserved")

    return data


def load_profile(path: str | Path, *, root: Path | None = None) -> dict[str, Any]:
    """
    Load YAML profile, validate schema, resolve paths relative to project root.

    Returns a dict with keys: project, inputs, outputs, params, layout, limitations,
    plus `_root` (Path) and `_path` (Path to the YAML file).
    `params` is DEFAULT_PARAMS merged with profile overrides.
    Input/output path fields become absolute Path objects.
    """
    path = Path(path).resolve()
    root = (root or ROOT_DEFAULT).resolve()
    if not path.exists():
        raise ProfileError(f"Profile file not found: {path}", code="input_missing", field="profile")

    with path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    data = validate_raw(raw)
    profile = deepcopy(data)

    params = {**DEFAULT_PARAMS, **profile["params"]}
    # deep-merge water_source if partially overridden
    if "water_source" in profile["params"] and isinstance(profile["params"]["water_source"], dict):
        params["water_source"] = {
            **DEFAULT_PARAMS.get("water_source", {}),
            **profile["params"]["water_source"],
        }
    profile["params"] = params

    for key in REQUIRED_INPUTS:
        profile["inputs"][key] = _resolve(root, profile["inputs"][key])

    out = profile["outputs"]
    for key in REQUIRED_OUTPUTS:
        if key.endswith("_pattern"):
            # keep as string pattern relative to root (may contain {k})
            rel = str(out[key])
            out[key] = rel  # store relative pattern; helpers resolve
        else:
            out[key] = _resolve(root, out[key])

    profile["_root"] = root
    profile["_path"] = path
    return profile


def resolve_pattern(profile: dict, pattern_key: str, k: int) -> Path:
    """Resolve an outputs.*_pattern with {k} against profile root."""
    pattern = profile["outputs"][pattern_key]
    return _resolve(profile["_root"], pattern.format(k=k))


def default_profile_path(root: Path | None = None) -> Path:
    return (root or ROOT_DEFAULT) / "profiles" / "media-opt.yaml"
