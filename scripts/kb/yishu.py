"""Deterministic Yishu transformation reasoning trace (理象數占)."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.inference.engine import evaluate_rules
from scripts.inference.schema import collect_predicates
from scripts.kb import index as index_mod
from scripts.kb.common import normalize_text
from scripts.kb.interpret import PALACE_ORDER, TOPIC_ALIASES, TOPIC_PALACES, is_structural_condition
from scripts.kb.reasoning import load_methods
from zwds.state import build_state_snapshot, validate_state_snapshot
from zwds.transform import build_transform_bundle, validate_transform_bundle

REQUIRED_STEPS = ["理", "本象", "動因", "變象", "互涉", "象例參考", "條件傾向", "應期／不確定性"]
TEXTUAL_REFERENCE_POLICY = "Entries, assertions and compiled rules are xiang_reference_only; never treat a matched clause as a standalone conclusion."


class YishuReasoningError(RuntimeError):
    """Raised for invalid reasoning inputs or malformed reasoning trace."""


def _resolve_topic(topic: str) -> str:
    raw = topic.strip()
    if raw in TOPIC_PALACES:
        return raw
    key = raw.lower()
    if key in TOPIC_ALIASES:
        return TOPIC_ALIASES[key]
    raise YishuReasoningError(f"Invalid --topic: {topic!r}; allowed: {sorted(TOPIC_PALACES)}")


def _evidence_palaces(evidence: Any) -> set[str]:
    out: set[str] = set()
    for item in evidence if isinstance(evidence, list) else []:
        if not isinstance(item, dict):
            continue
        fact = str(item.get("fact") or "")
        if fact.startswith("palace."):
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
        # Note: engine borrowed_from on visible_stars is an aggregate set of empty sanfang palaces,
        # not per-star provenance; omit it from compact reference evidence to avoid misattribution.
        fact = str(item.get("fact") or "")
        if item.get("borrowed_from") and "visible" not in fact:
            rec["borrowed_from"] = item["borrowed_from"]
        out.append(rec)
    return out


def _visible_star_names(state: dict[str, Any], node: dict[str, Any]) -> list[str]:
    """Stars visible in the palace and its opposite/trine palaces, including empty-palace borrowing."""
    node_by_palace = {str(p["palace"]): p for p in state.get("palaces") or []}
    rel = state.get("relations", {}).get(node["palace"]) or {}
    targets = [node["palace"]]
    for pname in list(rel.get("opposite") or []) if isinstance(rel.get("opposite"), list) else [rel.get("opposite")]:
        if pname:
            targets.append(str(pname))
    for pname in rel.get("trines") or []:
        targets.append(str(pname))
    names: set[str] = set()
    for pname in targets:
        target = node_by_palace.get(pname)
        if not target:
            continue
        direct = [str(s.get("name")) for s in target.get("stars") or [] if s.get("name")]
        names.update(direct)
        if not target.get("main_stars"):
            for star in target.get("borrowed_stars") or []:
                if star.get("name"):
                    names.add(str(star["name"]))
    return sorted(names)


def _palace_view(node: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    return {
        "palace": node["palace"],
        "branch": node["branch"],
        "stem": node.get("stem"),
        "natal_palace": node.get("natal_palace"),
        "is_ming": bool(node.get("is_ming")),
        "is_natal_ming": bool(node.get("is_natal_ming")),
        "is_shen_branch": bool(node.get("is_shen_branch")),
        "main_stars": [
            {
                "name": s.get("name"),
                "brightness": s.get("brightness"),
                "sihua": list(s.get("sihua") or []),
                "natal_sihua": list(s.get("natal_sihua") or []),
            }
            for s in node.get("main_stars") or []
        ],
        "auspicious_stars": sorted(str(s.get("name")) for s in node.get("auxiliary_stars") or []),
        "malefic_stars": sorted(str(s.get("name")) for s in node.get("malefic_stars") or []),
        "sihua_stars": [
            {
                "name": s.get("name"),
                "category": s.get("category"),
                "brightness": s.get("brightness"),
                "sihua": list(s.get("sihua") or []),
                "natal_sihua": list(s.get("natal_sihua") or []),
            }
            for s in node.get("stars") or []
            if isinstance(s, dict) and (s.get("sihua") or s.get("natal_sihua"))
        ],
        "other_star_count": len(node.get("other_stars") or []),
        "borrowed_from": copy.deepcopy(node.get("borrowed_from")),
        "borrowed_star_names": sorted(str(s.get("name")) for s in node.get("borrowed_stars") or []),
        "relations": copy.deepcopy((state.get("relations") or {}).get(node["palace"])),
        "visible_star_names": _visible_star_names(state, node),
    }


GENERIC_REFERENCE_PATTERNS = (
    "十四顆正曜",
    "十四正曜",
    "構成星盤星系組合的基礎",
    "既為一宮之主星，亦喜朝拱之百官",
    "屬中天陰水之星",
    "為中天星系之一",
    "中天星系之一",
)
ABSOLUTE_REFERENCE_PATTERNS = (
    "仍易被夫婿拋棄",
    "主早寡",
    "早寡",
    "偏房妾侍",
    "忍為偏房",
    "必主",
    "必定",
    "必然",
)


def _is_generic_reference(text: str) -> bool:
    if any(token in text for token in GENERIC_REFERENCE_PATTERNS):
        return True
    return any(token in text for token in ABSOLUTE_REFERENCE_PATTERNS)


def _state_reference_chart(chart: dict[str, Any], state: dict[str, Any], layer: str) -> dict[str, Any]:
    """Build a natal-shaped chart from the transformed state for current-layer reference lookup."""
    palaces: list[dict[str, Any]] = []
    relations_by_branch: dict[str, dict[str, Any]] = {}
    for node in state.get("palaces") or []:
        stars = [
            {
                "name": star.get("name"),
                "category": star.get("category"),
                "brightness": star.get("brightness"),
            }
            for star in node.get("stars") or []
            if isinstance(star, dict) and star.get("name")
        ]
        palaces.append({
            "palace": node["palace"],
            "branch": node["branch"],
            "stem": node.get("stem"),
            "stars": stars,
            "is_ming": bool(node.get("is_ming")),
            "is_shen": bool(node.get("is_shen_branch")),
        })
        rel = node.get("relations") if isinstance(node.get("relations"), dict) else {}
        relations_by_branch[str(node["branch"])] = {
            "opposite": rel.get("opposite"),
            "trines": list(rel.get("trines") or []),
            "neighbors": list(rel.get("neighbors") or []),
            "sanfang_sizheng": list(rel.get("sanfang_sizheng") or []),
        }
    return {
        "schema_version": chart.get("schema_version"),
        "ruleset_version": chart.get("ruleset_version"),
        "palaces": palaces,
        "relations": relations_by_branch,
        "sihua": dict((state.get("sihua") or {}).get("active") or {}),
        "ming_branch": (state.get("anchors") or {}).get("layer_ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "pan_type": chart.get("pan_type"),
        "pan_metadata": copy.deepcopy(chart.get("pan_metadata") or {}),
        "birth": copy.deepcopy(chart.get("birth") or {}),
        "chart_metadata": copy.deepcopy(chart.get("chart_metadata") or {}),
        "_reference_lookup_layer": layer,
    }


def _evidence_summary(evidence: Any) -> list[str]:
    out: list[str] = []
    for item in evidence if isinstance(evidence, list) else []:
        if not isinstance(item, dict) or item.get("status") != "matched":
            continue
        fact = str(item.get("fact") or "")
        op = str(item.get("op") or "")
        expected = item.get("expected")
        actual = item.get("actual")
        borrowed = item.get("borrowed_from") or []
        text = f"{fact} {op} {expected!r}"
        if borrowed and "visible" not in fact:
            text += f" (borrowed_from={borrowed})"
        out.append(text)
    return out


def _neighbor_flanking_valid(
    target_state: dict[str, Any],
    palace_name: str,
    expected_values: list[str],
) -> bool:
    """When a rule requires multiple stars in relation_stars.neighbors, verify they are not all in one neighbor."""
    if len(expected_values) < 2:
        return True
    node_by_palace = {str(p["palace"]): p for p in target_state.get("palaces") or []}
    focus = node_by_palace.get(palace_name)
    if not focus:
        return False
    relations = (target_state.get("relations") or {}).get(palace_name) or {}
    neighbor_names = [str(x) for x in relations.get("neighbors") or []]
    neighbor_star_sets: list[set[str]] = []
    for nname in neighbor_names:
        nnode = node_by_palace.get(nname)
        if not nnode:
            neighbor_star_sets.append(set())
            continue
        neighbor_star_sets.append({str(x.get("name")) for x in nnode.get("stars") or [] if x.get("name")})
    present_indices: set[int] = set()
    for val in expected_values:
        found = {idx for idx, stars in enumerate(neighbor_star_sets) if val in stars}
        if not found:
            return False
        present_indices.update(found)
    # Flanking requires the neighbor stars to span both adjacent palaces, not all in a single neighbor.
    return len(present_indices) >= 2


def _reference_patterns(
    chart: dict[str, Any],
    target_state: dict[str, Any],
    layer: str,
    focus: set[str],
    max_references: int,
) -> list[dict[str, Any]]:
    ruleset = index_mod.load_ruleset_from_index()
    errors = __import__("scripts.inference.ruleset", fromlist=["validate_ruleset"]).validate_ruleset(ruleset)
    if errors:
        raise YishuReasoningError("ruleset validation failed: " + "; ".join(errors[:3]))
    rules_by_id = {
        str(r.get("rule_id")): r
        for r in ruleset.rules
        if isinstance(r, dict) and r.get("rule_id")
    }
    lookup_chart = _state_reference_chart(chart, target_state, layer)
    evaluation = evaluate_rules(lookup_chart, ruleset, include_draft=False)
    refs: list[dict[str, Any]] = []
    seen_text: set[str] = set()
    for result in evaluation.get("results", []):
        if not isinstance(result, dict) or result.get("scope") != "natal" or result.get("status") != "matched":
            continue
        rule = rules_by_id.get(str(result.get("rule_id")))
        if not rule or is_structural_condition(rule.get("condition")):
            continue
        ev_palaces = _evidence_palaces(result.get("evidence"))
        if focus != set(PALACE_ORDER) and ev_palaces and not (ev_palaces & focus):
            continue
        text = str((result.get("conclusion") or {}).get("summary") or "").strip()
        if not text or _is_generic_reference(text):
            continue
        # Some textual rules require a same-palace paired-bad-star trigger; visible_stars includes sanfang,
        # so verify the pair is actually co-located before treating as reference.
        if ev_palaces:
            node_by_palace = {str(p["palace"]): p for p in target_state.get("palaces") or []}
            direct_names_by_palace = {
                pn: {str(s.get("name")) for s in (node_by_palace.get(pn) or {}).get("stars") or [] if s.get("name")}
                for pn in ev_palaces
            }
            def _pair_present(a: str, b: str) -> bool:
                return any({a, b} <= names for names in direct_names_by_palace.values())
            if "擎羊遇鈴星" in text and not _pair_present("擎羊", "鈴星"):
                continue
            if "陀羅遇火星" in text and not _pair_present("陀羅", "火星"):
                continue
        key = normalize_text(text)
        if key in seen_text:
            continue
        # Require at least one matched star/palace predicate rather than an empty context match.
        matched_evidence = [
            item for item in result.get("evidence") or []
            if isinstance(item, dict) and item.get("status") == "matched"
        ]
        if not matched_evidence:
            continue
        if not any(str(item.get("fact") or "").startswith("palace.") for item in matched_evidence):
            # layer/pan-only references cannot anchor a palace tendency by themselves
            continue
        # Validate multi-value neighbor requirements (e.g. 財蔭夾印) as flanking both neighbors.
        neighbor_groups: dict[str, list[str]] = {}
        for item in matched_evidence:
            fact = str(item.get("fact") or "")
            if fact.endswith("relation_stars.neighbors"):
                parts = fact.split(".")
                if len(parts) >= 2:
                    neighbor_groups.setdefault(parts[1], []).append(str(item.get("expected")))
        if any(
            not _neighbor_flanking_valid(target_state, pname, vals)
            for pname, vals in neighbor_groups.items()
            if len(vals) >= 2
        ):
            continue
        seen_text.add(key)
        rid = str(result.get("rule_id"))
        knowledge_refs = [r for r in (result.get("knowledge_refs") or []) if isinstance(r, dict)]
        citations = sorted({f"[{rid}]"} | {
            f"[{r['entry_id']}/{cid}]"
            for r in knowledge_refs
            for cid in (r.get("claim_ids") or [])[:1]
            if r.get("entry_id") and cid
        })
        refs.append({
            "rule_id": rid,
            "role": "xiang_reference_only",
            "do_not_use_as_conclusion": True,
            "reference_scope": "current_layer",
            "scope_note": (
                "evaluated_against_natal_base_state"
                if layer == "natal"
                else "evaluated_against_current_transformed_state"
            ),
            "reference_pattern": text,
            "modality": result.get("modality"),
            "evidence": _compact_evidence(result.get("evidence")),
            "evidence_summary": _evidence_summary(result.get("evidence")),
            "predicate_count": len(result.get("evidence") or []),
            "knowledge_refs": copy.deepcopy(knowledge_refs),
            "citations": citations,
        })
    refs.sort(key=lambda x: (-int(x["predicate_count"]), x["rule_id"]))
    return refs[:max_references]

RELATION_LABELS = {
    "opposite": "對宮會照",
    "trines": "三合會照",
    "neighbors": "鄰宮（非三方四正會照）",
    "sanfang_sizheng": "三方四正會照",
}


def _relation_pairs(state: dict[str, Any], node: dict[str, Any]) -> list[tuple[str, str]]:
    relations = state["relations"].get(node["palace"]) or {}
    targets: list[tuple[str, str]] = []
    for rel in ("opposite", "trines", "neighbors"):
        for pname in relations.get(rel) or []:
            if isinstance(pname, str) and pname != node["palace"]:
                targets.append((rel, pname))
    # Keep deterministic ordering: opposite, trines, neighbors.
    order = {"opposite": 0, "trines": 1, "neighbors": 2}
    picked: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for rel, pname in sorted(set(targets), key=lambda x: (order.get(x[0], 9), x[1])):
        if (rel, pname) not in seen:
            seen.add((rel, pname))
            picked.append((rel, pname))
    return picked


def _star_sihua_summary(star: dict[str, Any], layer: str) -> str:
    parts: list[str] = []
    active = list(star.get("sihua") or [])
    natal = list(star.get("natal_sihua") or [])
    if active:
        parts.append("本層四化：" + "/".join(active))
    if layer != "natal" and natal:
        parts.append("生年繼承：" + "/".join(natal))
    return ("；" + "；".join(parts)) if parts else ""


def _relation_context(state: dict[str, Any], node: dict[str, Any], layer: str) -> list[str]:
    node_by_name = {str(p["palace"]): p for p in state["palaces"]}
    out: list[str] = []
    for rel, pname in _relation_pairs(state, node):
        other = node_by_name.get(pname)
        if not other:
            continue
        label = RELATION_LABELS[rel]
        mains = "、".join(
            f"{s.get('name')}({s.get('brightness') or '—'}){_star_sihua_summary(s, layer)}"
            for s in other.get("main_stars") or []
        ) or (
            f"空宮借對宮{other['borrowed_from'].get('palace')}："
            + "、".join(
                f"{s.get('name')}{_star_sihua_summary(s, layer)}"
                for s in (other.get("borrowed_stars") or [])[:6]
            )
            if other.get("borrowed_from") else "空宮"
        )
        aux_names = [str(x.get("name")) for x in other.get("auxiliary_stars") or [] if x.get("name")]
        mal_names = [str(x.get("name")) for x in other.get("malefic_stars") or [] if x.get("name")]
        detail = f"{mains}"
        if aux_names:
            detail += "；輔佐：" + "、".join(aux_names)
        if mal_names:
            detail += "；煞曜：" + "、".join(mal_names)
        out.append(f"{label} {pname}（{other.get('branch')}）：{detail}")
    return out


def _related_sihua_triggers(
    state: dict[str, Any],
    node: dict[str, Any],
    layer: str,
) -> list[dict[str, Any]]:
    node_by_name = {str(p["palace"]): p for p in state["palaces"]}
    out: list[dict[str, Any]] = []
    for rel, pname in _relation_pairs(state, node):
        other = node_by_name.get(pname)
        if not other:
            continue
        via_borrow = None
        if other.get("main_stars"):
            stars_iter = other.get("stars") or []
        elif other.get("borrowed_from"):
            via_borrow = other["borrowed_from"].get("palace")
            stars_iter = other.get("borrowed_stars") or []
        else:
            stars_iter = []
        for star in stars_iter:
            active_types = list(star.get("sihua") or [])
            natal_types = list(star.get("natal_sihua") or [])
            if layer == "natal":
                inherited = []
            else:
                inherited = [] if natal_types == active_types else natal_types
            if active_types or inherited:
                rec = {
                    "relation": rel,
                    "relation_label": RELATION_LABELS[rel],
                    "is_sanfang": rel in {"opposite", "trines"},
                    "palace": pname,
                    "branch": other.get("branch"),
                    "star": star.get("name"),
                    "sihua": active_types,
                    "inherited_sihua": inherited,
                }
                if via_borrow:
                    rec["via_borrow_from"] = via_borrow
                out.append(rec)
    return out


def _build_tendencies(
    target_state: dict[str, Any],
    layer: str,
    focus_palaces: list[str],
    interactions: list[dict[str, Any]],
    flow_stars: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    int_by_palace = {str(x["palace"]): x for x in interactions}
    tendencies: list[dict[str, Any]] = []
    branches: list[dict[str, Any]] = []
    node_by_name = {str(p["palace"]): p for p in target_state["palaces"]}
    branch_to_palace = {str(p["branch"]): str(p["palace"]) for p in target_state["palaces"]}
    flow_by_branch: dict[str, list[str]] = {}
    for key, info in (flow_stars or {}).items():
        if isinstance(info, dict) and info.get("branch"):
            flow_by_branch.setdefault(str(info["branch"]), []).append(str(key))
    branch_counter = 0
    for pname in focus_palaces:
        node = node_by_name[pname]
        active_sihua = [
            {"star": s.get("name"), "types": list(s.get("sihua") or [])}
            for s in node.get("stars") or [] if s.get("sihua")
        ]
        inherited_sihua = [] if layer == "natal" else [
            {"star": s.get("name"), "types": list(s.get("natal_sihua") or [])}
            for s in node.get("stars")
            if s.get("natal_sihua") and list(s.get("natal_sihua") or []) != list(s.get("sihua") or [])
        ]
        related_triggers = _related_sihua_triggers(target_state, node, layer)
        relation_context = _relation_context(target_state, node, layer)
        main_desc = "、".join(
            f"{s.get('name')}({s.get('brightness') or '—'}{_star_sihua_summary(s, layer)})"
            for s in node.get("main_stars") or []
        ) or "空宮"
        triggers: list[str] = [f"本宮主星：{main_desc}"]
        aus = sorted(str(s.get("name")) for s in node.get("auxiliary_stars") or [])
        mal = sorted(str(s.get("name")) for s in node.get("malefic_stars") or [])
        if aus:
            triggers.append("輔佐：" + "、".join(aus))
        if mal:
            triggers.append("煞曜：" + "、".join(mal))
        if node.get("borrowed_from"):
            borrowed_names = "、".join(sorted(str(s.get("name")) for s in node.get("borrowed_stars") or []))
            triggers.append(f"空宮借對宮{node['borrowed_from']['palace']}全部星系：{borrowed_names}")
        if active_sihua:
            triggers.append("本層四化動因：" + "、".join(
                f"{x['star']}({'／'.join(x['types'])})" for x in active_sihua
            ))
        if inherited_sihua:
            triggers.append("生年四化繼承：" + "、".join(
                f"{x['star']}({'／'.join(x['types'])})" for x in inherited_sihua
            ))
        triggers.extend("關係：" + ctx for ctx in relation_context)
        for rel in related_triggers:
            sihua_desc = []
            if rel["sihua"]:
                sihua_desc.append("本層" + "/".join(rel["sihua"]))
            if rel["inherited_sihua"]:
                sihua_desc.append("生年繼承" + "/".join(rel["inherited_sihua"]))
            borrow_note = f"（借自{rel['via_borrow_from']}）" if rel.get("via_borrow_from") else ""
            triggers.append(
                f"{rel['relation_label']} {rel['palace']}{borrow_note} 見 {rel['star']}（{'；'.join(sihua_desc)}）"
            )
        if pname in int_by_palace:
            inter = int_by_palace[pname]
            triggers.append(
                "互涉：" + str(inter.get("type")) + "；吉=" + "、".join(inter.get("auspicious") or [])
                + "；煞／忌=" + "、".join(inter.get("malefic") or [])
                + ("；flags=" + "、".join(inter.get("flags") or []) if inter.get("flags") else "")
            )
        cond: list[str] = []
        if node.get("borrowed_from"):
            cond.append("本宮無正曜：須先借對宮全部星系，再看借入後之星系互涉")
        if aus:
            cond.append("本宮見輔佐：" + "、".join(aus) + "；須與四化／煞曜權衡，不能單取吉曜")
        if mal:
            cond.append("本宮見煞曜：" + "、".join(mal) + "；優先檢查沖破、壓力與反覆，不可忽略制化")
        for x in active_sihua:
            for typ in x["types"]:
                if typ == "化祿":
                    cond.append(f"{x['star']}化祿入宮：先觀察資源／助力條件是否成立，再看有無煞忌或沖破")
                elif typ == "化權":
                    cond.append(f"{x['star']}化權入宮：先觀察權責／主導條件；遇煞忌或沖則須權衡反覆")
                elif typ == "化科":
                    cond.append(f"{x['star']}化科入宮：先觀察名聲／文書／認可條件；不能單憑化科直斷吉")
                elif typ == "化忌":
                    cond.append(f"{x['star']}化忌入宮：優先檢查阻滯、牽制、牽掛或消耗；見制化／吉曜可緩和")
        for x in inherited_sihua:
            for typ in x["types"]:
                cond.append(f"生年{x['star']}{typ}由本命承載至此宮：須與本層星曜／四化疊加權衡，不可只看本層四化")
        for rel in related_triggers:
            label = rel["relation_label"]
            via = f"（借自{rel['via_borrow_from']}）" if rel.get("via_borrow_from") else ""
            if rel["is_sanfang"]:
                if "化忌" in rel["sihua"]:
                    cond.append(f"{label} {rel['palace']}{via} 見 {rel['star']}化忌：三方／對宮之忌會照本宮，須與本宮主象互涉，不可當背景忽略")
                elif rel["sihua"]:
                    cond.append(f"{label} {rel['palace']}{via} 見 {rel['star']}{'/'.join(rel['sihua'])}：會照本宮，須與本宮旺陷／煞曜權衡")
                if rel["inherited_sihua"]:
                    cond.append(
                        f"{label} {rel['palace']}{via} 見 {rel['star']}生年繼承{'/'.join(rel['inherited_sihua'])}："
                        "會照本宮但屬生年背景，須與本層動因分開權衡"
                    )
            else:
                if rel["sihua"] or rel["inherited_sihua"]:
                    desc_parts = []
                    if rel["sihua"]:
                        desc_parts.append("本層" + "/".join(rel["sihua"]))
                    if rel["inherited_sihua"]:
                        desc_parts.append("生年繼承" + "/".join(rel["inherited_sihua"]))
                    cond.append(
                        f"鄰宮 {rel['palace']}{via} 見 {rel['star']}（{'；'.join(desc_parts)}）："
                        "只屬相鄰影響，不是三方四正會照，力度較弱，須先以三方四正主象為準"
                    )
        if pname in int_by_palace:
            cond.append("吉煞互涉並見：須按同宮／會照強弱及四化歸屬權衡，不能只取單邊")
        if len(mal) >= 2:
            cond.append("煞曜聚集：變動與壓力因素較多，須留意沖破與反覆")
        # integrate flow stars into current-layer triggers and conditions
        if layer != "natal" and flow_by_branch:
            own_flow = sorted(flow_by_branch.get(str(node["branch"]), []))
            if own_flow:
                triggers.append("流曜同宮：" + "、".join(own_flow))
                cond.append(
                    "流曜 " + "、".join(own_flow) + " 同落本宮：作時間觸發，須與主星旺陷、生年／本層四化及煞曜權衡，不可單憑流曜成斷"
                )
            for rel, rel_pname in _relation_pairs(target_state, node):
                other = node_by_name.get(rel_pname)
                if not other:
                    continue
                r_flow = sorted(flow_by_branch.get(str(other.get("branch")), []))
                if not r_flow:
                    continue
                labels = "、".join(r_flow)
                if rel in {"opposite", "trines"}:
                    triggers.append(f"{RELATION_LABELS[rel]}流曜：{rel_pname} 見 {labels}")
                    cond.append(f"{RELATION_LABELS[rel]} {rel_pname} 見流曜 {labels}：屬三方四正時間會照，須與本宮主象共同權衡")
                else:
                    triggers.append(f"鄰宮流曜：{rel_pname} 見 {labels}（非三方四正會照）")
                    cond.append(f"鄰宮 {rel_pname} 見流曜 {labels}：只屬相鄰影響，不是三方四正會照，力度較弱")
        # explicitly note when current-layer sihua do not directly touch focus/sanfang
        sanfang_active = any(
            rel["is_sanfang"] and rel["sihua"] for rel in related_triggers
        )
        if layer != "natal" and not active_sihua and not sanfang_active:
            triggers.append("本層四化不直接落入本宮或三方四正")
            cond.append(
                "本層四化（祿權科忌）未落本宮三方四正：本年直接四化動因不在本宮，須以生年繼承四化、流曜、借星及鄰宮影響權衡"
            )
        # explicitly note sihua outside focus/sanfang/neighbors (all layers)
        rel_names = set()
        for rel, rel_pname in _relation_pairs(target_state, node):
            rel_names.add(rel_pname)
        focus_and_related = {pname} | rel_names
        # Borrowed stars in related palaces inherit the source palace's sihua influence.
        for rel_pname in list(rel_names):
            other_rel = node_by_name.get(rel_pname)
            if other_rel and other_rel.get("borrowed_from"):
                borrowed_palace = other_rel["borrowed_from"].get("palace")
                if borrowed_palace:
                    focus_and_related.add(str(borrowed_palace))
        positions = (target_state.get("sihua") or {}).get("positions") or {}
        outside = []
        for typ in ("化祿", "化權", "化科", "化忌"):
            pos = positions.get(typ)
            if isinstance(pos, dict) and pos.get("palace") not in focus_and_related:
                outside.append(f"{typ}@{pos.get('palace')}（{pos.get('branch')}）")
        if outside:
            triggers.append("本層四化落於本宮三方四正及鄰宮之外：" + "、".join(outside))
            cond.append(
                "本層四化落於本宮三方四正及鄰宮之外者（" + "、".join(outside)
                + "）：只屬全盤背景，不直接入本宮權衡"
            )
        if layer != "natal":
            # inherited natal sihua that fall outside focus/sanfang/neighbors
            natal_map = (target_state.get("sihua") or {}).get("natal") or {}
            star_to_palace: dict[str, tuple[str, str]] = {}
            for pnode in target_state.get("palaces") or []:
                for star in pnode.get("stars") or []:
                    sname = str(star.get("name"))
                    if sname:
                        star_to_palace[sname] = (str(pnode.get("palace")), str(pnode.get("branch")))
            natal_outside = []
            for typ in ("化祿", "化權", "化科", "化忌"):
                star_name = natal_map.get(typ)
                if not isinstance(star_name, str) or not star_name:
                    continue
                loc = star_to_palace.get(star_name)
                if loc and loc[0] not in focus_and_related:
                    natal_outside.append(f"{typ}@{loc[0]}（{loc[1]}，{star_name}）")
            if natal_outside:
                triggers.append("生年四化落於本宮三方四正及鄰宮之外：" + "、".join(natal_outside))
                cond.append(
                    "生年四化落於本宮三方四正及鄰宮之外者（" + "、".join(natal_outside)
                    + "）：只屬生年全盤背景，不直接入本宮權衡"
                )
            # non-neighbor flow stars are background only
            related_branches = {str(node["branch"])}
            for rel, rel_pname in _relation_pairs(target_state, node):
                other = node_by_name.get(rel_pname)
                if other:
                    related_branches.add(str(other.get("branch")))
            outside_flow = sorted(
                key for key, info in (flow_stars or {}).items()
                if isinstance(info, dict) and str(info.get("branch")) not in related_branches
            )
            if outside_flow:
                triggers.append("非本宮三方四正／非鄰宮流曜（只作背景）：" + "、".join(outside_flow))
                cond.append(
                    "非本宮三方四正／非鄰宮流曜（" + "、".join(outside_flow)
                    + "）：只屬全盤背景，不直接入本宮條件"
                )
        # main star brightness conditions
        brightness_terms = [
            f"{s.get('name')}{s.get('brightness')}"
            for s in node.get("main_stars") or []
            if s.get("brightness")
        ]
        if brightness_terms:
            cond.append(
                "主星旺陷：" + "、".join(brightness_terms)
                + "；廟旺者象力較能發揮，陷弱者須看三方四正吉化、借星與制化扶持"
            )
        if relation_context:
            cond.append(
                "宮位關係：" + "；".join(relation_context)
                + "；此為本宮三方四正／鄰宮條件背景，須與主星旺陷、四化及互涉共同權衡"
            )
        # explicit weighting for malefic / weak main stars in sanfang relations
        for rel, rel_pname in _relation_pairs(target_state, node):
            if rel not in {"opposite", "trines", "neighbors"}:
                continue
            other = node_by_name.get(rel_pname)
            if not other:
                continue
            tag = f"{RELATION_LABELS[rel]} {rel_pname}"
            if other.get("borrowed_from"):
                tag += f"（借自{other['borrowed_from'].get('palace')}）"
            if not other.get("main_stars") and other.get("borrowed_from"):
                star_source = other.get("borrowed_stars") or []
            else:
                star_source = other.get("stars") or []
            rel_mal = sorted(
                str(x.get("name")) for x in star_source
                if x.get("name") and x.get("category") == "煞曜"
            )
            rel_weak = sorted(
                f"{x.get('name')}({x.get('brightness')})"
                for x in star_source
                if x.get("category") == "主曜" and x.get("brightness") in {"陷", "弱"}
            )
            if rel_mal or rel_weak:
                pieces = []
                if rel_weak:
                    pieces.append("主星弱陷：" + "、".join(rel_weak))
                if rel_mal:
                    pieces.append("煞曜：" + "、".join(rel_mal))
                if rel == "neighbors":
                    cond.append(
                        f"{tag} 見 {'；'.join(pieces)}：只屬相鄰影響，不是三方四正會照，力度較弱，須先以三方四正主象為準"
                    )
                else:
                    cond.append(
                        f"{tag} 見 {'；'.join(pieces)}：會照本宮，須納入條件權衡，不可只取本宮單邊吉凶"
                    )
        if not cond:
            cond.append("未見強烈單邊動因：傾向由主星、旺陷、關係與象例共同決定，不可單句直斷")
        counter = [
            "若同宮吉煞互涉或四化重疊，結論須以互涉後之整體象為準",
            "若現實事件與此象不符，狀態只可記為 unknown／insufficient，不可硬套",
        ]
        if pname in int_by_palace:
            counter.append("吉凶並見時，不可只取吉曜或煞曜單邊條文")
        own_flow_syn = sorted(flow_by_branch.get(str(node["branch"]), [])) if layer != "natal" else []
        synthesis = (
            f"本宮主星 {main_desc}；"
            + ("本層四化 " + "、".join(f"{x['star']}{'/'.join(x['types'])}" for x in active_sihua) + "；" if active_sihua else "")
            + ("生年四化繼承 " + "、".join(f"{x['star']}{'/'.join(x['types'])}" for x in inherited_sihua) + "；" if inherited_sihua else "")
            + ("流曜同宮 " + "、".join(own_flow_syn) + "；" if own_flow_syn else "")
            + ("互涉 " + "、".join((int_by_palace[pname].get("flags") or [int_by_palace[pname].get("type", "互涉")])) + "；" if pname in int_by_palace else "")
            + "以上只作條件傾向，須與反條件及事件資料核對。"
        )
        tendencies.append({
            "palace": pname,
            "branch": node["branch"],
            "trigger_factors": triggers,
            "conditional_tendencies": cond,
            "counter_conditions": counter,
            "synthesis": synthesis,
            "evidence_facts": [
                f"palace.{pname}.main_stars",
                f"palace.{pname}.stars",
                f"palace.{pname}.branch",
            ],
        })
        own_flow_branch = sorted(flow_by_branch.get(str(node["branch"]), [])) if layer != "natal" else []
        if pname in int_by_palace or active_sihua or inherited_sihua or related_triggers or node.get("borrowed_from") or own_flow_branch:
            branch_counter += 1
            interaction = int_by_palace.get(pname)
            branches.append({
                "branch_id": f"B{branch_counter:02d}",
                "palace": pname,
                "condition": "若本層動因、會照與互涉因素同時成立且無強力制化",
                "then": f"{pname}之象傾向由動因主導，须結合旺陷、對宮與三方共同判斷",
                "else": "若見制化、吉曜扶持或動因落空，則此象減弱或轉為待觀察",
                "evidence": interaction.get("flags", []) if interaction else [f"active_sihua@{pname}"],
                "uncertainty": "需事件資料驗證，不能由單一象直斷",
            })
    return tendencies, branches

def _flow_star_interactions(
    state: dict[str, Any],
    focus_palaces: list[str],
    flow_stars: dict[str, Any],
) -> list[dict[str, Any]]:
    if not flow_stars:
        return []
    node_by_name = {str(p["palace"]): p for p in state.get("palaces") or []}
    branch_to_palace = {str(p["branch"]): str(p["palace"]) for p in state.get("palaces") or []}
    by_branch: dict[str, list[str]] = {}
    for key, info in flow_stars.items():
        if isinstance(info, dict) and info.get("branch"):
            by_branch.setdefault(str(info["branch"]), []).append(str(key))
    out: list[dict[str, Any]] = []
    for pname in focus_palaces:
        node = node_by_name.get(pname)
        if not node:
            continue
        relations = state.get("relations", {}).get(pname) or {}
        relation_branches: list[tuple[str, str, str]] = [("same_palace", "同宮", str(node["branch"]))]
        def _add_relation_branches(rel_key: str, rel_label: str, values: Any) -> None:
            items = values if isinstance(values, list) else [values]
            for v in items:
                if not v:
                    continue
                other = node_by_name.get(str(v))
                if other and other.get("branch"):
                    relation_branches.append((rel_key, rel_label, str(other["branch"])))
        _add_relation_branches("opposite", "對宮會照", relations.get("opposite"))
        _add_relation_branches("trines", "三合會照", relations.get("trines") or [])
        _add_relation_branches("neighbors", "鄰宮（非三方四正會照）", relations.get("neighbors") or [])
        for rkey, label, branch in relation_branches:
            names = sorted(by_branch.get(branch, []))
            if not names:
                continue
            out.append({
                "focus_palace": pname,
                "relation": rkey,
                "relation_label": label,
                "branch": branch,
                "palace": branch_to_palace.get(branch),
                "flow_stars": names,
            })
    return out



def build_reasoning_trace(
    chart: dict[str, Any],
    *,
    layer: str = "natal",
    palace: str | None = None,
    topic: str | None = None,
    question: str | None = None,
    max_references: int = 24,
) -> dict[str, Any]:
    if not isinstance(max_references, int) or isinstance(max_references, bool) or max_references < 1:
        raise YishuReasoningError("max_references must be positive integer")
    if palace is not None and palace not in PALACE_ORDER:
        raise YishuReasoningError(f"Invalid --palace: {palace!r}")
    resolved_topic = _resolve_topic(topic) if topic is not None else None
    if palace is not None and resolved_topic is not None:
        if palace not in TOPIC_PALACES[resolved_topic]:
            raise YishuReasoningError(f"--palace {palace!r} is not in topic {resolved_topic!r}")
        focus_palaces = [palace]
    elif palace is not None:
        focus_palaces = [palace]
    elif resolved_topic is not None:
        focus_palaces = list(TOPIC_PALACES[resolved_topic])
    else:
        focus_palaces = list(PALACE_ORDER)
    try:
        bundle = build_transform_bundle(chart, layer=layer)
    except Exception as exc:  # noqa: BLE001
        raise YishuReasoningError(str(exc)) from exc
    bundle_errors = validate_transform_bundle(bundle)
    if bundle_errors:
        raise YishuReasoningError("invalid transform bundle: " + "; ".join(bundle_errors[:3]))
    base_state = bundle["base_state"]
    target_state = bundle["state"]
    ops = {str(op["operator"]): op for op in bundle["operators"]}
    interactions = list(ops["interactions"]["after"])
    focus_interactions = [
        x for x in interactions if str(x.get("palace")) in focus_palaces
    ]
    references = _reference_patterns(chart, target_state, layer, set(focus_palaces), max_references)
    flow_stars = copy.deepcopy(ops["liuyao"]["after"])
    tendencies, branches = _build_tendencies(
        target_state, layer, focus_palaces, focus_interactions, flow_stars
    )
    focus_visible_stars: set[str] = set()
    for pname in focus_palaces:
        node = next((x for x in target_state["palaces"] if x["palace"] == pname), None)
        if node:
            focus_visible_stars.update(_visible_star_names(target_state, node))
    focus_palace_set = set(focus_palaces)
    visible_pairs = [
        x for x in ops["pairs"]["after"]
        if (set(x.get("palaces") or []) & focus_palace_set)
        or (set(x.get("pair") or []) and set(x.get("pair") or []) <= focus_visible_stars)
        or focus_palaces == list(PALACE_ORDER)
    ]
    focus_flow_interactions = _flow_star_interactions(target_state, focus_palaces, flow_stars)

    methods = load_methods()
    principles = [
        {
            "method_id": m["method_id"],
            "name": m["name"],
            "stage": m["stage"],
            "instruction": m["instruction"],
            "citations": list(m["citations"]),
        }
        for m in methods
    ]
    layer_meta = target_state["layer_metadata"]
    if layer == "natal":
        timing_clues = [{
            "kind": "natal_scope",
            "value": "本命盤為本象；未指定大限／流年等時間層，不能直接推應期",
        }]
    else:
        timing_clues = [{
            "kind": layer,
            "layer_metadata": copy.deepcopy(layer_meta),
            "ming_branch": target_state["anchors"]["layer_ming_branch"],
            "active_sihua_positions": copy.deepcopy(target_state["sihua"]["positions"]),
        }]
    uncertainties = [
        "Textual entries/assertions/compiled rules are xiang_reference_only, not inference proof.",
        "Transformation trace is a conditional structural reading, not deterministic destiny; require real event data to validate.",
        "No concrete event outcomes are attached to this trace; unsupported branches must remain unknown／insufficient.",
        "Missing temporal layers cannot be inferred; cast chart with query for requested layer first.",
        "If birth time／place precision is limited, higher-order time triggers remain uncertain.",
    ]
    if not focus_interactions and not focus_flow_interactions:
        if layer == "natal":
            uncertainties.append("No direct auspicious/malefic interaction detected in focus palaces; natal layer does not add flow stars; tendencies remain weak.")
        else:
            uncertainties.append("No direct auspicious/malefic interaction or flow-star interaction detected in focus palaces; tendencies remain weak.")
    if not references:
        uncertainties.append("No textual xiang-reference pattern matched focus scope; rely on state/transform structure and report insufficiency.")

    citations_set: set[str] = set()
    for p in principles:
        citations_set.update(p["citations"])
    for r in references:
        citations_set.update(r["citations"])
    citations = sorted(citations_set)

    steps = [
        {
            "step": "理",
            "stage": "principle",
            "principles": principles,
            "statement": "先立理：斗數以理象數占為序；象為場，數為結構／節律／轉化，條文只作象例參考。",
        },
        {
            "step": "本象",
            "stage": "base_image",
            "base_layer": "natal",
            "anchors": copy.deepcopy(base_state["anchors"]),
            "focus_palaces": [
                _palace_view(next(p for p in base_state["palaces"] if p["palace"] == pn), base_state)
                for pn in focus_palaces
            ],
        },
        {
            "step": "動因",
            "stage": "triggers",
            "transforms": copy.deepcopy(bundle["operators"]),
            "transform_validation": "ok",
            "baseline_only": layer == "natal",
            "layer_note": (
                "本命層動因為立極／生年四化等基線錨定，無前後時間層差異；動態變易須以大限／流年等時間層觀察。"
                if layer == "natal"
                else f"{target_state['layer_metadata'].get('description')}作用層：動因以本命為基線，重布十二宮、四化、流曜並檢查互涉 diff。"
            ),
        },
        {
            "step": "變象",
            "stage": "transformed_image",
            "layer": layer,
            "layer_metadata": copy.deepcopy(layer_meta),
            "anchors": copy.deepcopy(target_state["anchors"]),
            "sihua": copy.deepcopy(target_state["sihua"]),
            "focus_palaces": [
                _palace_view(next(p for p in target_state["palaces"] if p["palace"] == pn), target_state)
                for pn in focus_palaces
            ],
            "borrowed_palaces": copy.deepcopy(ops["borrow"]["after"]),
            "flow_stars": copy.deepcopy(ops["liuyao"]["after"]),
        },
        {
            "step": "互涉",
            "stage": "interactions",
            "pairs": visible_pairs,
            "interactions": copy.deepcopy(focus_interactions),
            "flow_star_interactions": copy.deepcopy(focus_flow_interactions),
            "offsets": [],
        },
        {
            "step": "象例參考",
            "stage": "xiang_references",
            "policy": TEXTUAL_REFERENCE_POLICY,
            "references": copy.deepcopy(references),
        },
        {
            "step": "條件傾向",
            "stage": "conditional_tendencies",
            "tendencies": tendencies,
            "counter_conditions": [
                "若吉凶互涉力量逆轉、四化重疊改變或時層缺失，傾向須下調為條件／unknown",
                "不可把任何 xiang reference 直接當成必然斷語",
            ],
        },
        {
            "step": "應期／不確定性",
            "stage": "timing_and_uncertainty",
            "timing_clues": timing_clues,
            "uncertainties": uncertainties,
        },
    ]
    trace = {
        "schema_version": 1,
        "question": question,
        "query": {
            "layer": layer,
            "palace": palace,
            "topic": resolved_topic,
            "focus_palaces": focus_palaces,
            "max_references": max_references,
        },
        "textual_reference_policy": TEXTUAL_REFERENCE_POLICY,
        "reasoning_model": "理→本象→動因→變象→互涉→象例參考→條件傾向→應期／不確定性",
        "steps": steps,
        "branches": branches,
        "unknowns": uncertainties,
        "citations": citations,
        "limitations": [
            "This is transformation reasoning structure, not empirical accuracy proof.",
            "Xiang reference patterns cannot substitute for state transforms or actual facts.",
            "Blind tests require concrete event/outcome questions and held-out cases.",
        ],
    }
    errors = validate_reasoning_trace(trace)
    if errors:
        raise YishuReasoningError("generated trace invalid: " + "; ".join(errors[:3]))
    return trace


INVESTIGATION_STATUSES = ("candidate", "conditional", "contested", "weakened", "insufficient")
INVESTIGATION_ACTIONS = ("created", "strengthened", "weakened", "reclassified", "kept_insufficient")
INVESTIGATION_FORBIDDEN_FIELDS = ("conclusion", "verdict", "prediction", "destiny")


def _investigation_evidence_ledger(trace: dict[str, Any]) -> list[dict[str, Any]]:
    step_map = {str(s.get("step")): s for s in trace.get("steps") or [] if isinstance(s, dict)}
    trans = step_map.get("變象") or {}
    inter = step_map.get("互涉") or {}
    refs = (step_map.get("象例參考") or {}).get("references") or []
    layer = trans.get("layer")
    ledger: list[dict[str, Any]] = []

    def add(kind: str, palace: str | None, summary: str, provenance: str, facts: list[str] | None = None) -> None:
        rec: dict[str, Any] = {
            "evidence_id": f"EV{len(ledger) + 1:02d}",
            "kind": kind,
            "palace": palace,
            "summary": summary,
            "provenance": provenance,
        }
        if facts:
            rec["facts"] = list(facts)
        ledger.append(rec)

    add(
        "layer",
        None,
        f"作用層={layer}；layer_metadata={json.dumps(trans.get('layer_metadata') or {}, ensure_ascii=False, sort_keys=True)}",
        "transform.layer",
    )
    for pv in trans.get("focus_palaces") or []:
        pname = str(pv.get("palace"))
        mains = "、".join(
            f"{s.get('name')}({s.get('brightness') or '—'}"
            + (f"；本層{'/'.join(s.get('sihua') or [])}" if s.get("sihua") else "")
            + (f"；生年繼承{'/'.join(s.get('natal_sihua') or [])}" if layer != "natal" and s.get("natal_sihua") else "")
            + ")"
            for s in pv.get("main_stars") or []
        ) or "空宮"
        add("main_stars", pname, f"主星 {mains}", "state.main_stars", [f"palace.{pname}.main_stars"])
        for star in pv.get("sihua_stars") or pv.get("main_stars") or []:
            if star.get("sihua"):
                add(
                    "active_sihua",
                    pname,
                    f"{star.get('name')} 本層四化 {'、'.join(star.get('sihua') or [])}",
                    "transform.sihua",
                    [f"palace.{pname}.stars"],
                )
            if layer != "natal" and star.get("natal_sihua"):
                add(
                    "inherited_sihua",
                    pname,
                    f"{star.get('name')} 生年四化繼承 {'、'.join(star.get('natal_sihua') or [])}",
                    "state.sihua.natal",
                    [f"palace.{pname}.stars"],
                )
        if pv.get("borrowed_from"):
            add(
                "borrow",
                pname,
                f"空宮借對宮{pv['borrowed_from'].get('palace')}全部星系",
                "transform.borrow",
                [f"palace.{pname}.stars"],
            )
        if pv.get("malefic_stars"):
            add("malefic", pname, "煞曜：" + "、".join(pv.get("malefic_stars") or []), "state.malefic_stars")
    for x in inter.get("flow_star_interactions") or []:
        add(
            "flow_star_interaction",
            x.get("palace") or x.get("focus_palace"),
            f"{x.get('focus_palace')} × {x.get('relation_label')} {x.get('palace')}（{x.get('branch')}）：{'、'.join(x.get('flow_stars') or [])}",
            "transform.liuyao",
        )
    for x in inter.get("interactions") or []:
        add(
            "interaction",
            x.get("palace"),
            f"{x.get('type')}；吉={x.get('auspicious') or []}；煞／忌={x.get('malefic') or []}；flags={x.get('flags') or []}",
            "transform.interactions",
        )
    for ref in refs[:6]:
        add(
            "xiang_reference_only",
            None,
            f"[{ref.get('rule_id')}] {ref.get('reference_pattern')}",
            "trace.xiang_reference",
            [str(ref.get("role"))],
        )
    return ledger


def _sihua_direction_statement(palace: str, star: str, typ: str) -> str:
    if typ == "化祿":
        return f"{palace} 的資源／助力條件，可能先由 {star}化祿帶動；須再核對是否見煞忌沖破"
    if typ == "化權":
        return f"{palace} 的權責／主導條件，可能先由 {star}化權帶動；須再核對是否反覆或受制"
    if typ == "化科":
        return f"{palace} 的名聲／文書／認可條件，可能先由 {star}化科帶動；不可單憑化科直斷吉"
    return f"{palace} 的阻滯／牽制／消耗條件，可能先由 {star}化忌帶動；須再核對制化及吉曜是否能緩和"


def _make_hypothesis(
    hid: str,
    palace: str,
    branch: str,
    signal_key: str,
    statement: str,
    support: list[str],
    challenge: list[str],
    falsifiers: list[str],
    next_evidence: list[str],
    basis_facts: list[str],
) -> dict[str, Any]:
    return {
        "hypothesis_id": hid,
        "palace": palace,
        "branch": branch,
        "signal_kind": signal_key,
        "statement": statement,
        "status": "candidate",
        "support": list(dict.fromkeys(x for x in support if x)),
        "challenge": list(dict.fromkeys(x for x in challenge if x)),
        "falsifiers": list(dict.fromkeys(x for x in falsifiers if x)),
        "next_evidence": list(dict.fromkeys(x for x in next_evidence if x)),
        "basis_facts": list(dict.fromkeys(x for x in basis_facts if x)),
    }


def _generate_investigation_hypotheses(trace: dict[str, Any]) -> list[dict[str, Any]]:
    step_map = {str(s.get("step")): s for s in trace.get("steps") or [] if isinstance(s, dict)}
    trans = step_map.get("變象") or {}
    inter = step_map.get("互涉") or {}
    layer = trans.get("layer")
    tendencies = {
        str(t.get("palace")): t
        for t in ((step_map.get("條件傾向") or {}).get("tendencies") or [])
        if isinstance(t, dict)
    }
    inter_by_palace = {
        str(x.get("palace")): x
        for x in (inter.get("interactions") or [])
        if isinstance(x, dict)
    }
    flow_same: dict[str, list[str]] = {}
    for x in inter.get("flow_star_interactions") or []:
        if isinstance(x, dict) and x.get("relation") == "same_palace":
            flow_same.setdefault(str(x.get("focus_palace")), []).extend(str(n) for n in (x.get("flow_stars") or []))

    hypotheses: list[dict[str, Any]] = []
    for pv in trans.get("focus_palaces") or []:
        pname = str(pv.get("palace"))
        branch = str(pv.get("branch"))
        tend = tendencies.get(pname) or {}
        triggers = [str(x) for x in (tend.get("trigger_factors") or [])]
        conds = [str(x) for x in (tend.get("conditional_tendencies") or [])]
        counters = [str(x) for x in (tend.get("counter_conditions") or [])]
        basis = [str(x) for x in (tend.get("evidence_facts") or [])]
        flags = [str(x) for x in ((inter_by_palace.get(pname) or {}).get("flags") or [])]
        malefic = [str(x) for x in (pv.get("malefic_stars") or [])]
        active_by_type: dict[str, list[str]] = {}
        inherited_by_type: dict[str, list[str]] = {}
        for star in pv.get("sihua_stars") or pv.get("main_stars") or []:
            sname = str(star.get("name"))
            for typ in star.get("sihua") or []:
                active_by_type.setdefault(str(typ), []).append(sname)
            if layer != "natal":
                for typ in star.get("natal_sihua") or []:
                    inherited_by_type.setdefault(str(typ), []).append(sname)
        signals: list[dict[str, Any]] = []
        for typ in ("化祿", "化權", "化科", "化忌"):
            for star in active_by_type.get(typ, []):
                support = [t for t in triggers if typ in t or "本層四化動因" in t][:2]
                challenge = []
                if typ in {"化祿", "化權", "化科"} and (flags or malefic):
                    challenge.append("同宮見煞／互涉：" + "、".join(flags + malefic))
                if typ == "化忌" and any(("制化" in c or "吉曜" in c or "緩和" in c) for c in conds):
                    challenge.append("化忌可被制化或吉曜緩和")
                falsifier = {
                    "化祿": "若實際未見資源／助力事件，或同宮煞忌沖破，化祿假設不成立",
                    "化權": "若實際未見權責／主導事件，或遇制化反覆，化權假設不成立",
                    "化科": "若未見文書／認可事件，或科名只屬虛名，化科假設不足",
                    "化忌": "若實際未見阻滯／消耗，或見制化吉曜，化忌假設減弱",
                }[typ]
                signals.append({
                    "signal_kind": f"active_sihua:{typ}",
                    "statement": _sihua_direction_statement(pname, star, typ),
                    "support": support or [f"本層{star}{typ}入宮"],
                    "challenge": challenge,
                    "falsifier": falsifier,
                    "next_evidence": [
                        f"用實際事件結果核對 {pname} 是否出現{ {'化祿':'資源／助力','化權':'權責／主導','化科':'名聲／文書','化忌':'阻滯／消耗'}[typ] }相關變化",
                        "檢查同宮及三方四正是否有制化、吉曜或煞忌沖破",
                    ],
                })
        if inherited_by_type:
            pieces = []
            for typ in ("化祿", "化權", "化科", "化忌"):
                for star in inherited_by_type.get(typ, []):
                    pieces.append(f"{star}{typ}")
            signals.append({
                "signal_kind": "inherited_sihua",
                "statement": f"生年四化繼承（{'、'.join(pieces)}）在 {pname} 形成長期背景，與本層四化分層疊加",
                "support": [t for t in triggers if "生年四化繼承" in t][:2] or [f"生年繼承：{'、'.join(pieces)}"],
                "challenge": (["本層四化與生年繼承同時存在，須分層權衡"] if active_by_type else []),
                "falsifier": "若本層事件未反映生年背景，或本層四化反轉主象，繼承假設減弱",
                "next_evidence": [
                    f"核對 {pname} 的長期背景與目標年份事件是否一致",
                    "檢查本層四化是否有疊加、沖會或制化生年繼承",
                ],
            })
        rel_sihua = [t for t in triggers if any(k in t for k in ("對宮會照", "三合會照")) and "化" in t]
        has_active_relation_sihua = any("本層" in t for t in rel_sihua)
        own_flow = sorted(set(flow_same.get(pname, [])))
        if own_flow:
            flow_challenge = []
            if not active_by_type and not has_active_relation_sihua:
                flow_challenge.append("本層四化未直接落入本宮或三方四正，流曜缺本層四化帶動")
            signals.append({
                "signal_kind": "flow_star_same_palace",
                "statement": f"流曜（{'、'.join(own_flow)}）同落 {pname}，作為時間觸發，可能令本宮主象更易被帶動",
                "support": [f"流曜同宮：{'、'.join(own_flow)}"],
                "challenge": flow_challenge,
                "falsifier": "若流曜落宮未伴隨相應事件，或被沖破制化，時間觸發假設不成立",
                "next_evidence": [
                    f"提供目標時間範圍的具體事件資料，核對流曜 {own_flow[0]} 是否相應",
                    "檢查流曜落宮是否同時見四化、煞忌或制化",
                ],
            })
        if rel_sihua:
            rel_challenge = []
            if all("生年繼承" in t for t in rel_sihua):
                rel_challenge.append("三方四正所見多屬生年繼承背景，不等於本層四化觸發")
            elif active_by_type:
                rel_challenge.append("本宮直接四化與三方會照競爭主導")
            signals.append({
                "signal_kind": "sanfang_sihua",
                "statement": f"三方四正四化會照 {pname}，外部動因與本宮主象互涉，可能競爭主導權",
                "support": rel_sihua[:2],
                "challenge": rel_challenge,
                "falsifier": "若三方四正四化未實際參與，或會照被鄰宮／借星條件抵銷，會照假設減弱",
                "next_evidence": [
                    f"核對 {pname} 三方四正四化是否對應實際事件",
                    "比較本宮直接動因與三方會照動因何者較強",
                ],
            })
        if pv.get("borrowed_from"):
            opp = pv["borrowed_from"].get("palace")
            signals.append({
                "signal_kind": "borrow",
                "statement": f"空宮借對宮{opp}全部星系，先借後會；本宮主象不由本宮自足，須看借入星系及四化",
                "support": [f"空宮借對宮{opp}全部星系"],
                "challenge": [],
                "falsifier": "若借入星系不能解讀本宮主象，或對宮主星受制，借星假設減弱",
                "next_evidence": [
                    f"核對對宮{opp}星系與四化是否真的成為 {pname} 主象",
                    "檢查借入後是否再見煞忌或制化",
                ],
            })
        if flags or malefic:
            desc = "、".join(flags + malefic)
            signals.append({
                "signal_kind": "interaction_challenge",
                "statement": f"本宮見 {desc}，主象須先經壓力／互涉權衡，未必呈現單邊吉象",
                "support": [f"互涉／煞曜：{desc}"],
                "challenge": ["若見制化、吉曜扶持或動因落空，壓力象可減弱"],
                "falsifier": "若煞曜被制化、吉曜扶持，或實際未見壓力反覆，此假設減弱",
                "next_evidence": [
                    f"核對 {pname} 是否實際出現壓力、反覆或互涉事件",
                    "檢查是否有制化、吉曜或對宮／三合支援",
                ],
            })
        if not signals:
            signals.append({
                "signal_kind": "insufficient_direct_trigger",
                "statement": f"{pname} 未見直接四化、流曜、借星或互涉動因，現有象只足夠作背景／unknown",
                "support": [],
                "challenge": ["缺少直接動因；不可由單一星性強行推出事件"],
                "falsifier": "若補排時間層或提供事件資料後見明確動因，此不足假設改為待查",
                "next_evidence": [
                    "先補排所需大限／流年／流月 layer，或提供具體事件問題",
                    f"補充 {pname} 相關事件資料以分辨是否只是背景",
                ],
            })
        for sig in signals[:4]:
            hid = f"H{len(hypotheses) + 1:02d}"
            hypotheses.append(_make_hypothesis(
                hid=hid,
                palace=pname,
                branch=branch,
                signal_key=str(sig["signal_kind"]),
                statement=str(sig["statement"]),
                support=list(sig.get("support") or []),
                challenge=list(sig.get("challenge") or []),
                falsifiers=[str(sig["falsifier"])],
                next_evidence=list(sig.get("next_evidence") or []),
                basis_facts=basis,
            ))
    return hypotheses


def build_investigation(
    chart: dict[str, Any],
    *,
    layer: str = "natal",
    palace: str | None = None,
    topic: str | None = None,
    question: str | None = None,
    max_references: int = 24,
) -> dict[str, Any]:
    trace = build_reasoning_trace(
        chart, layer=layer, palace=palace, topic=topic,
        question=question, max_references=max_references,
    )
    evidence_ledger = _investigation_evidence_ledger(trace)
    hypotheses = _generate_investigation_hypotheses(trace)
    revision_log: list[dict[str, Any]] = []
    for h in hypotheses:
        revision_log.append({
            "round": 1,
            "hypothesis_id": h["hypothesis_id"],
            "action": "created",
            "reason": f"由 {h['palace']} 的 state／transform 證據建立暫定假設（{h['signal_kind']}）",
            "before_status": None,
            "after_status": "candidate",
            "evidence_added": list(h.get("support") or [])[:1],
        })
    for h in hypotheses:
        before = h["status"]
        support = list(h.get("support") or [])
        challenge = list(h.get("challenge") or [])
        if h["signal_kind"] == "insufficient_direct_trigger":
            after = "insufficient"
        elif support and challenge:
            after = "contested"
        elif support:
            after = "conditional"
        elif challenge:
            after = "weakened"
        else:
            after = "insufficient"
        h["status"] = after
        if after == "conditional" and before == "candidate":
            action = "strengthened"
        elif after == "contested" and before == "candidate":
            action = "reclassified"
        elif after == "weakened" and before == "candidate":
            action = "weakened"
        elif after == "insufficient":
            action = "kept_insufficient" if before == "insufficient" else "reclassified"
        else:
            action = None
        if action:
            revision_log.append({
                "round": 2,
                "hypothesis_id": h["hypothesis_id"],
                "action": action,
                "reason": f"證據審查：support={len(support)}，challenge={len(challenge)} → status={after}",
                "before_status": before,
                "after_status": after,
                "evidence_added": support[:2],
            })
    next_queries = []
    for h in hypotheses:
        if not h.get("next_evidence"):
            continue
        qid = f"Q{len(next_queries) + 1:02d}"
        next_queries.append({
            "query_id": qid,
            "hypothesis_id": h["hypothesis_id"],
            "palace": h["palace"],
            "question": h["next_evidence"][0],
            "why": f"分辨 {h['hypothesis_id']}（status={h['status']}）：{h['statement']}",
        })
        if len(next_queries) >= 8:
            break
    unknowns = list(trace.get("unknowns") or [])
    unknowns.extend([
        "Investigation hypotheses are provisional scaffolds; they are not source claims or final conclusions.",
        "Only concrete event/outcome evidence can confirm or refute a hypothesis; otherwise keep status contested／insufficient.",
    ])
    limitations = list(trace.get("limitations") or [])
    limitations.extend([
        "Hypothesis generation is deterministic from current state/transform signals, not free-form destiny narrative.",
        "A hypothesis section in a final response must keep [H#] tags and may not be presented as cited source text.",
    ])
    inv = {
        "schema_version": 1,
        "question": question,
        "query": copy.deepcopy(trace.get("query") or {}),
        "source_reasoning_model": trace.get("reasoning_model"),
        "textual_reference_policy": TEXTUAL_REFERENCE_POLICY,
        "evidence_ledger": evidence_ledger,
        "hypotheses": hypotheses,
        "revision_log": revision_log,
        "next_evidence_queries": next_queries,
        "unknowns": unknowns,
        "limitations": limitations,
    }
    errors = validate_investigation(inv)
    if errors:
        raise YishuReasoningError("generated investigation invalid: " + "; ".join(errors[:3]))
    return inv


def validate_investigation(investigation: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(investigation, dict):
        return ["investigation must be a mapping"]
    if investigation.get("schema_version") != 1:
        errors.append("investigation: schema_version must be 1")
    for forbidden in INVESTIGATION_FORBIDDEN_FIELDS:
        if forbidden in investigation:
            errors.append(f"investigation: must not contain direct conclusion field {forbidden!r}")
    for key in ("query", "evidence_ledger", "hypotheses", "revision_log", "next_evidence_queries", "unknowns", "limitations"):
        if key not in investigation:
            errors.append(f"investigation: missing {key}")
    ledger = investigation.get("evidence_ledger")
    if not isinstance(ledger, list) or not ledger:
        errors.append("investigation: evidence_ledger must be non-empty list")
    else:
        for idx, ev in enumerate(ledger):
            if not isinstance(ev, dict) or not ev.get("evidence_id") or not ev.get("kind") or not ev.get("summary"):
                errors.append(f"investigation: evidence_ledger[{idx}] missing evidence_id／kind／summary")
    hs = investigation.get("hypotheses")
    hid_set: set[str] = set()
    if not isinstance(hs, list) or not hs:
        errors.append("investigation: hypotheses must be non-empty list")
    else:
        for idx, h in enumerate(hs):
            if not isinstance(h, dict):
                errors.append(f"investigation: hypothesis[{idx}] must be mapping")
                continue
            for forbidden in INVESTIGATION_FORBIDDEN_FIELDS:
                if forbidden in h:
                    errors.append(f"investigation: hypothesis[{idx}] must not contain direct conclusion field {forbidden!r}")
            hid = str(h.get("hypothesis_id") or "")
            if not hid.startswith("H") or not hid[1:].isdigit():
                errors.append(f"investigation: hypothesis[{idx}] invalid hypothesis_id {hid!r}")
            elif hid in hid_set:
                errors.append(f"investigation: duplicate hypothesis_id {hid}")
            else:
                hid_set.add(hid)
            if h.get("status") not in INVESTIGATION_STATUSES:
                errors.append(f"investigation: hypothesis {hid or idx} invalid status {h.get('status')!r}")
            for key in ("palace", "branch", "statement", "support", "challenge", "falsifiers", "next_evidence", "basis_facts"):
                if key not in h:
                    errors.append(f"investigation: hypothesis {hid or idx} missing {key}")
            for key in ("support", "challenge", "falsifiers", "next_evidence"):
                if not isinstance(h.get(key), list):
                    errors.append(f"investigation: hypothesis {hid or idx} {key} must be list")
            if not isinstance(h.get("falsifiers"), list) or not h.get("falsifiers"):
                errors.append(f"investigation: hypothesis {hid or idx} requires falsifiers")
            if not isinstance(h.get("next_evidence"), list) or not h.get("next_evidence"):
                errors.append(f"investigation: hypothesis {hid or idx} requires next_evidence")
            if not h.get("statement"):
                errors.append(f"investigation: hypothesis {hid or idx} missing statement")
    logs = investigation.get("revision_log")
    if not isinstance(logs, list) or not logs:
        errors.append("investigation: revision_log must be non-empty list")
    else:
        for idx, log in enumerate(logs):
            if not isinstance(log, dict):
                errors.append(f"investigation: revision_log[{idx}] must be mapping")
                continue
            for key in ("round", "hypothesis_id", "action", "reason", "before_status", "after_status"):
                if key not in log:
                    errors.append(f"investigation: revision_log[{idx}] missing {key}")
            if log.get("action") not in INVESTIGATION_ACTIONS:
                errors.append(f"investigation: revision_log[{idx}] invalid action {log.get('action')!r}")
            if hid_set and log.get("hypothesis_id") not in hid_set:
                errors.append(f"investigation: revision_log[{idx}] unknown hypothesis_id {log.get('hypothesis_id')!r}")
            if log.get("after_status") not in INVESTIGATION_STATUSES:
                errors.append(f"investigation: revision_log[{idx}] invalid after_status {log.get('after_status')!r}")
            if log.get("before_status") is not None and log.get("before_status") not in INVESTIGATION_STATUSES:
                errors.append(f"investigation: revision_log[{idx}] invalid before_status {log.get('before_status')!r}")
    queries = investigation.get("next_evidence_queries")
    if not isinstance(queries, list) or not queries:
        errors.append("investigation: next_evidence_queries must be non-empty list")
    else:
        for idx, q in enumerate(queries):
            if not isinstance(q, dict) or not q.get("query_id") or not q.get("question"):
                errors.append(f"investigation: next_evidence_queries[{idx}] missing query_id／question")
    if not isinstance(investigation.get("unknowns"), list) or not investigation["unknowns"]:
        errors.append("investigation: unknowns must be non-empty list")
    if not isinstance(investigation.get("limitations"), list) or not investigation["limitations"]:
        errors.append("investigation: limitations must be non-empty list")
    return errors


def render_investigation_markdown(investigation: dict[str, Any]) -> str:
    q = investigation.get("query") or {}
    lines: list[str] = ["# 易象偵查推理 Investigation", ""]
    if investigation.get("question"):
        lines.append(f"- 問題：{investigation['question']}")
    lines.append(f"- 範圍：layer={q.get('layer')} · palace={q.get('palace') or '全部'} · topic={q.get('topic') or '未指定'}")
    lines.append("- 定位：以下 hypothesis 只屬探索／暫定狀態，不是原文結論，也不是最終斷語。")
    lines.append("")
    lines.append("## Evidence Ledger")
    for ev in investigation.get("evidence_ledger") or []:
        palace = f" @{ev.get('palace')}" if ev.get("palace") else ""
        lines.append(f"- [{ev.get('evidence_id')}] {ev.get('kind')}{palace}：{ev.get('summary')}（{ev.get('provenance')}）")
    lines.append("")
    lines.append("## 探索假設（Investigative Hypotheses）")
    for h in investigation.get("hypotheses") or []:
        hid = h.get("hypothesis_id")
        lines.append(f"### {hid} {h.get('palace')}（{h.get('branch')}）")
        lines.append(f"- [{hid}] status={h.get('status')}；{h.get('statement')}")
        lines.append(f"- [{hid}] 支持：{'；'.join(h.get('support') or []) or '（未見直接支持）'}")
        lines.append(f"- [{hid}] 反駁／挑戰：{'；'.join(h.get('challenge') or []) or '（未見直接反證）'}")
        lines.append(f"- [{hid}] Falsifier：{'；'.join(h.get('falsifiers') or [])}")
        lines.append(f"- [{hid}] Next evidence：{'；'.join(h.get('next_evidence') or [])}")
        lines.append(f"- [{hid}] Basis facts：{'、'.join(h.get('basis_facts') or []) or '—'}")
    lines.append("")
    lines.append("## Revision Log")
    for log in investigation.get("revision_log") or []:
        lines.append(
            f"- round {log.get('round')} {log.get('hypothesis_id')}：{log.get('action')} "
            f"({log.get('before_status')} → {log.get('after_status')})；{log.get('reason')}"
        )
    lines.append("")
    lines.append("## Next Evidence Queries")
    for qx in investigation.get("next_evidence_queries") or []:
        lines.append(f"- [{qx.get('query_id')}] {qx.get('hypothesis_id')}／{qx.get('palace')}：{qx.get('question')}（{qx.get('why')}）")
    lines.append("")
    lines.append("## Unknowns / Limitations")
    for u in investigation.get("unknowns") or []:
        lines.append(f"- 未知：{u}")
    for l in investigation.get("limitations") or []:
        lines.append(f"- 限制：{l}")
    lines.append("")
    return "\n".join(lines)


def validate_reasoning_trace(trace: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(trace, dict):
        return ["reasoning trace must be a mapping"]
    if trace.get("schema_version") != 1:
        errors.append("reasoning trace: schema_version must be 1")
    if not isinstance(trace.get("textual_reference_policy"), str) or not trace["textual_reference_policy"].strip():
        errors.append("reasoning trace: textual_reference_policy must be non-empty")
    steps = trace.get("steps")
    if not isinstance(steps, list) or not steps:
        return errors + ["reasoning trace: steps must be non-empty list"]
    names = [str(s.get("step")) if isinstance(s, dict) else "" for s in steps]
    if names != REQUIRED_STEPS:
        errors.append(f"reasoning trace: steps must be exactly {REQUIRED_STEPS}, got {names}")
    step_map = {str(s.get("step")): s for s in steps if isinstance(s, dict)}
    # principle step requires methods; trigger/transform step requires operators
    if not isinstance((step_map.get("理") or {}).get("principles"), list) or not (step_map.get("理") or {}).get("principles"):
        errors.append("reasoning trace: 理 step requires principles")
    triggers = step_map.get("動因") or {}
    if not isinstance(triggers.get("transforms"), list) or len(triggers.get("transforms") or []) < 7:
        errors.append("reasoning trace: 動因 step requires full transformation operators")
    transform_names = {o.get("operator") for o in (triggers.get("transforms") or []) if isinstance(o, dict)}
    if not {"liji", "sihua", "liuyao", "borrow", "relations", "pairs", "interactions"} <= transform_names:
        errors.append("reasoning trace: missing transformation operator in 動因")
    # references must be reference-only; tendencies must not embed direct rule conclusions
    trans = step_map.get("變象") or {}
    if not isinstance(trans.get("borrowed_palaces"), list):
        errors.append("reasoning trace: 變象 requires borrowed_palaces list")
    if not isinstance(trans.get("flow_stars"), dict):
        errors.append("reasoning trace: 變象 requires flow_stars mapping")
    if not isinstance((step_map.get("互涉") or {}).get("flow_star_interactions"), list):
        errors.append("reasoning trace: 互涉 requires flow_star_interactions list")
    ref_step = step_map.get("象例參考") or {}
    for idx, ref in enumerate(ref_step.get("references") or []):
        if not isinstance(ref, dict):
            errors.append(f"reasoning trace: reference[{idx}] must be mapping")
            continue
        if ref.get("role") != "xiang_reference_only" or ref.get("do_not_use_as_conclusion") is not True:
            errors.append(f"reasoning trace: reference {ref.get('rule_id')} must be xiang_reference_only and not conclusion")
        if "conclusion" in ref:
            errors.append(f"reasoning trace: reference {ref.get('rule_id')} must not use conclusion field")
    tend_step = step_map.get("條件傾向") or {}
    raw_text = json.dumps(tend_step, ensure_ascii=False)
    if '"role": "inference_rule"' in raw_text or '"from_single_rule_match": true' in raw_text:
        errors.append("reasoning trace: clause-match-only tendency forbidden")
    tendencies = tend_step.get("tendencies")
    if not isinstance(tendencies, list) or not tendencies:
        errors.append("reasoning trace: 條件傾向 requires tendencies")
    else:
        for idx, t in enumerate(tendencies):
            if not isinstance(t, dict):
                errors.append(f"reasoning trace: tendency[{idx}] must be mapping")
                continue
            for forbidden in ("conclusion", "verdict", "rule_id", "prediction"):
                if forbidden in t:
                    errors.append(f"reasoning trace: tendency[{idx}] contains forbidden direct conclusion field {forbidden!r}")
            if not isinstance(t.get("trigger_factors"), list) or not isinstance(t.get("conditional_tendencies"), list):
                errors.append(f"reasoning trace: tendency[{idx}] missing trigger_factors／conditional_tendencies")
            if not isinstance(t.get("counter_conditions"), list):
                errors.append(f"reasoning trace: tendency[{idx}] missing counter_conditions")
    if not isinstance(trace.get("unknowns"), list) or not trace["unknowns"]:
        errors.append("reasoning trace: unknowns must be non-empty list")
    if not isinstance(trace.get("citations"), list) or not trace["citations"]:
        errors.append("reasoning trace: citations must be non-empty list")
    if not isinstance(trace.get("branches"), list):
        errors.append("reasoning trace: branches must be list")
    if not isinstance(trace.get("limitations"), list) or not trace["limitations"]:
        errors.append("reasoning trace: limitations must be non-empty list")
    return errors


def render_reasoning_markdown(trace: dict[str, Any]) -> str:
    q = trace.get("query") or {}
    step_map = {s.get("step"): s for s in trace.get("steps") or [] if isinstance(s, dict)}
    lines: list[str] = []
    lines.append("# 易象變易推理 Trace")
    lines.append("")
    if trace.get("question"):
        lines.append(f"- 問題：{trace['question']}")
    lines.append(f"- 範圍：layer={q.get('layer')} · palace={q.get('palace') or '全部'} · topic={q.get('topic') or '未指定'}")
    lines.append(f"- 原文政策：{trace.get('textual_reference_policy')}")
    lines.append("")
    lines.append("## 理")
    for p in (step_map.get("理") or {}).get("principles") or []:
        cites = " ".join(p.get("citations") or [])
        lines.append(f"- **{p.get('method_id')} {p.get('name')}**：{p.get('instruction')} {cites}".rstrip())
    lines.append("")
    lines.append("## 本象")
    lines.append(f"- 基線層：natal；本象為本命基準，作用層見下節。")
    for p in (step_map.get("本象") or {}).get("focus_palaces") or []:
        mains = "、".join(
            f"{s.get('name')}({s.get('brightness') or '—'}{',四化:' + '/'.join(s.get('sihua') or []) if s.get('sihua') else ''})"
            for s in p.get("main_stars") or []
        ) or "空宮"
        aux = "、".join(p.get("auspicious_stars") or []) or "—"
        mal = "、".join(p.get("malefic_stars") or []) or "—"
        borrow = ""
        if p.get("borrowed_from"):
            borrow = f"；借對宮{p['borrowed_from'].get('palace')}全部星系：{'、'.join(p.get('borrowed_star_names') or [])}"
        lines.append(f"- {p.get('palace')}（{p.get('stem') or ''}{p.get('branch')}）：主星 {mains}；輔佐 {aux}；煞曜 {mal}{borrow}")
        if p.get("visible_star_names"):
            lines.append(f"  - 三方四正可見星（含空宮借星）：{'、'.join(p.get('visible_star_names') or [])}")
    lines.append("")
    lines.append("## 動因")
    trigger_step = step_map.get("動因") or {}
    if trigger_step.get("layer_note"):
        lines.append(f"- 層級說明：{trigger_step.get('layer_note')}")
    for op in trigger_step.get("transforms") or []:
        tr = op.get("trigger") or {}
        delta = op.get("delta")
        if isinstance(delta, list) and delta:
            meaningful = sum(1 for x in delta if isinstance(x, dict) and x.get("changed", True))
            summary = f"delta {meaningful}/{len(delta)}"
            if op.get("operator") == "relations" and meaningful == 0:
                summary += "（地支關係幾何不變；立極主要影響宮名與星曜落宮映射）"
        elif isinstance(delta, dict):
            summary = "delta keys=" + ",".join(sorted(delta.keys()))
        else:
            summary = f"delta {type(delta).__name__}"
        base_tag = "；基線掃描" if op.get("baseline_only") else ""
        lines.append(f"- **{op.get('operator')}**（{tr.get('type')}）：{tr.get('detail')}（basis: {tr.get('basis')}；{summary}{base_tag}）")
    lines.append("")
    lines.append("## 變象")
    trans_step = step_map.get("變象") or {}
    lines.append(f"- 作用層：{trans_step.get('layer')}；layer metadata={json.dumps(trans_step.get('layer_metadata') or {}, ensure_ascii=False, sort_keys=True)}")
    active_positions = (trans_step.get("sihua") or {}).get("positions") or {}
    if active_positions:
        lines.append("- 本層四化落宮：" + "；".join(
            f"{typ}={pos.get('star')}({pos.get('palace')}/{pos.get('branch')})" if isinstance(pos, dict) else f"{typ}=—"
            for typ, pos in sorted(active_positions.items())
        ))
    for p in trans_step.get("focus_palaces") or []:
        mains = "、".join(
            f"{s.get('name')}({s.get('brightness') or '—'}"
            + (",四化:" + "/".join(s.get("sihua") or []) if s.get("sihua") else "")
            + (",生年四化:" + "/".join(s.get("natal_sihua") or []) if s.get("natal_sihua") and (trans_step.get("layer") != "natal") else "")
            + ")"
            for s in p.get("main_stars") or []
        ) or "空宮"
        aux = "、".join(p.get("auspicious_stars") or []) or "—"
        mal = "、".join(p.get("malefic_stars") or []) or "—"
        borrow = ""
        if p.get("borrowed_from"):
            borrow = f"；空宮借對宮{p['borrowed_from'].get('palace')}全部星系：{'、'.join(p.get('borrowed_star_names') or [])}"
        lines.append(f"- {p.get('palace')}（{p.get('branch')}）：主星 {mains}；輔佐 {aux}；煞曜 {mal}{borrow}")
        if p.get("visible_star_names"):
            lines.append(f"  - 三方四正可見星（含空宮借星）：{'、'.join(p.get('visible_star_names') or [])}")
    borrowed_palaces = trans_step.get("borrowed_palaces") or []
    if borrowed_palaces:
        lines.append("- 空宮借星全表：" + "；".join(
            f"{b.get('palace')}←{b.get('opposite_palace')}（{len(b.get('borrowed_star_names') or [])}星）"
            for b in borrowed_palaces
        ))
    flow_stars = trans_step.get("flow_stars") or {}
    if flow_stars:
        lines.append("- 流曜落宮：" + "；".join(
            f"{key}@{info.get('branch')}（本命{info.get('natal_palace') or '—'}／{trans_step.get('layer')}{info.get('layer_palace') or '—'}）"
            for key, info in sorted(flow_stars.items())
            if isinstance(info, dict)
        ))
    else:
        lines.append("- 流曜落宮：本命層不另安流曜（時間層才起流曜）。")
    lines.append("")
    lines.append("## 互涉")
    inter = step_map.get("互涉") or {}
    if not (inter.get("interactions") or inter.get("pairs")):
        lines.append("- 未見明確互涉；待其他時間層或事件資料補充。")
    for x in inter.get("interactions") or []:
        lines.append(f"- {x.get('palace')}：{x.get('type')}，吉={x.get('auspicious')}，煞／忌={x.get('malefic')}，flags={x.get('flags')}")
    for x in inter.get("flow_star_interactions") or []:
        lines.append(
            f"- 流曜互涉：{x.get('focus_palace')} × {x.get('relation_label')} "
            f"{x.get('palace')}（{x.get('branch')}）：{'、'.join(x.get('flow_stars') or [])}"
        )
    for x in (inter.get("pairs") or [])[:12]:
        lines.append(f"- 對星{x.get('pair')}：{x.get('strength_level')}（ palaces={x.get('palaces')}）")
    if inter.get("pairs"):
        lines.append("- 對星只作背景參考；若未與焦點宮位四化／互涉相應，不可單憑對星直斷。")
    lines.append("")
    lines.append("## 象例參考（只作參考，不可直接當結論）")
    lines.append("- 注意：象例只作條件參考；案例式或絕對斷語不可一般化，必須以當前 state／transform 及證據核對。")
    refs = (step_map.get("象例參考") or {}).get("references") or []
    if not refs:
        lines.append("- 無匹配象例；只保留狀態／轉化證據。")
    for ref in refs:
        cites = " ".join(ref.get("citations") or [])
        scope_note = ref.get("scope_note")
        evidence_text = "；".join(ref.get("evidence_summary") or []) or "見 trace evidence"
        lines.append(
            f"- [{ref.get('rule_id')}] {ref.get('reference_pattern')}"
            f"（role={ref.get('role')}；scope={ref.get('reference_scope')}；{scope_note}；evidence: {evidence_text}） {cites}"
        )
    lines.append("")
    lines.append("## 條件傾向")
    for t in (step_map.get("條件傾向") or {}).get("tendencies") or []:
        lines.append(f"### {t.get('palace')}（{t.get('branch')}）")
        lines.append(f"- 綜合：{t.get('synthesis')}")
        lines.append(f"- 動因：{'；'.join(t.get('trigger_factors') or [])}")
        for c in t.get("conditional_tendencies") or []:
            lines.append(f"- 傾向：{c}")
        for c in t.get("counter_conditions") or []:
            lines.append(f"- 反條件／限制：{c}")
        lines.append("")
    if trace.get("branches"):
        lines.append("## 條件分支")
        for b in trace["branches"]:
            lines.append(f"- **{b.get('branch_id')} {b.get('palace')}**：若 {b.get('condition')} → {b.get('then')}；否則 {b.get('else')}（{b.get('uncertainty')}）")
        lines.append("")
    lines.append("## 應期／不確定性")
    for t in (step_map.get("應期／不確定性") or {}).get("timing_clues") or []:
        lines.append(f"- 應期線索：{json.dumps(t, ensure_ascii=False, sort_keys=True)}")
    for u in trace.get("unknowns") or []:
        lines.append(f"- 未知／限制：{u}")
    lines.append("")
    return "\n".join(lines)


def _write_output(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        print(text, end="")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Yishu transformation reasoning engine (state／transform／trace)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_state = sub.add_parser("state")
    p_state.add_argument("--chart-file", required=True)
    p_state.add_argument("--layer", default="natal")
    p_state.add_argument("--output", default=None)
    p_trans = sub.add_parser("transform")
    p_trans.add_argument("--chart-file", required=True)
    p_trans.add_argument("--layer", required=True)
    p_trans.add_argument("--output", default=None)
    p_reason = sub.add_parser("reason")
    p_reason.add_argument("--chart-file", required=True)
    p_reason.add_argument("--layer", default="natal")
    p_reason.add_argument("--palace", default=None)
    p_reason.add_argument("--topic", default=None)
    p_reason.add_argument("--question", default=None)
    p_reason.add_argument("--max-references", type=int, default=24)
    p_reason.add_argument("--format", choices=["json", "markdown"], default="json")
    p_reason.add_argument("--output", default=None)
    p_inv = sub.add_parser("investigate")
    p_inv.add_argument("--chart-file", required=True)
    p_inv.add_argument("--layer", default="natal")
    p_inv.add_argument("--palace", default=None)
    p_inv.add_argument("--topic", default=None)
    p_inv.add_argument("--question", default=None)
    p_inv.add_argument("--max-references", type=int, default=24)
    p_inv.add_argument("--format", choices=["json", "markdown"], default="json")
    p_inv.add_argument("--output", default=None)
    p_val = sub.add_parser("validate")
    p_val.add_argument("--trace-file", required=True)
    p_inv_val = sub.add_parser("validate-investigation")
    p_inv_val.add_argument("--investigation-file", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "state":
            chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
            state = build_state_snapshot(chart, layer=args.layer)
            errs = validate_state_snapshot(state)
            if errs:
                raise YishuReasoningError("; ".join(errs[:3]))
            _write_output(json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2) + "\n", args.output)
            return 0
        if args.command == "transform":
            chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
            bundle = build_transform_bundle(chart, layer=args.layer)
            errs = validate_transform_bundle(bundle)
            if errs:
                raise YishuReasoningError("; ".join(errs[:3]))
            _write_output(json.dumps(bundle, ensure_ascii=False, sort_keys=True, indent=2) + "\n", args.output)
            return 0
        if args.command == "reason":
            chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
            trace = build_reasoning_trace(
                chart, layer=args.layer, palace=args.palace, topic=args.topic,
                question=args.question, max_references=args.max_references,
            )
            if args.format == "markdown":
                _write_output(render_reasoning_markdown(trace), args.output)
            else:
                _write_output(json.dumps(trace, ensure_ascii=False, sort_keys=True, indent=2) + "\n", args.output)
            return 0
        if args.command == "investigate":
            chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
            inv = build_investigation(
                chart, layer=args.layer, palace=args.palace, topic=args.topic,
                question=args.question, max_references=args.max_references,
            )
            if args.format == "markdown":
                _write_output(render_investigation_markdown(inv), args.output)
            else:
                _write_output(json.dumps(inv, ensure_ascii=False, sort_keys=True, indent=2) + "\n", args.output)
            return 0
        if args.command == "validate-investigation":
            inv = json.loads(Path(args.investigation_file).read_text(encoding="utf-8"))
            errs = validate_investigation(inv)
            if errs:
                print(f"investigation invalid: {len(errs)} error(s)", file=sys.stderr)
                for err in errs:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("investigation valid")
            return 0
        if args.command == "validate":
            trace = json.loads(Path(args.trace_file).read_text(encoding="utf-8"))
            errs = validate_reasoning_trace(trace)
            if errs:
                print(f"reasoning trace invalid: {len(errs)} error(s)", file=sys.stderr)
                for err in errs:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("reasoning trace valid")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
