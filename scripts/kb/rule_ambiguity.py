"""Deterministic ambiguity classification for draft inference rules.

Broad QUANSHU claim-level rules are intentionally a breadth layer: many carry only
section/layer context or a generic ``palace.{palace}.stars not_empty`` condition.
This module attaches explicit, machine-readable disambiguation metadata so callers
can distinguish generic breadth clues from more specific rules and can prefer
refined/assertion/METHOD rules before citing a broad rule.
"""
from __future__ import annotations

import copy
from typing import Any

from scripts.inference.schema import collect_predicates, is_vacuous_condition

AMBIGUITY_LEVELS = ("none", "low", "medium", "high")
AMBIGUOUS_LEVELS = {"medium", "high"}
INFERENCE_ELIGIBILITY_BY_LEVEL = {
    "none": "structured_candidate",
    "low": "structured_broad_candidate",
    "medium": "requires_explicit_review",
    "high": "background_only",
}


def is_broad_rule(rule: dict[str, Any]) -> bool:
    if not isinstance(rule, dict):
        return False
    conclusion = rule.get("conclusion") if isinstance(rule.get("conclusion"), dict) else {}
    tags = conclusion.get("tags") if isinstance(conclusion.get("tags"), list) else []
    return (
        "broad_source_rule" in {str(t) for t in tags}
        or str(rule.get("rule_id") or "").startswith("QUANSHU-CLAIM-RULE-")
    )


def _is_generic_star_presence(predicate: dict[str, Any]) -> bool:
    fact = str(predicate.get("fact") or "")
    op = str(predicate.get("op") or "")
    if op != "not_empty":
        return False
    return fact.endswith(".stars") or fact.endswith(".main_stars")


def _category_tags(rule: dict[str, Any]) -> list[str]:
    conclusion = rule.get("conclusion") if isinstance(rule.get("conclusion"), dict) else {}
    tags = conclusion.get("tags") if isinstance(conclusion.get("tags"), list) else []
    known = {
        "star_qa", "palace_chapter", "temporal_chapter", "temporal_or_method",
        "verse_method", "verse_geju",
    }
    return sorted(str(t) for t in tags if str(t) in known)


def classify_rule(rule: dict[str, Any]) -> dict[str, Any]:
    """Return deterministic disambiguation metadata for a rule.

    Non-broad rules return ``ambiguity_level='none'``. Broad rules are classified
    from their executable predicates, never from hidden model knowledge.
    """
    if not is_broad_rule(rule):
        return {
            "ambiguity_level": "none",
            "ambiguous": False,
            "specificity": "structured_rule",
            "inference_eligibility": "structured_candidate",
            "background_only": False,
            "reasons": [],
            "requires_explicit_source_review": False,
            "usage_note": (
                "Non-broad structured draft rule; still a reference premise rather than "
                "a conclusion, and semantic review remains required for matched premises."
            ),
        }

    predicates = collect_predicates(rule.get("condition"))
    substantive = [
        p for p in predicates
        if str(p.get("fact") or "") not in {"context.layer", "pan.type"}
    ]
    generic = [p for p in substantive if _is_generic_star_presence(p)]
    explicit = [p for p in substantive if not _is_generic_star_presence(p)]

    reasons: list[str] = []
    if not substantive or is_vacuous_condition(rule.get("condition")):
        level = "high"
        specificity = "section_context_only"
        reasons.append("section_context_only")
    elif not explicit:
        level = "high"
        specificity = "palace_stars_not_empty_only"
        reasons.append("palace_stars_not_empty_only")
    elif len(explicit) == 1:
        level = "medium"
        specificity = "single_section_subject_fact"
        reasons.append("single_section_subject_fact")
    else:
        level = "low"
        specificity = "multiple_section_subject_facts"
        reasons.append("multiple_section_subject_facts")

    category_tags = _category_tags(rule)
    if category_tags and any(t in {"verse_method", "verse_geju"} for t in category_tags):
        reasons.append("verse_or_method_generality")
    if str(rule.get("modality") or "") in {"主", "多主"}:
        reasons.append("classical_assertive_modality")
    if generic:
        reasons.append("generic_palace_presence_condition")
    if not category_tags:
        reasons.append("no_section_category_tag")

    requires_review = level in AMBIGUOUS_LEVELS
    usage_note = (
        "High-ambiguity broad breadth clue: inspect the exact source quote, check "
        "palace/star/layer context and prefer a refined/assertion/METHOD rule before "
        "using it as supporting evidence; do not treat generic condition_match=matched "
        "as semantic support."
        if level == "high"
        else (
            "Medium-ambiguity broad clue: one section-derived subject fact only; verify "
            "the exact source quote and prefer a more specific refined/assertion/METHOD "
            "rule before citing as support."
            if level == "medium"
            else (
                "Low-ambiguity broad clue: multiple section-derived subject facts; still "
                "a draft breadth rule and requires source review before citation."
            )
        )
    )
    eligibility = INFERENCE_ELIGIBILITY_BY_LEVEL.get(level, "structured_candidate")
    return {
        "ambiguity_level": level,
        "ambiguous": level in AMBIGUOUS_LEVELS,
        "specificity": specificity,
        "inference_eligibility": eligibility,
        "background_only": level == "high",
        "reasons": sorted(set(reasons)),
        "category_tags": category_tags,
        "explicit_predicate_count": len(explicit),
        "generic_predicate_count": len(generic),
        "requires_explicit_source_review": requires_review,
        "usage_note": usage_note,
    }


def get_rule_disambiguation(rule: dict[str, Any]) -> dict[str, Any]:
    """Return stored disambiguation metadata, or compute it deterministically."""
    conclusion = rule.get("conclusion") if isinstance(rule.get("conclusion"), dict) else {}
    stored = conclusion.get("disambiguation")
    if isinstance(stored, dict) and stored.get("ambiguity_level") in AMBIGUITY_LEVELS:
        out = copy.deepcopy(stored)
        level = str(out.get("ambiguity_level"))
        out.setdefault("inference_eligibility", INFERENCE_ELIGIBILITY_BY_LEVEL.get(level, "structured_candidate"))
        out.setdefault("background_only", level == "high")
        return out
    return classify_rule(rule)


def ambiguity_summary(rules: list[dict[str, Any]]) -> dict[str, Any]:
    counts = {level: 0 for level in AMBIGUITY_LEVELS}
    eligibility_counts: dict[str, int] = {}
    broad_total = 0
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        dis = get_rule_disambiguation(rule)
        level = str(dis.get("ambiguity_level") or "none")
        if level in counts:
            counts[level] += 1
        eligibility = str(dis.get("inference_eligibility") or INFERENCE_ELIGIBILITY_BY_LEVEL.get(level, "structured_candidate"))
        eligibility_counts[eligibility] = eligibility_counts.get(eligibility, 0) + 1
        if is_broad_rule(rule):
            broad_total += 1
    ambiguous_total = counts["medium"] + counts["high"]
    return {
        "broad_rules_total": broad_total,
        "by_level": counts,
        "ambiguous_broad_rules": ambiguous_total,
        "high_ambiguity_broad_rules": counts["high"],
        "medium_ambiguity_broad_rules": counts["medium"],
        "low_ambiguity_broad_rules": counts["low"],
        "high_ambiguity_ratio_of_broad": (
            round(counts["high"] / broad_total, 4) if broad_total else 0.0
        ),
        "by_inference_eligibility": {
            k: eligibility_counts[k] for k in sorted(eligibility_counts)
        },
        "background_only_broad_rules": counts["high"],
        "background_only_rule_ids_sample": sorted(
            str(r.get("rule_id"))
            for r in rules
            if isinstance(r, dict)
            and is_broad_rule(r)
            and get_rule_disambiguation(r).get("background_only")
        )[:10],
        "note": (
            "Ambiguity/eligibility is structural/condition-based draft metadata, not semantic "
            "review; high-ambiguity broad rules are background_only and require explicit "
            "acknowledgement plus specific supporting citations before use as evidence."
        ),
    }
