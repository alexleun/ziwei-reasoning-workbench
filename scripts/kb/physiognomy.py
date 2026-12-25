"""Controlled observation vocabulary and input validation for physiognomy."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs/kb/physiognomy/observations.yaml"


@lru_cache(maxsize=1)
def load_observation_schema() -> dict[str, Any]:
    doc = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict) or not isinstance(doc.get("fields"), dict):
        raise ValueError("observation schema must contain fields mapping")
    return doc


def validate_observations(observations: Any) -> list[str]:
    errors: list[str] = []
    if observations is None:
        return []
    if not isinstance(observations, dict):
        return ["observations must be a mapping"]
    schema = load_observation_schema()
    fields = schema.get("fields") or {}
    for field, value in observations.items():
        if field not in fields:
            errors.append(f"observations: unknown field {field!r}")
            continue
        spec = fields[field] if isinstance(fields[field], dict) else {}
        allowed = set(str(v) for v in (spec.get("values") or []))
        values = value if isinstance(value, list) else [value]
        if not values or any(not isinstance(v, str) or not v.strip() for v in values):
            errors.append(f"observations.{field}: must be non-empty string or list of strings")
            continue
        bad = sorted(str(v) for v in values if str(v) not in allowed)
        if bad:
            errors.append(f"observations.{field}: value not in controlled vocabulary {bad}")


    return errors
