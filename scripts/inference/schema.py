"""Controlled vocabularies and executable-condition validation for inference rules."""
from __future__ import annotations

from typing import Any

ALLOWED_LAYER_SCOPES = {
    "natal",
    "big_limit",
    "annual",
    "monthly",
    "daily",
    "hourly",
    "pan_variant",
}
ALLOWED_REVIEW_STATUSES = {"draft", "reviewed", "deprecated"}
ALLOWED_RULE_KINDS = {"inference", "procedure"}
ALLOWED_TOPICS = {"core_inference", "pan_variant", "physiognomy"}
ALLOWED_MODALITIES = {"原則", "主", "多主", "可能", "恐", "防", "宜", "忌", "未必"}
ALLOWED_REASONING_MOVES = {
    "立極",
    "借星安宮",
    "同度",
    "會照",
    "相夾",
    "對沖",
    "三方四正",
    "四化疊加",
    "層級交叉",
    "應期觸發",
    "對比排除",
    "單星對星",
    "取象語境",
    "校盤驗證",
}
ALLOWED_OPS = {
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "in",
    "not_in",
    "is_empty",
    "not_empty",
    "exists",
    "not_exists",
    "gte",
    "lte",
}
FACT_PREFIX_DOMAINS = {
    "palace": "chart",
    "layer": "chart",
    "context": "chart",
    "sihua": "chart",
    "pan": "chart",
    "observation": "observation",
}
REQUIRED_SEED_LAYER_SCOPES = {
    "big_limit",
    "annual",
    "monthly",
    "daily",
    "hourly",
    "pan_variant",
}
REQUIRED_RULE_FIELDS = (
    "rule_id",
    "description",
    "layer_scope",
    "condition",
    "conclusion",
    "source",
    "review_status",
    "topic",
    "reasoning_moves",
    "modality",
)


def fact_domain(fact_path: Any) -> str | None:
    if not isinstance(fact_path, str) or "." not in fact_path:
        return None
    prefix, rest = fact_path.split(".", 1)
    if not rest or not prefix:
        return None
    return FACT_PREFIX_DOMAINS.get(prefix)


def is_known_fact_path_shape(fact_path: Any) -> bool:
    return fact_domain(fact_path) is not None


def collect_predicates(condition: Any) -> list[dict[str, Any]]:
    """Return all leaf predicate mappings in a condition tree, in evaluation order."""
    if not isinstance(condition, dict):
        return []
    if "all" in condition or "any" in condition:
        out: list[dict[str, Any]] = []
        for key in ("all", "any"):
            if key in condition and isinstance(condition[key], list):
                for item in condition[key]:
                    out.extend(collect_predicates(item))
        return out
    if "not" in condition:
        return collect_predicates(condition["not"])
    if "fact" in condition or "op" in condition or "value" in condition:
        return [condition]
    return []


def condition_fact_domains(condition: Any) -> set[str]:
    domains: set[str] = set()
    for predicate in collect_predicates(condition):
        domain = fact_domain(predicate.get("fact"))
        if domain:
            domains.add(domain)
    return domains


def _validate_predicate(node: dict[str, Any], path: str) -> list[str]:
    errors: list[str] = []
    allowed_keys = {"fact", "op", "value"}
    extra = set(node) - allowed_keys
    if extra:
        errors.append(f"{path}: unexpected predicate keys {sorted(extra)}")
    for key in ("fact", "op"):
        if key not in node or not isinstance(node[key], str) or not node[key].strip():
            errors.append(f"{path}: predicate requires non-empty {key}")
    if "value" not in node:
        errors.append(f"{path}: predicate requires value key")
    fact = node.get("fact")
    if isinstance(fact, str) and fact.strip():
        if fact_domain(fact) is None:
            prefix = fact.split(".", 1)[0] if "." in fact else fact
            errors.append(f"{path}: unknown fact domain {prefix!r} in {fact!r}")
    op = node.get("op")
    if isinstance(op, str) and op.strip() and op not in ALLOWED_OPS:
        errors.append(f"{path}: invalid op {op!r}")
    if isinstance(op, str) and op in {"in", "not_in"}:
        if "value" in node and not isinstance(node.get("value"), list):
            errors.append(f"{path}: op {op!r} requires a list value")
    if isinstance(op, str) and op in {"contains", "not_contains"}:
        value = node.get("value")
        if "value" in node and isinstance(value, (list, dict)):
            errors.append(f"{path}: op {op!r} requires a scalar value")
    if isinstance(op, str) and op in {"gte", "lte"}:
        value = node.get("value")
        if "value" in node and (not isinstance(value, (int, float)) or isinstance(value, bool)):
            errors.append(f"{path}: op {op!r} requires a numeric value")
    if isinstance(op, str) and op in {"exists", "not_exists", "is_empty", "not_empty"}:
        if "value" in node and node.get("value") is not None:
            errors.append(f"{path}: op {op!r} requires value: null")
    return errors


def _validate_node(node: Any, path: str, *, top: bool = False) -> list[str]:
    if not isinstance(node, dict) or not node:
        return [f"{path}: must be a non-empty mapping"]
    operators = [key for key in ("all", "any", "not") if key in node]
    if operators:
        errors: list[str] = []
        if len(operators) != 1:
            errors.append(f"{path}: condition must have exactly one operator")
            return errors
        op = operators[0]
        if set(node) != {op}:
            errors.append(f"{path}: unexpected keys beside {op!r}: {sorted(set(node) - {op})}")
        value = node.get(op)
        if op in {"all", "any"}:
            if not isinstance(value, list) or not value:
                errors.append(f"{path}.{op}: must be a non-empty list")
            else:
                for idx, item in enumerate(value):
                    errors.extend(_validate_node(item, f"{path}.{op}[{idx}]"))
        else:
            errors.extend(_validate_node(value, f"{path}.not"))
        return errors
    if top:
        return [f"{path}: top-level condition must use all/any/not operator"]
    return _validate_predicate(node, path)


def validate_condition(condition: Any) -> list[str]:
    return _validate_node(condition, "condition", top=True)


def validate_rule_metadata(rule: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    topic = rule.get("topic")
    if topic not in ALLOWED_TOPICS:
        errors.append(f"invalid topic {topic!r}")
    moves = rule.get("reasoning_moves")
    if not isinstance(moves, list) or not moves:
        errors.append("reasoning_moves must be a non-empty list")
    else:
        if len(moves) != len(set(str(m) for m in moves)):
            errors.append("reasoning_moves contains duplicates")
        for move in moves:
            if move not in ALLOWED_REASONING_MOVES:
                errors.append(f"invalid reasoning_move {move!r}")
    modality = rule.get("modality")
    if modality not in ALLOWED_MODALITIES:
        errors.append(f"invalid modality {modality!r}")
    kind = rule.get("rule_kind", "inference")
    if kind not in ALLOWED_RULE_KINDS:
        errors.append(f"invalid rule_kind {kind!r}")
    return errors


def is_vacuous_condition(condition: Any) -> bool:
    predicates = collect_predicates(condition)
    if not predicates:
        return True
    for pred in predicates:
        if not isinstance(pred, dict):
            continue
        fact = pred.get("fact")
        if fact == "context.layer":
            continue
        if fact == "pan.type" and pred.get("op") in {"equals", "in"}:
            val = pred.get("value")
            vals = val if isinstance(val, list) else [val]
            if {"heaven", "earth", "human"} <= {str(v) for v in vals}:
                continue
        return False
    return True


def validate_condition_topics(rule: dict[str, Any]) -> list[str]:
    """Validate topic/fact-domain relationship for a rule."""
    errors: list[str] = []
    topic = rule.get("topic")
    domains = condition_fact_domains(rule.get("condition"))
    if topic == "physiognomy":
        if "observation" not in domains:
            errors.append("physiognomy rules must use observation.* predicates")
        if domains - {"observation", "chart"}:
            errors.append("physiognomy rules cannot use non-chart/observation fact domains")
        rid = rule.get("rule_id")
        if not isinstance(rid, str) or not rid.startswith("PHY-"):
            errors.append("physiognomy rule_id must use reserved PHY- prefix")
    else:
        if "observation" in domains:
            errors.append(
                "observation.* predicates are reserved for topic physiognomy"
            )
        if isinstance(rule.get("rule_id"), str) and rule["rule_id"].startswith("PHY-"):
            errors.append("PHY- rule_id prefix is reserved for topic physiognomy")
    return errors
