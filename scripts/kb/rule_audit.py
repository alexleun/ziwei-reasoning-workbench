"""Deterministic overlap/contradiction audit for the draft inference ruleset.

The audit does not fetch external data and does not perform semantic review. It
groups rules by exact executable condition signature, detects modality tension
(assertive vs cautious modality in the same condition group), finds same-claim
broad-rule -> refined-rule alternatives, and reports broad-rule eligibility counts.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from scripts.inference.ruleset import load_ruleset
from scripts.kb.provenance import canonical_json, sha256_domain
from scripts.kb.rule_ambiguity import ambiguity_summary, is_broad_rule

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "docs/kb/rules/inference"
REPORT_PATH = RULES_DIR / "audit_report.json"
ASSERTIVE_MODALITIES = {"主", "多主"}
CAUTIOUS_MODALITIES = {"未必", "恐", "防"}


def _rule_tags(rule: dict[str, Any]) -> set[str]:
    conclusion = rule.get("conclusion") if isinstance(rule.get("conclusion"), dict) else {}
    raw = conclusion.get("tags") if isinstance(conclusion.get("tags"), list) else []
    return {str(t) for t in raw}


def _is_refined_rule(rule: dict[str, Any]) -> bool:
    rid = str(rule.get("rule_id") or "")
    return rid.startswith("QUANSHU-REFINED-RULE-") or "refined_semantic_rule" in _rule_tags(rule)


def _claim_ids(rule: dict[str, Any]) -> list[str]:
    out: set[str] = set()
    for src in rule.get("source") or []:
        if isinstance(src, dict) and isinstance(src.get("claim_id"), str) and src["claim_id"]:
            out.add(src["claim_id"])
    return sorted(out)


def _rule_modalities(group: list[dict[str, Any]]) -> list[str]:
    return sorted({str(r.get("modality")) for r in group if r.get("modality")})


def build_audit_report(rules: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    records = [r for r in (rules if rules is not None else load_ruleset().rules) if isinstance(r, dict)]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rule in records:
        signature = canonical_json(rule.get("condition"))
        groups[signature].append(rule)

    duplicate_groups = [g for g in groups.values() if len(g) > 1]
    largest_group = max(duplicate_groups, key=lambda g: (len(g), str(g[0].get("rule_id"))), default=None)
    tension_groups: list[tuple[str, list[dict[str, Any]]]] = []
    for signature, group in groups.items():
        if len(group) < 2:
            continue
        modalities = set(_rule_modalities(group))
        if (modalities & ASSERTIVE_MODALITIES) and (modalities & CAUTIOUS_MODALITIES):
            tension_groups.append((signature, group))

    def _group_sample(group: list[dict[str, Any]]) -> dict[str, Any]:
        modalities = _rule_modalities(group)
        modality_set = set(modalities)
        return {
            "rule_count": len(group),
            "rule_ids": sorted(str(r.get("rule_id")) for r in group)[:8],
            "truncated": len(group) > 8,
            "modalities": modalities,
            "ambiguity_levels": dict(sorted(Counter(
                str((r.get("conclusion") or {}).get("disambiguation", {}).get("ambiguity_level") or "unknown")
                for r in group
            ).items())),
            "has_modality_tension": bool(
                (modality_set & ASSERTIVE_MODALITIES) and (modality_set & CAUTIOUS_MODALITIES)
            ),
            "condition_hash": sha256_domain("condition", json.loads(canonical_json(group[0].get("condition")))),
        }

    duplicate_samples = [
        _group_sample(g)
        for g in sorted(duplicate_groups, key=lambda g: (-len(g), str(g[0].get("rule_id"))))[:8]
    ]

    tension_samples: list[dict[str, Any]] = []
    for signature, group in sorted(tension_groups, key=lambda item: (-len(item[1]), item[0]))[:8]:
        sample = _group_sample(group)
        sample["assertive_rule_ids"] = sorted(
            str(r.get("rule_id")) for r in group if str(r.get("modality")) in ASSERTIVE_MODALITIES
        )[:8]
        sample["cautious_rule_ids"] = sorted(
            str(r.get("rule_id")) for r in group if str(r.get("modality")) in CAUTIOUS_MODALITIES
        )[:8]
        tension_samples.append(sample)

    broad_by_claim: dict[str, set[str]] = defaultdict(set)
    refined_by_claim: dict[str, set[str]] = defaultdict(set)
    for rule in records:
        rid = str(rule.get("rule_id") or "")
        claims = _claim_ids(rule)
        if not claims:
            continue
        if is_broad_rule(rule):
            for cid in claims:
                broad_by_claim[cid].add(rid)
        elif _is_refined_rule(rule):
            for cid in claims:
                refined_by_claim[cid].add(rid)
    overlap_claims = sorted(set(broad_by_claim) & set(refined_by_claim))
    broad_overlap_ids = sorted({rid for cid in overlap_claims for rid in broad_by_claim[cid]})
    refined_overlap_ids = sorted({rid for cid in overlap_claims for rid in refined_by_claim[cid]})
    overlap_samples: list[dict[str, Any]] = []
    for cid in sorted(
        overlap_claims,
        key=lambda c: (-len(broad_by_claim[c]), -len(refined_by_claim[c]), c),
    )[:8]:
        overlap_samples.append({
            "claim_id": cid,
            "broad_rule_ids": sorted(broad_by_claim[cid]),
            "refined_rule_ids": sorted(refined_by_claim[cid]),
        })

    amb_summary = ambiguity_summary(records)
    summary = {
        "rules_total": len(records),
        "condition_groups_total": len(groups),
        "duplicate_condition_groups": len(duplicate_groups),
        "duplicate_condition_rule_count": sum(len(g) for g in duplicate_groups),
        "largest_condition_group_size": len(largest_group) if largest_group else 0,
        "largest_condition_group_rule_ids": (
            sorted(str(r.get("rule_id")) for r in largest_group)[:8] if largest_group else []
        ),
        "modality_tension_groups": len(tension_groups),
        "modality_tension_rule_count": sum(len(g) for _, g in tension_groups),
        "same_claim_broad_refined_overlap_claims": len(overlap_claims),
        "broad_rules_with_refined_alternative": len(broad_overlap_ids),
        "refined_rules_covering_broad_claims": len(refined_overlap_ids),
        "background_only_broad_rules": amb_summary["background_only_broad_rules"],
        "by_ambiguity": amb_summary["by_level"],
        "by_inference_eligibility": amb_summary["by_inference_eligibility"],
        "note": (
            "Deterministic structural audit only (condition signatures, modalities, source "
            "claim overlap). It is not semantic review, not expert validation and not accuracy."
        ),
    }
    return {
        "schema_version": 1,
        "ruleset_version": load_ruleset().manifest.get("ruleset_version") if rules is None else None,
        "summary": summary,
        "samples": {
            "duplicate_condition_groups": duplicate_samples,
            "modality_tension_groups": tension_samples,
            "same_claim_broad_refined_overlap": overlap_samples,
        },
    }


def build_audit_summary(rules: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    report = build_audit_report(rules)
    report.pop("ruleset_version", None)
    report.pop("samples", None)
    return report["summary"]


def _write_report() -> dict[str, Any]:
    report = build_audit_report()
    if report.get("ruleset_version") is None:
        report["ruleset_version"] = load_ruleset().manifest.get("ruleset_version")
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def check_report() -> list[str]:
    report = build_audit_report()
    if not REPORT_PATH.exists():
        return [f"rule audit report missing: {REPORT_PATH}"]
    try:
        actual = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"rule audit report unreadable: {exc}"]
    if actual != report:
        return ["rule audit report is out of date; run scripts.kb.rule_audit --write"]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic rule overlap/modality audit")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.write:
            report = _write_report()
            print("rule audit report written: " + json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
            return 0
        if args.check:
            errors = check_report()
            if errors:
                for err in errors:
                    print(f"error: {err}", file=sys.stderr)
                return 1
            print("rule audit report valid")
            return 0
        print(json.dumps(build_audit_summary(), ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
