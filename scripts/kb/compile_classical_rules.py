"""Deterministic compiler for clean-room classical and method draft rules.

Builds:
- ``docs/kb/rules/inference/classical_rules.yaml`` from QUANSHU clauses carrying
  executable ``condition_expr`` values, with exact source anchors and clause IDs;
- ``docs/kb/rules/inference/method_rules.yaml`` from the project-authored METHOD
  import notes, linking draft procedure-style rules to METHOD assertions/entries.

All generated rules stay ``review_status: draft``. No third-party text is copied.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_MODALITIES,
    ALLOWED_REASONING_MOVES,
    collect_predicates,
    validate_condition,
)
from scripts.kb import clauses as clauses_mod
from scripts.kb.common import normalize_text

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "docs/kb/rules/inference"
SOURCES_PATH = RULES_DIR / "sources.yaml"
MANIFEST_PATH = RULES_DIR / "manifest.yaml"
METHOD_IMPORT_PATH = ROOT / "docs/kb/method_import.json"
CLASSICAL_RULES_PATH = RULES_DIR / "classical_rules.yaml"
METHOD_RULES_PATH = RULES_DIR / "method_rules.yaml"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _write_yaml(path: Path, data: Any) -> None:
    path.write_text(
        yaml.safe_dump(
            data,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=1000,
        ),
        encoding="utf-8",
    )


def _ruleset_version() -> str:
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8")) or {}
    return str(manifest.get("ruleset_version") or "0.1.0")


def _source_lines(work: str, sources: dict[str, Any]) -> list[str]:
    meta = sources.get(work)
    if not isinstance(meta, dict) or not meta.get("file"):
        return []
    path = ROOT / str(meta["file"])
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def _validate_source_anchor(
    work: str,
    quote: str,
    line_start: int,
    line_end: int,
    lines: list[str],
) -> list[str]:
    errors: list[str] = []
    if not isinstance(quote, str) or not quote.strip():
        return [f"{work}: source quote missing"]
    if not (isinstance(line_start, int) and isinstance(line_end, int) and 1 <= line_start <= line_end <= len(lines)):
        return [f"{work}: source line range out of bounds {line_start}-{line_end} (lines={len(lines)})"]
    expected = normalize_text("".join(lines[line_start - 1 : line_end]))
    if normalize_text(quote) not in expected:
        errors.append(f"{work}: quote not found in lines {line_start}-{line_end}")
    return errors


def _classical_moves(clause: dict[str, Any]) -> list[str]:
    subject = clause.get("subject") if isinstance(clause.get("subject"), dict) else {}
    layers = [str(x) for x in (subject.get("layer_scope") or [])]
    moves = {"立極"}
    if subject.get("sihua"):
        moves.add("四化疊加")
    if any(layer in {"big_limit", "annual", "monthly", "daily", "hourly"} for layer in layers):
        moves.add("層級交叉")
        moves.add("應期觸發")
    if "pan_variant" in layers:
        moves.add("對比排除")
    return sorted(m for m in moves if m in ALLOWED_REASONING_MOVES)


def build_classical_rules(clauses: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    records = list(clauses) if clauses is not None else clauses_mod.load_clauses()
    sources = (yaml.safe_load(SOURCES_PATH.read_text(encoding="utf-8")) or {}).get("sources") or {}
    lines = _source_lines("QUANSHU", sources)
    rules: list[dict[str, Any]] = []
    for clause in sorted(records, key=lambda c: str(c.get("clause_id") or "")):
        condition = clause.get("condition_expr")
        if condition is None:
            continue
        subject = clause.get("subject") if isinstance(clause.get("subject"), dict) else {}
        layers = [str(x) for x in (subject.get("layer_scope") or [])]
        clause_id = str(clause.get("clause_id") or "")
        rule_id = "CLS-RULE-" + clause_id.removeprefix("CL-")
        source = {
            "work": "QUANSHU",
            "line_start": clause.get("line_start"),
            "line_end": clause.get("line_end"),
            "quote": clause.get("quote"),
            "clause_id": clause_id,
            "source_url": clause.get("source_url"),
            "source_revision": clause.get("source_revision"),
        }
        polarity = str(clause.get("polarity") or "neutral")
        section_id = str(clause.get("section_id") or "")
        rules.append({
            "rule_id": rule_id,
            "description": (
                f"古典條件規則 {clause_id}（QUANSHU/{section_id}）：只作 draft 原文條件檢索與"
                "假設提示，須合看全盤、時間層與反證，不作固定斷語。"
            ),
            "topic": "pan_variant" if "pan_variant" in layers else "core_inference",
            "rule_kind": "inference",
            "layer_scope": layers,
            "reasoning_moves": _classical_moves(clause),
            "modality": clause.get("modality") if clause.get("modality") in ALLOWED_MODALITIES else "原則",
            "condition": copy.deepcopy(condition),
            "conclusion": {
                "summary": (
                    f"古典原文 clause {clause_id} 的條件性提示（polarity={polarity}）；"
                    "只作研究與條件檢索，原文語義待覆核，不作固定斷語或預測。"
                ),
                "tags": sorted({*(clause.get("outcome_tags") or []), "classical_clause_rule", "draft"}),
            },
            "source": [source],
            "review_status": "draft",
        })
    return rules


def _method_maps(req: dict[str, Any]) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    line_by_claim: dict[str, int] = {}
    line_no = 0
    for section in req.get("sections") or []:
        sid = str(section.get("section_id") or "")
        for offset, _line in enumerate(section.get("lines") or [], 1):
            line_no += 1
            line_by_claim[f"METHOD-{sid}-{offset:04d}"] = line_no
    entries = {
        str(e.get("entry_id")): e
        for e in (req.get("entries") or [])
        if isinstance(e, dict) and e.get("entry_id")
    }
    return line_by_claim, entries


def build_method_rules(method_import: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    req = (
        copy.deepcopy(method_import)
        if method_import is not None
        else (json.loads(METHOD_IMPORT_PATH.read_text(encoding="utf-8")) if METHOD_IMPORT_PATH.exists() else {})
    )
    line_by_claim, entries = _method_maps(req)
    rules: list[dict[str, Any]] = []
    for assertion in sorted(req.get("assertions") or [], key=lambda a: str(a.get("assertion_id") or "")):
        if not isinstance(assertion, dict):
            continue
        assertion_id = str(assertion.get("assertion_id") or "")
        entry = entries.get(str(assertion.get("entry_id") or ""), {})
        claim_ids = [str(c) for c in (assertion.get("claim_ids") or [])]
        if not claim_ids or claim_ids[0] not in line_by_claim:
            raise ValueError(f"{assertion_id}: cannot resolve METHOD source line")
        line_start = line_by_claim[claim_ids[0]]
        layers = [str(x) for x in (assertion.get("layer_scope") or [])]
        rule_id = "METHOD-RULE-" + assertion_id.removeprefix("METHOD-AS-")
        rules.append({
            "rule_id": rule_id,
            "description": (
                f"方法流程提示 {assertion_id}（{entry.get('section_id', '')}）：{entry.get('title', 'method note')}；"
                "只作 draft 流程檢查，不作固定預測。"
            ),
            "topic": "pan_variant" if "pan_variant" in layers else "core_inference",
            "rule_kind": "procedure",
            "layer_scope": layers,
            "reasoning_moves": list(entry.get("reasoning_moves") or ["立極"]),
            "modality": assertion.get("modality") if assertion.get("modality") in ALLOWED_MODALITIES else "原則",
            "condition": copy.deepcopy(assertion.get("conditions")),
            "conclusion": {
                "summary": str((assertion.get("outcome") or {}).get("summary") or ""),
                "tags": sorted({*((assertion.get("outcome") or {}).get("tags") or []), "method_rule", "draft"}),
            },
            "source": [{
                "work": "METHOD",
                "line_start": line_start,
                "line_end": line_start,
                "quote": assertion.get("quote"),
                "assertion_id": assertion_id,
            }],
            "knowledge_refs": [{
                "assertion_id": assertion_id,
                "entry_id": assertion.get("entry_id"),
                "claim_ids": claim_ids,
            }],
            "review_status": "draft",
        })
    return rules


def validate_generated_rules(
    classical_rules: list[dict[str, Any]],
    method_rules: list[dict[str, Any]],
    *,
    clauses: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    sources = (yaml.safe_load(SOURCES_PATH.read_text(encoding="utf-8")) or {}).get("sources") or {}
    source_lines = {
        "QUANSHU": _source_lines("QUANSHU", sources),
        "METHOD": _source_lines("METHOD", sources),
    }
    clause_map = {
        str(c.get("clause_id")): c
        for c in (clauses if clauses is not None else clauses_mod.load_clauses())
    }
    seen: set[str] = set()
    for rule in list(classical_rules) + list(method_rules):
        rid = str(rule.get("rule_id") or "rule")
        if rid in seen:
            errors.append(f"{rid}: duplicate generated rule_id")
        seen.add(rid)
        layers = rule.get("layer_scope")
        if not isinstance(layers, list) or not layers or any(x not in ALLOWED_LAYER_SCOPES for x in layers):
            errors.append(f"{rid}: invalid layer_scope {layers!r}")
        modality = rule.get("modality")
        if modality not in ALLOWED_MODALITIES:
            errors.append(f"{rid}: invalid modality {modality!r}")
        for pred_err in validate_condition(rule.get("condition")):
            errors.append(f"{rid}: condition {pred_err}")
        if not collect_predicates(rule.get("condition")):
            errors.append(f"{rid}: condition has no predicates")
        moves = rule.get("reasoning_moves")
        if not isinstance(moves, list) or not moves or any(m not in ALLOWED_REASONING_MOVES for m in moves):
            errors.append(f"{rid}: invalid reasoning_moves {moves!r}")
        source = rule.get("source") or []
        if len(source) != 1 or not isinstance(source[0], dict):
            errors.append(f"{rid}: expected one source anchor")
            continue
        anchor = source[0]
        work = str(anchor.get("work") or "")
        if work not in source_lines:
            errors.append(f"{rid}: source work {work!r} not registered")
            continue
        errors.extend(
            f"{rid}: {err}"
            for err in _validate_source_anchor(
                work,
                str(anchor.get("quote") or ""),
                anchor.get("line_start"),
                anchor.get("line_end"),
                source_lines[work],
            )
        )
        if work == "QUANSHU":
            clause_id = str(anchor.get("clause_id") or "")
            clause = clause_map.get(clause_id)
            if clause is None:
                errors.append(f"{rid}: unknown source clause_id {clause_id!r}")
            elif clause.get("condition_expr") is None:
                errors.append(f"{rid}: source clause {clause_id} has no executable condition_expr")
            elif _canonical_json(clause.get("condition_expr")) != _canonical_json(rule.get("condition")):
                errors.append(f"{rid}: condition differs from source clause {clause_id}")
        if rule.get("rule_kind") == "procedure" and not rule.get("knowledge_refs"):
            errors.append(f"{rid}: procedure rule requires knowledge_refs")
        if rule.get("review_status") != "draft":
            errors.append(f"{rid}: generated rules must remain draft")
    return errors


def build_documents() -> tuple[dict[str, Any], dict[str, Any]]:
    version = _ruleset_version()
    classical = build_classical_rules()
    method = build_method_rules()
    classical_doc = {
        "schema_version": 2,
        "ruleset_version": version,
        "rules": classical,
    }
    method_doc = {
        "schema_version": 2,
        "ruleset_version": version,
        "rules": method,
    }
    return classical_doc, method_doc


def write_documents() -> dict[str, Any]:
    clauses = clauses_mod.load_clauses()
    clause_errors = clauses_mod.validate_clauses(clauses)
    if clause_errors:
        raise ValueError("clause validation failed: " + "; ".join(clause_errors[:5]))
    classical_doc, method_doc = build_documents()
    errors = validate_generated_rules(classical_doc["rules"], method_doc["rules"], clauses=clauses)
    if errors:
        raise ValueError("generated rule validation failed: " + "; ".join(errors[:8]))
    _write_yaml(CLASSICAL_RULES_PATH, classical_doc)
    _write_yaml(METHOD_RULES_PATH, method_doc)
    return {
        "classical_rules": len(classical_doc["rules"]),
        "method_rules": len(method_doc["rules"]),
        "ruleset_version": _ruleset_version(),
    }


def check_documents() -> list[str]:
    classical_doc, method_doc = build_documents()
    errors = validate_generated_rules(classical_doc["rules"], method_doc["rules"])
    for path, doc, label in (
        (CLASSICAL_RULES_PATH, classical_doc, "classical_rules.yaml"),
        (METHOD_RULES_PATH, method_doc, "method_rules.yaml"),
    ):
        if not path.exists():
            errors.append(f"{label} missing: {path}")
            continue
        try:
            actual = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label} unreadable: {exc}")
            continue
        if actual != doc:
            errors.append(f"{label} is out of date; run scripts.kb.compile_classical_rules --write")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile draft classical/method rules")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.write:
            summary = write_documents()
            print("derived rules written: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        errors = check_documents()
        if errors:
            print(f"derived rules invalid: {len(errors)} error(s)", file=sys.stderr)
            for err in errors[:30]:
                print(f"  - {err}", file=sys.stderr)
            return 1
        classical_doc, method_doc = build_documents()
        print(json.dumps({
            "classical_rules": len(classical_doc["rules"]),
            "method_rules": len(method_doc["rules"]),
            "ruleset_version": _ruleset_version(),
        }, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
