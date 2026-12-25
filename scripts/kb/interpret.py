"""Deterministic structured interpretation brief from reviewed inference rules."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from scripts.inference.engine import evaluate_rules
from scripts.inference.schema import ALLOWED_LAYER_SCOPES
from scripts.kb import index as index_mod
from scripts.kb.reasoning import load_methods
from scripts.kb.entries import CANONICAL_PALACES
from scripts.kb.common import normalize_text
from scripts.inference.schema import collect_predicates

PALACE_ORDER = [
    "命宮", "兄弟宮", "夫妻宮", "子女宮", "財帛宮", "疾厄宮",
    "遷移宮", "交友宮", "事業宮", "田宅宮", "福德宮", "父母宮",
]
TOPIC_PALACES = {
    "命格": ["命宮", "福德宮"],
    "性格": ["命宮", "福德宮"],
    "事業": ["事業宮", "命宮"],
    "財運": ["財帛宮", "田宅宮", "福德宮"],
    "感情婚姻": ["夫妻宮", "命宮", "福德宮"],
    "家庭子女": ["父母宮", "兄弟宮", "子女宮", "田宅宮"],
    "健康": ["疾厄宮", "命宮"],
    "外出人際": ["遷移宮", "交友宮"],
    "全盤": PALACE_ORDER,
}
TOPIC_ALIASES = {
    "career": "事業",
    "work": "事業",
    "wealth": "財運",
    "finance": "財運",
    "relationship": "感情婚姻",
    "marriage": "感情婚姻",
    "family": "家庭子女",
    "health": "健康",
    "travel": "外出人際",
    "social": "外出人際",
    "ming": "命格",
    "all": "全盤",
}


class InterpretationError(RuntimeError):
    """Raised for invalid interpretation inputs."""


def is_structural_condition(condition: Any) -> bool:
    """Detect broad structural/method statements (only not_empty stars predicates)."""
    preds = [p for p in collect_predicates(condition) if isinstance(p, dict)]
    if not preds:
        return False
    for p in preds:
        fact = str(p.get("fact") or "")
        if p.get("op") not in {"not_empty", "exists"}:
            return False
        if not any(token in fact for token in (
            ".stars", ".main_stars", ".visible_stars", ".visible_main_stars",
            "relation_stars", "relation_main_stars", "relation_visible_stars", "relation_visible_main_stars",
        )):
            return False
    return True


def _palaces_from_evidence(evidence: Any) -> set[str]:
    out: set[str] = set()
    if not isinstance(evidence, list):
        return out
    for item in evidence:
        if not isinstance(item, dict):
            continue
        fact = str(item.get("fact") or "")
        if not fact.startswith("palace."):
            continue
        parts = fact.split(".")
        if len(parts) >= 2 and parts[1] in PALACE_ORDER:
            out.add(parts[1])
    return out


def _compact_evidence(evidence: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in evidence if isinstance(evidence, list) else []:
        if not isinstance(item, dict):
            continue
        rec = {
            "fact": item.get("fact"),
            "op": item.get("op"),
            "expected": item.get("expected"),
            "actual": item.get("actual"),
        }
        if item.get("borrowed_from"):
            rec["borrowed_from"] = item["borrowed_from"]
        out.append(rec)
    return out


def _citations_for_rule(rule_id: str, knowledge_refs: list[dict[str, Any]]) -> list[str]:
    citations = [f"[{rule_id}]"]
    for ref in knowledge_refs:
        entry_id = ref.get("entry_id")
        claim_ids = ref.get("claim_ids") or []
        if entry_id and claim_ids:
            citations.append(f"[{entry_id}/{claim_ids[0]}]")
    return sorted(set(citations))


def _rule_items_from_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group matched results by conclusion, preserving highest-priority primary rule."""
    groups: dict[str, dict[str, Any]] = {}
    for result in results:
        rid = str(result.get("rule_id") or "")
        if not rid:
            continue
        conclusion = (result.get("conclusion") or {}).get("summary")
        if not isinstance(conclusion, str) or not conclusion.strip():
            continue
        key = normalize_text(conclusion)
        refs = [r for r in (result.get("knowledge_refs") or []) if isinstance(r, dict)]
        evidence = _compact_evidence(result.get("evidence"))
        origin = "compiled" if refs else "seed"
        item = {
            "rule_id": rid,
            "rule_ids": [rid],
            "role": "xiang_reference_only",
            "do_not_use_as_conclusion": True,
            "rule_origin": origin,
            "review_status": result.get("review_status"),
            "modality": result.get("modality"),
            "scope": result.get("scope"),
            "conclusion": conclusion,
            "description": result.get("description"),
            "knowledge_refs": copy.deepcopy(refs),
            "citations": _citations_for_rule(rid, refs),
            "evidence": evidence,
            "predicate_count": len(evidence),
            "source_count": len(result.get("source") or []),
        }
        if key not in groups:
            groups[key] = item
        else:
            existing = groups[key]
            existing["rule_ids"] = sorted(set(existing["rule_ids"]) | {rid})
            existing["citations"] = sorted(set(existing["citations"]) | set(item["citations"]))
            if origin == "seed" and existing["rule_origin"] != "seed":
                existing["rule_id"] = rid
                existing["rule_origin"] = origin
                existing["modality"] = item["modality"]
                existing["description"] = item["description"]
                existing["knowledge_refs"] = item["knowledge_refs"]
                existing["evidence"] = item["evidence"]
                existing["predicate_count"] = item["predicate_count"]
            else:
                existing["evidence"].extend(item["evidence"])
                existing["predicate_count"] = len(existing["evidence"])

    def sort_key(item: dict[str, Any]):
        return (
            0 if item["rule_origin"] == "seed" else 1,
            -int(item["predicate_count"]),
            str(item["rule_id"]),
        )

    return sorted(groups.values(), key=sort_key)


def _resolve_topic(topic: str) -> str:
    raw = topic.strip()
    lowered = raw.lower()
    if raw in TOPIC_PALACES:
        return raw
    if lowered in TOPIC_ALIASES:
        return TOPIC_ALIASES[lowered]
    raise InterpretationError(f"Invalid --topic: {topic!r}; allowed: {sorted(TOPIC_PALACES)}")


def _chart_summary(chart: dict[str, Any]) -> dict[str, Any]:
    birth = chart.get("birth") or {}
    lunar = birth.get("lunar") or {}
    solar = (chart.get("input") or {}).get("solar") or {}
    return {
        "solar": solar,
        "lunar": lunar,
        "year_ganzhi": birth.get("year_ganzhi"),
        "hour_branch": birth.get("hour_branch"),
        "ming_branch": chart.get("ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "wuxing_ju": chart.get("wuxing_ju"),
        "life_master": chart.get("life_master"),
        "body_master": chart.get("body_master"),
        "sihua": chart.get("sihua"),
        "pan_type": chart.get("pan_type"),
        "chart_metadata": chart.get("chart_metadata"),
    }


def build_interpretation(
    chart: dict[str, Any],
    *,
    layer: str = "natal",
    palace: str | None = None,
    topic: str | None = None,
    max_rules_per_section: int = 12,
    include_structural: bool = False,
) -> dict[str, Any]:
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise InterpretationError("Invalid chart JSON: expected object with non-empty palaces list")
    if layer not in ALLOWED_LAYER_SCOPES:
        raise InterpretationError(f"Invalid --layer: {layer!r}")
    if not isinstance(max_rules_per_section, int) or isinstance(max_rules_per_section, bool) or max_rules_per_section < 1:
        raise InterpretationError("--max-rules-per-section must be a positive integer")
    if palace is not None and palace not in PALACE_ORDER:
        raise InterpretationError(f"Invalid --palace: {palace!r}")
    resolved_topic = _resolve_topic(topic) if topic is not None else None
    if palace is not None and resolved_topic is not None:
        if palace not in TOPIC_PALACES[resolved_topic]:
            raise InterpretationError(f"--palace {palace!r} is not in topic {resolved_topic!r}")
        selected_palaces = [palace]
    elif palace is not None:
        selected_palaces = [palace]
    elif resolved_topic is not None:
        selected_palaces = list(TOPIC_PALACES[resolved_topic])
    else:
        selected_palaces = list(PALACE_ORDER)

    palaces_by_name = {
        str(p.get("palace")): p
        for p in chart.get("palaces", [])
        if isinstance(p, dict) and p.get("palace")
    }
    for p in selected_palaces:
        if p not in palaces_by_name:
            raise InterpretationError(f"Palace not found in chart: {p}")

    ruleset = index_mod.load_ruleset_from_index()
    evaluation = evaluate_rules(chart, ruleset, include_draft=False)
    layer_results = [r for r in evaluation.get("results", []) if isinstance(r, dict) and r.get("scope") == layer]
    status_counts = Counter(str(r.get("status")) for r in layer_results)
    rules_by_id = {str(r.get("rule_id")): r for r in ruleset.rules if isinstance(r, dict) and r.get("rule_id")}
    matched_all = [r for r in layer_results if r.get("status") == "matched"]
    structural_matches = [
        r for r in matched_all
        if is_structural_condition((rules_by_id.get(str(r.get("rule_id"))) or {}).get("condition"))
    ]
    if include_structural:
        matched_results = matched_all
    else:
        structural_ids = {id(r) for r in structural_matches}
        matched_results = [r for r in matched_all if id(r) not in structural_ids]

    by_palace: dict[str, list[dict[str, Any]]] = defaultdict(list)
    global_results: list[dict[str, Any]] = []
    for result in matched_results:
        ev_palaces = _palaces_from_evidence(result.get("evidence"))
        if not ev_palaces:
            global_results.append(result)
        else:
            for p in ev_palaces:
                by_palace[p].append(result)

    sections: list[dict[str, Any]] = []
    for p in selected_palaces:
        palace_obj = palaces_by_name[p]
        stars = [s for s in (palace_obj.get("stars") or []) if isinstance(s, dict)]
        main_stars = [
            {
                "name": s.get("name"),
                "brightness": s.get("brightness"),
                "sihua": list(s.get("sihua") or []),
            }
            for s in stars if s.get("category") == "主曜"
        ]
        items_all = _rule_items_from_results(by_palace.get(p, []))
        included = items_all[:max_rules_per_section]
        sections.append({
            "palace": p,
            "branch": palace_obj.get("branch"),
            "stem": palace_obj.get("stem"),
            "is_ming": bool(palace_obj.get("is_ming")),
            "is_shen": bool(palace_obj.get("is_shen")),
            "main_stars": main_stars,
            "matched_total": len(items_all),
            "matched_rule_ids_total": len({r.get("rule_id") for r in by_palace.get(p, [])}),
            "included_count": len(included),
            "truncated_count": max(0, len(items_all) - len(included)),
            "items": included,
        })

    global_items_all = _rule_items_from_results(global_results)
    global_included = global_items_all[:max_rules_per_section]
    return {
        "schema_version": 1,
        "query": {
            "layer": layer,
            "palace": palace,
            "topic": resolved_topic,
            "selected_palaces": selected_palaces,
            "max_rules_per_section": max_rules_per_section,
            "include_structural": include_structural,
        },
        "chart_summary": _chart_summary(chart),
        "textual_reference_policy": "Matched entries/assertions/compiled rules are xiang_reference_only; use scripts.kb.yishu reason for transformation inference.",
        "reasoning_playbook": load_methods(),
        "evaluation_summary": {
            "layer": layer,
            "rule_results_for_layer": len(layer_results),
            "status_counts": dict(sorted(status_counts.items())),
            "matched_results_total": len(matched_all),
            "matched_results": len(matched_results),
            "matched_rule_count": len({r.get("rule_id") for r in matched_results}),
            "structural_rule_matches_excluded": 0 if include_structural else len(structural_matches),
            "structural_rule_ids_excluded": [] if include_structural else sorted({str(r.get("rule_id")) for r in structural_matches}),
        },
        "global_findings": {
            "matched_total": len(global_items_all),
            "included_count": len(global_included),
            "truncated_count": max(0, len(global_items_all) - len(global_included)),
            "items": global_included,
        },
        "sections": sections,
        "limits": [
            "Structured rule inferences are conditional tendencies from curated Zi Wei Dou Shu sources, not fixed destiny or proof.",
            "Only matched reviewed rules for the requested layer are included; unmatched/not_applicable/unknown rules are excluded from conclusions.",
            "Every client-facing statement must cite packet entry/claim/rule IDs and pass scripts.kb.citecheck before delivery.",
            "Do not infer missing temporal layers or physiognomy observations without explicit input.",
        ],
    }


def render_interpretation_markdown(brief: dict[str, Any]) -> str:
    chart = brief.get("chart_summary") or {}
    lunar = chart.get("lunar") or {}
    solar = chart.get("solar") or {}
    lines: list[str] = []
    lines.append("# 紫微斗數結構化推斷")
    lines.append("")
    lines.append(
        f"- 命盤：{chart.get('year_ganzhi') or ''}年 · 命宮{chart.get('ming_branch') or ''} · "
        f"身宮{chart.get('shen_branch') or ''} · {chart.get('wuxing_ju') or ''}"
    )
    lines.append(
        f"- 命主（年支法）：{chart.get('life_master') or ''} · 身主：{chart.get('body_master') or ''} · "
        f"盤別：{chart.get('pan_type') or 'heaven'}"
    )
    lines.append(
        f"- 西曆：{solar.get('year','')}-{solar.get('month','')}-{solar.get('day','')} · "
        f"農曆：{lunar.get('year','')}年{lunar.get('month','')}月{lunar.get('day','')}日"
    )
    query = brief.get("query") or {}
    lines.append(
        f"- 推斷範圍：layer={query.get('layer')} · palace={query.get('palace') or '全部'} · "
        f"topic={query.get('topic') or '未指定'}"
    )
    lines.append("- 定位：此 brief 只列象例參考（xiang_reference_only），不是推斷結論；推斷須用 scripts.kb.yishu reason 建立 transformation trace。")
    lines.append("")
    playbook = brief.get("reasoning_playbook") or []
    if playbook:
        lines.append("## 推理步驟")
        lines.append("")
        for method in playbook:
            citations = " ".join(method.get("citations") or [])
            lines.append(f"- **{method.get('method_id')} {method.get('name')}**：{method.get('instruction')} {citations}".rstrip())
        lines.append("")
    global_findings = brief.get("global_findings") or {}
    if global_findings.get("items"):
        lines.append("## 全盤通則")
        lines.append("")
        for item in global_findings["items"]:
            rid = item["rule_id"]
            lines.append(f"- {item['conclusion']} [{rid}]")
        if global_findings.get("truncated_count"):
            lines.append(f"- 另有 {global_findings['truncated_count']} 條全盤規則已按 cap 省略")
        lines.append("")
    for section in brief.get("sections") or []:
        title = f"{section['palace']}（{section.get('stem') or ''}{section.get('branch') or ''}）"
        lines.append(f"## {title}")
        lines.append("")
        mains = "、".join(
            str(s.get("name")) + (f"（{s.get('brightness') or ''}）" if s.get("brightness") not in (None, '', '—') else "")
            for s in (section.get("main_stars") or [])
        ) or "空宮"
        lines.append(f"- 主星：{mains}")
        if not section.get("items"):
            lines.append("- 此宮在本層未有 matched reviewed rule。")
        else:
            for item in section["items"]:
                lines.append(f"- {item['conclusion']} [{item['rule_id']}]")
            if section.get("truncated_count"):
                lines.append(f"- 另有 {section['truncated_count']} 條規則已按 cap 省略")
        lines.append("")
    lines.append("## 限制")
    lines.append("")
    for limit in brief.get("limits") or []:
        lines.append(f"- {limit}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic structured chart interpretation brief")
    parser.add_argument("--chart-file", required=True, help="Chart JSON path from zwds.chart")
    parser.add_argument("--layer", default="natal")
    parser.add_argument("--palace", default=None)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--max-rules-per-section", type=int, default=12)
    parser.add_argument("--include-structural", action="store_true", help="Include broad structural not_empty principles")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    parser.add_argument("--output", default=None, help="Optional output file path")
    args = parser.parse_args(argv)
    try:
        chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
        brief = build_interpretation(
            chart,
            layer=args.layer,
            palace=args.palace,
            topic=args.topic,
            max_rules_per_section=args.max_rules_per_section,
            include_structural=args.include_structural,
        )
        if args.format == "markdown":
            text = render_interpretation_markdown(brief)
        else:
            text = json.dumps(brief, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
