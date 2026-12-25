"""Deterministic Agent consultation packet built from real chart + committed knowledge/rules."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from scripts.inference import engine as inference_engine
from scripts.inference.facts import get_fact_providers, resolve_fact
from scripts.inference.ruleset import InferenceRuleset, validate_ruleset
from scripts.inference.schema import ALLOWED_LAYER_SCOPES, collect_predicates
from scripts.kb import assertions as assertions_mod
from scripts.kb import index as index_mod
from scripts.kb.entries import (
    ALLOWED_DOMAINS,
    CANONICAL_PALACES,
    canonical_star_names,
    evaluate_entry_hints,
)

ROOT = Path(__file__).resolve().parents[2]
ENTRIES_CATALOG = ROOT / "docs/kb/knowledge/catalog.jsonl"
ASSERTIONS_CATALOG = ROOT / "docs/kb/knowledge/assertions/catalog.jsonl"
RELATION_NAMES = ["opposite", "trines", "neighbors", "sanfang_sizheng"]


class ConsultationError(RuntimeError):
    """Raised for invalid consultation inputs or data."""


@lru_cache(maxsize=2)
def _load_entries_catalog_for_key(_key: tuple[str, int, int]) -> list[dict[str, Any]]:
    try:
        return index_mod.load_entries_catalog()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Knowledge index entries failed: {exc}") from exc


def _load_entries_catalog() -> list[dict[str, Any]]:
    try:
        key = index_mod.index_cache_key()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Knowledge index entries failed: {exc}") from exc
    return _load_entries_catalog_for_key(key)


@lru_cache(maxsize=2)
def _load_assertions_catalog_for_key(_key: tuple[str, int, int]) -> list[dict[str, Any]]:
    try:
        return index_mod.load_assertions_catalog()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Knowledge index assertions failed: {exc}") from exc


def _load_assertions_catalog() -> list[dict[str, Any]]:
    try:
        key = index_mod.index_cache_key()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Knowledge index assertions failed: {exc}") from exc
    return _load_assertions_catalog_for_key(key)


def _load_catalog(path: Path, required: tuple[str, ...]) -> list[dict[str, Any]]:
    if not path.exists():
        raise ConsultationError(f"Committed catalog not found: {path}")
    records: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise ConsultationError(f"{path}:{line_no}: expected object")
                missing = [k for k in required if k not in rec]
                if missing:
                    raise ConsultationError(f"{path}:{line_no}: missing catalog fields {missing}")
                records.append(rec)
    except ConsultationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Invalid committed catalog {path}: {exc}") from exc
    return records


def _load_chart_file(path: str) -> dict[str, Any]:
    if path == "-":
        raw = sys.stdin.read()
    else:
        source = Path(path)
        if not source.exists():
            raise ConsultationError(f"Chart file not found: {path}")
        raw = source.read_text(encoding="utf-8")
    try:
        chart = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConsultationError(f"Invalid chart JSON: {exc}") from exc
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ConsultationError("Invalid chart JSON: expected object with non-empty palaces list")
    return chart


def _layer_available(chart: dict[str, Any], layer: str) -> bool:
    if layer in {"natal", "pan_variant"}:
        return True
    layers = chart.get("layers")
    return isinstance(layers, dict) and isinstance(layers.get(layer), dict)


def _palaces_for_layer(chart: dict[str, Any], layer: str) -> list[dict[str, Any]]:
    if layer in {"natal", "pan_variant"}:
        return list(chart.get("palaces") or [])
    layer_obj = (chart.get("layers") or {}).get(layer) or {}
    return list(layer_obj.get("palaces") or [])


def _chart_summary(chart: dict[str, Any], layer: str) -> dict[str, Any]:
    available = _layer_available(chart, layer)
    palaces: list[dict[str, Any]] = []
    if available:
        for palace in _palaces_for_layer(chart, layer):
            if not isinstance(palace, dict):
                continue
            name = palace.get("palace")
            if not isinstance(name, str):
                continue
            try:
                main_stars = resolve_fact(chart, f"palace.{name}.main_stars", layer).value
                visible_stars = resolve_fact(chart, f"palace.{name}.visible_stars", layer).value
            except Exception:  # noqa: BLE001
                raw_stars = palace.get("stars") or []
                main_stars = sorted(
                    s.get("name") if isinstance(s, dict) else str(s)
                    for s in raw_stars
                    if isinstance(s, dict) and s.get("category") == "主曜"
                )
                visible_stars = sorted(
                    s.get("name") if isinstance(s, dict) else str(s) for s in raw_stars
                )
            palaces.append({
                "palace": name,
                "branch": palace.get("branch"),
                "stem": palace.get("stem"),
                "main_stars": list(main_stars or []),
                "visible_stars": list(visible_stars or []),
                "is_ming": bool(palace.get("is_ming", False)),
                "is_shen": bool(palace.get("is_shen", False)),
            })
    layer_summary: dict[str, Any] | None = None
    if available:
        if layer in {"natal", "pan_variant"}:
            layer_summary = {
                "scope": layer,
                "ming_branch": chart.get("ming_branch"),
                "sihua": copy.deepcopy(chart.get("sihua") or {}),
                "liu_yao": {},
                "palace_count": len(palaces),
            }
        else:
            layer_obj = (chart.get("layers") or {}).get(layer) or {}
            layer_summary = {
                "scope": layer,
                "ming_branch": layer_obj.get("ming_branch"),
                "sihua": copy.deepcopy(layer_obj.get("sihua") or {}),
                "liu_yao": copy.deepcopy(layer_obj.get("liu_yao") or {}),
                "palace_count": len(palaces),
            }
    return {
        "pan_type": chart.get("pan_type"),
        "ming_branch": chart.get("ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "wuxing_ju": chart.get("wuxing_ju"),
        "sihua": copy.deepcopy(chart.get("sihua") or {}),
        "chart_metadata": copy.deepcopy(chart.get("chart_metadata") or {}),
        "palaces": palaces,
        "palaces_scope": layer,
        "selected_layer": layer_summary,
        "layer_available": available,
    }


def _facts_snapshot(chart: dict[str, Any], palace: str | None, scope: str) -> dict[str, Any]:
    if palace is None:
        return {}
    if palace not in CANONICAL_PALACES:
        raise ConsultationError(f"Invalid palace filter: {palace!r}")
    if not _layer_available(chart, scope):
        return {
            "scope": scope,
            "available": False,
            "palace": palace,
            "reason": "layer_not_available",
        }
    out: dict[str, Any] = {"scope": scope, "available": True, "palace": palace}
    for field in (
        "branch", "stem", "stars", "main_stars", "visible_stars", "visible_main_stars", "is_ming", "is_shen",
    ):
        res = resolve_fact(chart, f"palace.{palace}.{field}", scope)
        out[field] = res.value if res.found else None
    out["relations"] = {}
    for rel in ("opposite", "trines", "neighbors", "sanfang_sizheng"):
        res = resolve_fact(chart, f"palace.{palace}.relations.{rel}", scope)
        out["relations"][rel] = res.value if res.found else None
    out["relation_visible_stars"] = {}
    out["relation_borrowed_from"] = {}
    out["relation_stars"] = {}
    out["relation_main_stars"] = {}
    for rel in RELATION_NAMES:
        res = resolve_fact(chart, f"palace.{palace}.relation_visible_stars.{rel}", scope)
        out["relation_visible_stars"][rel] = res.value if res.found else None
        out["relation_borrowed_from"][rel] = list(res.borrowed_from) if res.found else []
        raw = resolve_fact(chart, f"palace.{palace}.relation_stars.{rel}", scope)
        out["relation_stars"][rel] = raw.value if raw.found else None
        raw_main = resolve_fact(chart, f"palace.{palace}.relation_main_stars.{rel}", scope)
        out["relation_main_stars"][rel] = raw_main.value if raw_main.found else None
    out["sihua"] = {}
    for typ in ("化祿", "化權", "化科", "化忌"):
        res = resolve_fact(chart, f"sihua.{typ}", scope)
        out["sihua"][typ] = res.value if res.found else None
    return out


def _evaluate_assertion(
    assertion: dict[str, Any],
    chart: dict[str, Any],
    layer: str,
    palace: str | None,
) -> dict[str, Any]:
    condition = assertion.get("conditions")
    condition_text = json.dumps(condition, ensure_ascii=False)
    has_placeholder = "{palace}" in condition_text
    base = {
        "assertion_id": assertion.get("assertion_id"),
        "entry_id": assertion.get("entry_id"),
        "entry_title": assertion.get("entry_title"),
        "work": assertion.get("work"),
        "section_id": assertion.get("section_id"),
        "layer_scope": assertion.get("layer_scope"),
        "conditions": copy.deepcopy(condition),
        "outcome": copy.deepcopy(assertion.get("outcome")),
        "modality": assertion.get("modality"),
        "review_status": assertion.get("review_status"),
        "quote": assertion.get("quote"),
        "claim_ids": list(assertion.get("claim_ids") or []),
    }
    if not _layer_available(chart, layer):
        return {**base, "status": "not_applicable", "reason": f"layer_not_available: {layer}", "evidence": []}
    if has_placeholder and palace is None:
        return {**base, "status": "not_applicable", "reason": "palace_required_for_placeholder", "evidence": []}
    transformed = assertions_mod._substitute_condition(condition, palace) if has_placeholder else copy.deepcopy(condition)
    truth, evidence = inference_engine._evaluate_condition(transformed, chart, layer, get_fact_providers())
    status = inference_engine._status_from_truth(truth)
    return {**base, "status": status, "reason": "insufficient_facts" if status == "unknown" else None, "evidence": evidence}


def _topic_matches(topic: str, entry: dict[str, Any]) -> bool:
    haystack = json.dumps(
        {
            "title": entry.get("title"),
            "section_title": entry.get("section_title"),
            "subjects": entry.get("subjects"),
            "provenance": entry.get("provenance"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return topic in haystack


_DOMAIN_RANK_BONUS = {
    "palace_star": 10,
    "star_profile": 8,
    "galaxy_profile": 7,
    "palace_overview": 6,
    "palace_disease_category": 3,
}


def _entry_rank_score(
    entry: dict[str, Any],
    *,
    star: str | None,
    palace: str | None,
    chart_match: dict[str, Any],
    domain_filter: str | None,
    topic_filter: str | None,
) -> int:
    subjects = entry.get("subjects") or {}
    stars = list(subjects.get("stars") or [])
    palaces = list(subjects.get("palaces") or [])
    entry_domain = str(entry.get("domain") or "")
    score = 0
    if star is not None and star in stars:
        if stars == [star]:
            score += 8
        elif len(stars) <= 3:
            score += 5
        elif len(stars) <= 10:
            score += 3
        else:
            score += 1
    if palace is not None and palace in palaces:
        if palaces == [palace]:
            score += 6
        elif len(palaces) <= 2:
            score += 4
        else:
            score += 1
    score += _DOMAIN_RANK_BONUS.get(entry_domain, 0)
    if entry_domain == "auxiliary_profile":
        score -= 2
    prefer_physiognomy = domain_filter == "physiognomy_profile" or (
        topic_filter is not None
        and ("形性" in topic_filter or "physiognomy" in topic_filter.lower())
    )
    if entry_domain == "physiognomy_profile" and not prefer_physiognomy:
        score -= 24
    if len(stars) > 12:
        score -= 8
    elif len(stars) > 6:
        score -= 3
    if chart_match.get("hint_status") == "matched":
        score += 5
    title = str(entry.get("title") or "")
    if star is not None and star in title:
        score += 3
    if palace is not None and palace in title:
        score += 2
    return score


def _rank_matched_entries(
    entries: list[dict[str, Any]],
    chart: dict[str, Any],
    *,
    star: str | None,
    palace: str | None,
    domain_filter: str | None,
    topic_filter: str | None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    ranked: list[tuple[int, str, dict[str, Any], dict[str, Any]]] = []
    for entry in entries:
        chart_match = evaluate_entry_hints(entry, chart, chart_palace=palace)
        score = _entry_rank_score(
            entry,
            star=star,
            palace=palace,
            chart_match=chart_match,
            domain_filter=domain_filter,
            topic_filter=topic_filter,
        )
        ranked.append((score, str(entry.get("entry_id") or ""), entry, chart_match))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [(entry, chart_match) for _score, _eid, entry, chart_match in ranked]


def _rule_palace_scope(rule: dict[str, Any]) -> set[str]:
    palaces: set[str] = set()
    for pred in collect_predicates(rule.get("condition")):
        fact = str(pred.get("fact", ""))
        if not fact.startswith("palace."):
            continue
        parts = fact.split(".")
        if len(parts) >= 2 and parts[1] in CANONICAL_PALACES:
            palaces.add(parts[1])
    return palaces


def _seed_rule_matches_query(rule: dict[str, Any], layer: str, palace: str | None) -> bool:
    if rule.get("review_status") != "reviewed" or rule.get("knowledge_refs"):
        return False
    if layer not in (rule.get("layer_scope") or []):
        return False
    palace_facts = [
        str(pred.get("fact", ""))
        for pred in collect_predicates(rule.get("condition"))
        if str(pred.get("fact", "")).startswith("palace.")
    ]
    if palace_facts:
        if palace is None:
            return False
        return any(fact.startswith(f"palace.{palace}.") for fact in palace_facts)
    return True


def build_consultation_packet(
    chart: dict[str, Any],
    *,
    palace: str | None = None,
    star: str | None = None,
    domain: str | None = None,
    topic: str | None = None,
    layer: str = "natal",
    entry_id: str | None = None,
    include_draft: bool = False,
    max_entries: int = 12,
    max_passages: int = 6,
    max_citations: int = 120,
    observations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if layer not in ALLOWED_LAYER_SCOPES:
        raise ConsultationError(f"Invalid --layer filter: {layer!r}")
    if palace is not None and palace not in CANONICAL_PALACES:
        raise ConsultationError(f"Invalid --palace filter: {palace!r}")
    if star is not None and star not in canonical_star_names():
        raise ConsultationError(f"Invalid --star filter: {star!r}")
    if domain is not None and domain not in ALLOWED_DOMAINS:
        raise ConsultationError(f"Invalid --domain filter: {domain!r}")
    if topic is not None and not topic.strip():
        raise ConsultationError("Invalid --topic filter: must be non-empty")
    if not any(x is not None for x in (palace, star, domain, topic, entry_id)):
        raise ConsultationError("At least one knowledge filter is required: --palace/--star/--domain/--topic/--entry-id")
    for name, value in (("max-entries", max_entries), ("max-passages", max_passages), ("max-citations", max_citations)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ConsultationError(f"--{name} must be a positive integer")
    from scripts.kb.physiognomy import validate_observations

    chart_obs = chart.get("observations") if isinstance(chart, dict) else None
    if chart_obs is not None and observations is not None:
        raise ConsultationError("observations provided both in chart JSON and --observation-file; provide only one")
    effective_obs = observations if observations is not None else chart_obs
    if effective_obs is not None:
        obs_errors = validate_observations(effective_obs)
        if obs_errors:
            raise ConsultationError("Invalid observations: " + "; ".join(obs_errors[:5]))
        chart = copy.deepcopy(chart)
        chart["observations"] = copy.deepcopy(effective_obs)
    try:
        catalog = _load_entries_catalog()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Knowledge entries catalog failed: {exc}") from exc
    entries_by_id = {e["entry_id"]: e for e in catalog}
    if entry_id is not None and entry_id not in entries_by_id:
        raise ConsultationError(f"Knowledge entry not found: {entry_id}")
    matched_entries: list[dict[str, Any]] = []
    for entry in sorted(catalog, key=lambda e: str(e["entry_id"])):
        if entry_id is not None and entry["entry_id"] != entry_id:
            continue
        if star is not None and star not in (entry["subjects"].get("stars") or []):
            continue
        if domain is not None and entry.get("domain") != domain:
            continue
        if palace is not None:
            entry_palaces = entry["subjects"].get("palaces") or []
            if entry_palaces and palace not in entry_palaces:
                continue
        if topic is not None and not _topic_matches(topic, entry):
            continue
        matched_entries.append(entry)
    entries_total = len(matched_entries)
    ranked_entries = _rank_matched_entries(
        matched_entries,
        chart,
        star=star,
        palace=palace,
        domain_filter=domain,
        topic_filter=topic,
    )
    selected_entries: list[dict[str, Any]] = []
    passages_total = 0
    passages_returned = 0
    for entry, chart_match in ranked_entries[:max_entries]:
        item = copy.deepcopy(entry)
        item["chart_match"] = chart_match
        full = list(item.get("passages") or [])
        kept = full[:max_passages]
        passages_total += len(full)
        passages_returned += len(kept)
        item["passages"] = kept
        item["passage_count_total"] = len(full)
        item["passages_truncated"] = len(kept) < len(full)
        selected_entries.append(item)
    selected_ids = {e["entry_id"] for e in selected_entries}

    try:
        assertion_catalog = _load_assertions_catalog()
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Assertions catalog failed: {exc}") from exc
    selected_assertions = [
        _evaluate_assertion(a, chart, layer, palace)
        for a in sorted(assertion_catalog, key=lambda x: str(x["assertion_id"]))
        if a.get("entry_id") in selected_ids
    ]

    try:
        ruleset = index_mod.load_ruleset_from_index()
        subset_by_id: dict[str, dict[str, Any]] = {}
        for rule in ruleset.rules:
            if not isinstance(rule, dict) or not rule.get("rule_id"):
                continue
            linked_to_entries = any(
                isinstance(ref, dict) and ref.get("entry_id") in selected_ids
                for ref in (rule.get("knowledge_refs") or [])
            )
            if not (linked_to_entries or _seed_rule_matches_query(rule, layer, palace)):
                continue
            if linked_to_entries and palace is not None:
                rule_palaces = _rule_palace_scope(rule)
                if rule_palaces and palace not in rule_palaces:
                    continue
            subset_by_id[str(rule["rule_id"])] = rule
        subset_rules = [subset_by_id[rid] for rid in sorted(subset_by_id)]
        subset = InferenceRuleset(
            ruleset.directory, ruleset.manifest, ruleset.sources, ruleset.document, subset_rules, ruleset.rule_documents
        )
        sub_errors = (
            validate_ruleset(subset, check_coverage=False) if subset_rules else []
        )
        if sub_errors:
            raise ConsultationError("Selected ruleset validation failed: " + "; ".join(sub_errors[:3]))
        evaluation = inference_engine.evaluate_rules(chart, subset, include_draft=include_draft)
    except ConsultationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ConsultationError(f"Ruleset validation/evaluation failed: {exc}") from exc
    skipped_draft = int(evaluation.get("summary", {}).get("skipped_draft_rule_count", 0))
    filtered_rules = [
        r for r in evaluation.get("results", [])
        if r.get("scope") == layer
        and (
            not (r.get("knowledge_refs") or [])
            or any(
                isinstance(ref, dict) and ref.get("entry_id") in selected_ids
                for ref in (r.get("knowledge_refs") or [])
            )
        )
    ]

    citations: list[dict[str, Any]] = []
    for entry in selected_entries:
        for passage in entry.get("passages") or []:
            if not isinstance(passage, dict):
                continue
            citations.append({
                "kind": "entry", "id": entry["entry_id"], "entry_id": entry["entry_id"],
                "claim_id": passage.get("claim_id"), "work": entry.get("work"),
                "section_id": entry.get("section_id"), "page_start": passage.get("page_start"),
                "page_end": passage.get("page_end"), "line_start": passage.get("line_start"),
                "line_end": passage.get("line_end"),
            })
    for assertion in selected_assertions:
        citations.append({
            "kind": "assertion", "id": assertion.get("assertion_id"), "entry_id": assertion.get("entry_id"),
            "claim_id": (assertion.get("claim_ids") or [None])[0], "work": assertion.get("work"),
            "section_id": assertion.get("section_id"), "quote": assertion.get("quote"),
        })
    for result in filtered_rules:
        refs = result.get("knowledge_refs") or []
        first_entry = refs[0].get("entry_id") if refs and isinstance(refs[0], dict) else None
        citations.append({"kind": "rule", "id": result.get("rule_id"), "entry_id": first_entry, "rule_id": result.get("rule_id")})
    dedup: dict[str, dict[str, Any]] = {}
    for cit in citations:
        dedup[json.dumps(cit, ensure_ascii=False, sort_keys=True)] = cit
    citations_all = [dedup[k] for k in sorted(dedup.keys())]
    citations_total = len(citations_all)
    citations_sorted = citations_all[:max_citations]

    gaps: list[dict[str, Any]] = []
    if not _layer_available(chart, layer):
        gaps.append({"code": "layer_not_available", "reason": f"layer_not_available: {layer}", "detail": layer})
    if palace is None:
        placeholder_used = any(
            "{palace}" in str(hint.get("fact", ""))
            for entry in selected_entries for hint in (entry.get("chart_facts") or [])
            if isinstance(hint, dict)
        ) or any(
            "{palace}" in json.dumps(a.get("conditions"), ensure_ascii=False)
            for a in selected_assertions
        )
        if placeholder_used:
            gaps.append({"code": "palace_required_for_placeholder", "reason": "palace required to expand {palace}", "detail": None})
    if not include_draft and skipped_draft > 0:
        gaps.append({"code": "draft_rules_excluded", "reason": f"skipped_draft_rule_count: {skipped_draft}", "detail": skipped_draft})
    if (topic is not None and ("形性" in topic or "physiognomy" in topic.lower())) or domain == "physiognomy_profile":
        if not isinstance(effective_obs, dict) or not effective_obs:
            gaps.append({"code": "observation_facts_missing", "reason": "observation facts required for physiognomy evaluation", "detail": None})
    if not selected_entries:
        gaps.append({"code": "no_entries_matched", "reason": "no knowledge entries matched the consultation filters", "detail": None})
    elif not selected_assertions:
        gaps.append({"code": "no_assertions_matched", "reason": "no assertions matched the selected entries", "detail": None})
    gaps_sorted = sorted(gaps, key=lambda g: (str(g["code"]), str(g["reason"]), str(g.get("detail"))))
    truncated = {
        "entries": entries_total > len(selected_entries),
        "entry_count_total": entries_total,
        "entry_count_returned": len(selected_entries),
        "passages": passages_total > passages_returned,
        "passage_count_total": passages_total,
        "passage_count_returned": passages_returned,
        "citations": citations_total > len(citations_sorted),
        "citation_count_total": citations_total,
        "citation_count_returned": len(citations_sorted),
    }
    return {
        "schema_version": 1,
        "textual_reference_policy": "entries/assertions/rules are xiang_reference_only; use scripts.kb.yishu reason for transformation inference trace",
        "transformation_reasoning": {
            "primary_engine": "scripts.kb.yishu reason",
            "rule_match_role": "xiang_reference_only",
        },
        "query": {
            "palace": palace, "star": star, "domain": domain, "topic": topic, "layer": layer,
            "entry_id": entry_id, "include_draft": bool(include_draft), "chart_supplied": True,
        },
        "limits": {"max_entries": max_entries, "max_passages": max_passages, "max_citations": max_citations},
        "truncated": truncated,
        "chart": _chart_summary(chart, layer),
        "observations": copy.deepcopy(effective_obs) if isinstance(effective_obs, dict) else {},
        "facts": _facts_snapshot(chart, palace, layer),
        "entries": selected_entries,
        "assertions": selected_assertions,
        "rules": filtered_rules,
        "citations": citations_sorted,
        "gaps": gaps_sorted,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic consultation packet")
    parser.add_argument("--chart-file", required=True, help="zwds.chart JSON path or -")
    parser.add_argument("--palace", default=None)
    parser.add_argument("--star", default=None)
    parser.add_argument("--domain", default=None)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--layer", default="natal")
    parser.add_argument("--entry-id", default=None)
    parser.add_argument("--observation-file", default=None)
    parser.add_argument("--include-draft", action="store_true")
    parser.add_argument("--max-entries", type=int, default=12)
    parser.add_argument("--max-passages", type=int, default=6)
    parser.add_argument("--max-citations", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        chart = _load_chart_file(args.chart_file)
        observations = None
        if args.observation_file is not None:
            opath = Path(args.observation_file)
            if not opath.exists():
                raise ConsultationError(f"Observation file not found: {args.observation_file}")
            try:
                observations = json.loads(opath.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ConsultationError(f"Invalid observation JSON: {exc}") from exc
        packet = build_consultation_packet(
            chart, palace=args.palace, star=args.star, domain=args.domain, topic=args.topic,
            layer=args.layer, entry_id=args.entry_id, include_draft=args.include_draft,
            max_entries=args.max_entries, max_passages=args.max_passages, max_citations=args.max_citations,
            observations=observations,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
