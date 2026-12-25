"""Validator and loader for curated Traditional Zi Wei Dou Shu reasoning methods."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.schema import ALLOWED_REASONING_MOVES
from scripts.kb import entries as entries_mod
from scripts.kb.common import ROOT

METHODS_PATH = ROOT / "docs/kb/reasoning/methods.yaml"
REQUIRED_KEYS = {"id", "name", "stage", "reasoning_moves", "instruction", "entry_id", "claim_ids"}
ALLOWED_KEYS = REQUIRED_KEYS


class ReasoningMethodError(RuntimeError):
    """Raised for malformed reasoning method data."""


def load_document(path: Path | str | None = None) -> dict[str, Any]:
    source = Path(path) if path is not None else METHODS_PATH
    if not source.exists():
        raise ReasoningMethodError(f"Reasoning methods file not found: {source}")
    try:
        doc = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise ReasoningMethodError(f"Invalid reasoning methods YAML: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("methods"), list):
        raise ReasoningMethodError("reasoning methods YAML must contain a methods list")
    return doc


def validate_methods(path: Path | str | None = None) -> list[str]:
    try:
        doc = load_document(path)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    errors: list[str] = []
    if doc.get("schema_version") != 1:
        errors.append("reasoning methods: schema_version must be 1")
    catalog, _summary = entries_mod.build_catalog(write=False)
    entries_by_id = {str(e["entry_id"]): e for e in catalog if isinstance(e, dict) and e.get("entry_id")}
    seen: set[str] = set()
    for idx, method in enumerate(doc.get("methods") or []):
        if not isinstance(method, dict):
            errors.append(f"methods[{idx}]: must be mapping")
            continue
        mid = str(method.get("id") or f"methods[{idx}]")
        extra = sorted(set(method) - ALLOWED_KEYS)
        missing = sorted(REQUIRED_KEYS - set(method))
        if extra:
            errors.append(f"{mid}: unknown keys {extra}")
        if missing:
            errors.append(f"{mid}: missing keys {missing}")
        if not str(method.get("id") or "").strip():
            errors.append(f"{mid}: id must be non-empty")
        elif mid in seen:
            errors.append(f"{mid}: duplicate method id")
        seen.add(mid)
        for key in ("name", "stage", "instruction"):
            if not isinstance(method.get(key), str) or not method.get(key, "").strip():
                errors.append(f"{mid}: {key} must be non-empty string")
        moves = method.get("reasoning_moves")
        if not isinstance(moves, list) or not moves or any(not isinstance(m, str) or m not in ALLOWED_REASONING_MOVES for m in moves):
            errors.append(f"{mid}: reasoning_moves must be list of allowed moves")
        entry_id = method.get("entry_id")
        entry = entries_by_id.get(str(entry_id)) if isinstance(entry_id, str) else None
        if entry is None:
            errors.append(f"{mid}: unknown entry_id {entry_id!r}")
        claim_ids = method.get("claim_ids")
        if not isinstance(claim_ids, list) or not claim_ids or any(not isinstance(c, str) or not c for c in claim_ids):
            errors.append(f"{mid}: claim_ids must be non-empty list of strings")
        elif entry is not None:
            valid_claims = {p.get("claim_id") for p in entry.get("passages", [])}
            bad = sorted(c for c in claim_ids if c not in valid_claims)
            if bad:
                errors.append(f"{mid}: claim_ids not in entry passages: {bad}")
    if not doc.get("methods"):
        errors.append("reasoning methods: methods must be non-empty")
    return errors


def load_methods(path: Path | str | None = None) -> list[dict[str, Any]]:
    errors = validate_methods(path)
    if errors:
        raise ReasoningMethodError("invalid reasoning methods: " + "; ".join(errors[:5]))
    doc = load_document(path)
    out: list[dict[str, Any]] = []
    for method in doc["methods"]:
        claim_ids = list(method["claim_ids"])
        entry_id = str(method["entry_id"])
        citations = [f"[{entry_id}/{cid}]" for cid in claim_ids]
        out.append({
            "method_id": method["id"],
            "name": method["name"],
            "stage": method["stage"],
            "reasoning_moves": list(method["reasoning_moves"]),
            "instruction": method["instruction"],
            "entry_id": entry_id,
            "claim_ids": claim_ids,
            "citations": citations,
        })
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate traditional reasoning methods playbook")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--path", default=None)
    args = parser.parse_args(argv)
    if args.command == "validate":
        errors = validate_methods(args.path)
        if errors:
            print(f"reasoning methods invalid: {len(errors)} error(s)", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print("reasoning methods valid")
        return 0
    try:
        methods = load_methods(args.path)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "method_count": len(methods),
        "method_ids": [m["method_id"] for m in methods],
        "reasoning_moves": sorted({mv for m in methods for mv in m["reasoning_moves"]}),
        "stages": sorted({m["stage"] for m in methods}),
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
