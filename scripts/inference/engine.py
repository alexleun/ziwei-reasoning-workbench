"""Deterministic executable inference-rule evaluator and CLI."""
from __future__ import annotations

import copy
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from scripts.inference.facts import (
    FactProvider,
    FactResult,
    FactError,
    get_fact_providers,
    resolve_fact,
)
from scripts.inference.ruleset import (
    InferenceRuleError,
    InferenceRuleset,
    load_ruleset,
    validate_ruleset,
)
from scripts.inference.schema import (
    collect_predicates,
    fact_domain,
)


class InferenceEvaluationError(RuntimeError):
    """Raised for invalid chart input or evaluation failures."""


def _validate_chart(chart: Any) -> dict[str, Any]:
    if not isinstance(chart, dict):
        raise InferenceEvaluationError("Invalid chart: expected JSON object")
    palaces = chart.get("palaces")
    if not isinstance(palaces, list) or not palaces:
        raise InferenceEvaluationError("Invalid chart: missing non-empty palaces list")
    return chart


def _contains(actual: Any, expected: Any) -> bool:
    if isinstance(actual, str):
        return isinstance(expected, str) and expected in actual
    if isinstance(actual, list):
        return expected in actual
    if isinstance(actual, dict):
        return expected in actual
    return False


def _is_empty(actual: Any) -> bool:
    if isinstance(actual, (list, dict, str)):
        return len(actual) == 0
    return actual is None


def _apply_op(op: str, actual: Any, expected: Any = None) -> bool | None:
    if op == "equals":
        return actual == expected
    if op == "not_equals":
        return actual != expected
    if op == "contains":
        return _contains(actual, expected)
    if op == "not_contains":
        return not _contains(actual, expected)
    if op == "in":
        if isinstance(expected, (list, tuple, set)):
            return actual in expected
        if isinstance(expected, str) and isinstance(actual, str):
            return actual in expected
        return False
    if op == "not_in":
        if isinstance(expected, (list, tuple, set)):
            return actual not in expected
        if isinstance(expected, str) and isinstance(actual, str):
            return actual not in expected
        return True
    if op == "is_empty":
        return _is_empty(actual)
    if op == "not_empty":
        return not _is_empty(actual)
    if op == "exists":
        return actual is not None
    if op == "not_exists":
        return actual is None
    if op == "gte":
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return actual >= expected
    if op == "lte":
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return actual <= expected
    raise InferenceEvaluationError(f"Unsupported inference op: {op!r}")


def _status_from_truth(truth: bool | None) -> str:
    if truth is True:
        return "matched"
    if truth is False:
        return "unmatched"
    return "unknown"


def _evaluate_condition(
    condition: dict[str, Any],
    chart: dict[str, Any],
    scope: str,
    providers: dict[str, FactProvider],
) -> tuple[bool | None, list[dict[str, Any]]]:
    def eval_node(node: dict[str, Any], path: str) -> tuple[bool | None, list[dict[str, Any]]]:
        if "all" in node or "any" in node:
            op = "all" if "all" in node else "any"
            items = node.get(op) or []
            truths: list[bool | None] = []
            evidence: list[dict[str, Any]] = []
            for idx, item in enumerate(items):
                child_path = f"{path}.{op}[{idx}]".lstrip(".")
                truth, child_evidence = eval_node(item, child_path)
                truths.append(truth)
                evidence.extend(child_evidence)
            if op == "all":
                if any(t is False for t in truths):
                    return False, evidence
                if any(t is None for t in truths):
                    return None, evidence
                return True, evidence
            if any(t is True for t in truths):
                return True, evidence
            if any(t is None for t in truths):
                return None, evidence
            return False, evidence
        if "not" in node:
            truth, evidence = eval_node(node["not"], f"{path}.not".lstrip("."))
            if truth is None:
                return None, evidence
            return (not truth), evidence

        fact = node.get("fact")
        op = node.get("op")
        expected = node.get("value")
        result: FactResult = resolve_fact(chart, fact, scope, providers=providers)
        borrowed = list(result.borrowed_from)
        reason: str | None = None
        if not result.available:
            truth: bool | None = None
            reason = result.reason or "missing_fact_provider"
        elif not result.found:
            actual = None
            if op == "exists":
                truth = False
            elif op == "not_exists":
                truth = True
            else:
                truth = None
            reason = result.reason or f"missing_fact: {fact}"
        else:
            actual = result.value
            truth = _apply_op(op, actual, expected)
            reason = None if truth is not None else "unknown_op_result"
        evidence_item = {
            "predicate_path": path,
            "fact": fact,
            "op": op,
            "expected": expected,
            "actual": actual if result.found else None,
            "status": _status_from_truth(truth),
            "borrowed_from": borrowed,
            "reason": reason,
        }
        if not result.available:
            evidence_item["reason"] = result.reason or "missing_fact_provider"
        return truth, [evidence_item]

    return eval_node(condition, "")


def _required_domains(rule: dict[str, Any]) -> set[str]:
    domains: set[str] = set()
    for predicate in collect_predicates(rule.get("condition")):
        domain = fact_domain(predicate.get("fact"))
        if domain:
            domains.add(domain)
    if rule.get("topic") == "physiognomy":
        domains.add("observation")
    return domains


@lru_cache(maxsize=2)
def _knowledge_catalogs_for_key(_key: tuple[str, int, int]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    from scripts.kb import index as index_mod

    entries = index_mod.load_entries_catalog()
    assertions = index_mod.load_assertions_catalog()
    return (
        {str(a["assertion_id"]): a for a in assertions if isinstance(a, dict) and a.get("assertion_id")},
        {str(e["entry_id"]): e for e in entries if isinstance(e, dict) and e.get("entry_id")},
    )


@lru_cache(maxsize=1)
def _knowledge_catalogs() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    from scripts.kb import index as index_mod

    try:
        key = index_mod.index_cache_key()
    except Exception:  # noqa: BLE001
        return {}, {}
    return _knowledge_catalogs_for_key(key)


def _resolve_knowledge_refs(rule: dict[str, Any]) -> list[dict[str, Any]]:
    refs = rule.get("knowledge_refs") or []
    if not isinstance(refs, list) or not refs:
        return []
    assertions, entries = _knowledge_catalogs()
    if not assertions or not entries:
        raise InferenceEvaluationError(
            "Knowledge assertion/entry catalogue unavailable for knowledge_refs resolution"
        )
    resolved: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, dict):
            raise InferenceEvaluationError(f"Invalid knowledge_ref in rule {rule.get('rule_id')}")
        aid = ref.get("assertion_id")
        eid = ref.get("entry_id")
        assertion = assertions.get(str(aid))
        entry = entries.get(str(eid))
        if assertion is None:
            raise InferenceEvaluationError(
                f"Rule {rule.get('rule_id')} knowledge_ref assertion not found: {aid}"
            )
        if entry is None:
            raise InferenceEvaluationError(
                f"Rule {rule.get('rule_id')} knowledge_ref entry not found: {eid}"
            )
        claim_ids = ref.get("claim_ids") or assertion.get("claim_ids") or []
        claim_set = set(claim_ids) if isinstance(claim_ids, list) else set()
        passages = [
            copy.deepcopy(p)
            for p in (entry.get("passages") or [])
            if isinstance(p, dict) and p.get("claim_id") in claim_set
        ]
        resolved.append({
            "assertion_id": aid,
            "entry_id": eid,
            "entry_title": entry.get("title"),
            "entry_domain": entry.get("domain"),
            "work": entry.get("work"),
            "section_id": entry.get("section_id"),
            "claim_ids": list(claim_ids),
            "passages": passages,
            "provenance": copy.deepcopy(entry.get("provenance")),
            "outcome": copy.deepcopy(assertion.get("outcome")),
            "modality": assertion.get("modality"),
            "review_status": assertion.get("review_status"),
        })
    return resolved


def _scope_available(chart: dict[str, Any], scope: str) -> bool:
    if scope in {"natal", "pan_variant"}:
        return True
    layers = chart.get("layers")
    return isinstance(layers, dict) and isinstance(layers.get(scope), dict)


def evaluate_rules(
    chart: dict[str, Any],
    ruleset: InferenceRuleset,
    *,
    include_draft: bool = False,
    providers: dict[str, FactProvider] | None = None,
) -> dict[str, Any]:
    chart = _validate_chart(chart)
    if not isinstance(ruleset, InferenceRuleset):
        raise InferenceEvaluationError("ruleset must be an InferenceRuleset")
    provider_map = providers if providers is not None else get_fact_providers()
    results: list[dict[str, Any]] = []
    skipped_draft = 0
    for rule in ruleset.rules:
        if not isinstance(rule, dict):
            continue
        review = rule.get("review_status")
        if review == "draft" and not include_draft:
            skipped_draft += 1
            continue
        layer_scopes = rule.get("layer_scope") or []
        required_domains = _required_domains(rule)
        knowledge_refs = copy.deepcopy(rule.get("knowledge_refs") or [])
        resolved_knowledge_refs = _resolve_knowledge_refs(rule)
        for scope in layer_scopes:
            base_result: dict[str, Any] = {
                "rule_id": rule.get("rule_id"),
                "description": rule.get("description"),
                "topic": rule.get("topic"),
                "scope": scope,
                "review_status": review,
                "rule_kind": rule.get("rule_kind", "inference"),
                "modality": rule.get("modality"),
                "reasoning_moves": list(rule.get("reasoning_moves") or []),
                "conclusion": copy.deepcopy(rule.get("conclusion")),
                "source": copy.deepcopy(rule.get("source")),
                "knowledge_refs": copy.deepcopy(knowledge_refs),
                "resolved_knowledge_refs": copy.deepcopy(resolved_knowledge_refs),
            }
            if rule.get("rule_kind", "inference") == "procedure":
                base_result.update(
                    {
                        "status": "not_applicable",
                        "reason": "procedure_rule_not_inferred",
                        "evidence": [],
                    }
                )
                results.append(base_result)
                continue
            if not _scope_available(chart, scope):
                base_result.update(
                    {
                        "status": "not_applicable",
                        "reason": f"layer_not_available: {scope}",
                        "evidence": [],
                    }
                )
                results.append(base_result)
                continue
            missing_domains = sorted(d for d in required_domains if d not in provider_map)
            if missing_domains:
                base_result.update(
                    {
                        "status": "unsupported",
                        "reason": "missing_fact_provider: " + ",".join(missing_domains),
                        "evidence": [],
                    }
                )
                results.append(base_result)
                continue
            condition = rule.get("condition")
            if not isinstance(condition, dict):
                raise InferenceEvaluationError(
                    f"Rule {rule.get('rule_id')} has invalid condition mapping"
                )
            truth, evidence = _evaluate_condition(condition, chart, scope, provider_map)
            evidence_unsupported = any(
                item.get("status") == "unsupported" for item in evidence
            )
            if evidence_unsupported:
                base_result.update(
                    {
                        "status": "unsupported",
                        "reason": "missing_fact_provider",
                        "evidence": evidence,
                    }
                )
                results.append(base_result)
                continue
            status = _status_from_truth(truth)
            reason = "insufficient_facts" if status == "unknown" else None
            base_result.update(
                {
                    "status": status,
                    "reason": reason,
                    "evidence": evidence,
                }
            )
            results.append(base_result)
    results.sort(key=lambda r: (str(r.get("rule_id", "")), str(r.get("scope", ""))))
    status_counts = Counter(r["status"] for r in results)
    summary = {
        "total_results": len(results),
        "status_counts": {
            key: int(status_counts.get(key, 0))
            for key in ("matched", "unmatched", "unknown", "not_applicable", "unsupported")
        },
        "skipped_draft_rule_count": skipped_draft,
    }
    return {
        "ruleset_version": ruleset.manifest.get("ruleset_version", "unknown"),
        "include_draft": bool(include_draft),
        "results": results,
        "summary": summary,
    }


def _load_chart_file(path: str) -> dict[str, Any]:
    import sys

    if path == "-":
        raw = sys.stdin.read()
    else:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InferenceEvaluationError(f"Invalid chart JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise InferenceEvaluationError("Invalid chart JSON: expected object")
    return data


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Evaluate executable inference rules on a chart JSON")
    parser.add_argument("command", choices=["evaluate"], nargs="?", default="evaluate")
    parser.add_argument("--chart-file", required=True, help="Path to zwds.chart JSON output, or - for stdin")
    parser.add_argument("--ruleset", default=None, help="Inference ruleset directory")
    parser.add_argument("--include-draft", action="store_true", help="Include draft rules in evaluation")
    args = parser.parse_args(argv)
    try:
        ruleset = load_ruleset(args.ruleset)
        errors = validate_ruleset(ruleset)
        if errors:
            raise InferenceRuleError("ruleset validation failed: " + "; ".join(errors[:3]))
        chart = _load_chart_file(args.chart_file)
        result = evaluate_rules(chart, ruleset, include_draft=args.include_draft)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
