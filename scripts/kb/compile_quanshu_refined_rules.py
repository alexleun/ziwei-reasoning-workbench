"""Deterministic compiler for refined QUANSHU semantic draft rules.

Refines broad claim-level classical rules into more specific draft conditions by
extracting explicit stars, branches, palaces, brightness words, transformation
terms and co-location/combo markers from the exact source quote. Every rule keeps
the claim's exact line/quote/claim anchor and remains draft; no fixed predictions
or expert/accuracy claim is made.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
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
from scripts.kb import compile_quanshu_claim_rules as claim_rules_mod
from scripts.kb.common import normalize_text
from scripts.kb.entries import CANONICAL_PALACES
from zwds.chart import BRANCHES, FU_STARS, MAIN_STARS, SHA_STARS, ZUO_STARS

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "docs/kb/rules/inference"
MANIFEST_PATH = RULES_DIR / "manifest.yaml"
OUTPUT_PATH = RULES_DIR / "quanshu_refined_rules.yaml"

STARS = (
    set(MAIN_STARS) | set(FU_STARS) | set(ZUO_STARS) | set(SHA_STARS) | {
        "天傷", "天使", "天刑", "天姚", "天哭", "天虛", "紅鸞", "天喜",
        "三台", "八座", "龍池", "鳳閣", "台輔", "封誥", "天貴", "恩光",
        "天空", "大耗", "喪門", "白虎", "官符", "病符", "奏書", "博士",
        "力士", "將軍", "青龍", "小耗", "天德", "月德", "華蓋", "咸池",
    }
)
SIHUA = ["化祿", "化權", "化科", "化忌"]
SIMPLIFIED = str.maketrans({
    "禄": "祿", "权": "權", "机": "機", "阳": "陽", "门": "門", "杀": "殺",
    "贞": "貞", "阴": "陰", "辅": "輔", "马": "馬", "铃": "鈴", "罗": "羅",
    "钺": "鉞", "军": "軍", "贪": "貪", "宫": "宮", "财": "財", "业": "業",
    "迁": "遷", "仆": "僕", "伤": "傷", "虚": "虛", "贵": "貴", "龙": "龍",
    "凤": "鳳", "华": "華", "盖": "蓋", "丧": "喪",
})
BRIGHTNESS_MAP = {
    "廟": ["廟"], "旺": ["旺"], "陷": ["陷"], "落陷": ["陷"], "失陷": ["陷"],
    "平": ["平"], "廟旺": ["廟", "旺"], "旺廟": ["廟", "旺"],
}
COMBO_MARKERS = ("同宮", "同度", "同垣", "同位", "並守", "並", "會照", "會", "照", "逢", "遇", "加", "與")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；;!?])")


def _tr(text: str) -> str:
    return str(text).translate(SIMPLIFIED)


def _write_yaml(path: Path, data: Any) -> None:
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000),
        encoding="utf-8",
    )


def _ruleset_version() -> str:
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8")) or {}
    return str(manifest.get("ruleset_version") or "0.1.0")


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_SPLIT_RE.split(str(text)) if part and part.strip()]


def _detect_features(raw: str) -> dict[str, Any]:
    text = _tr(raw)
    stars = sorted(s for s in STARS if s in text)
    palaces = sorted(p for p in CANONICAL_PALACES if p in text)
    branches = sorted(b for b in BRANCHES if b in text)
    sihua = sorted(s for s in SIHUA if s in text)
    brightness = sorted(
        {mapped for term, mapped in BRIGHTNESS_MAP.items() if term in text for mapped in mapped}
    )
    brightness_terms = sorted({term for term in BRIGHTNESS_MAP if term in text})
    has_combo_marker = any(marker in text for marker in COMBO_MARKERS)
    return {
        "stars": stars,
        "palaces": palaces,
        "branches": branches,
        "sihua": sihua,
        "brightness_values": brightness,
        "brightness_terms": brightness_terms,
        "has_combo_marker": has_combo_marker,
    }


def _star_presence(stars: list[str]) -> dict[str, Any]:
    preds = [
        {"fact": "palace.{palace}.stars", "op": "contains", "value": star}
        for star in stars
    ]
    return preds[0] if len(preds) == 1 else {"any": preds}


def _brightness_condition(features: dict[str, Any]) -> dict[str, Any] | None:
    stars = features["stars"]
    values = features["brightness_values"]
    if not stars or not values:
        return None
    pairs = []
    for star in stars:
        pairs.append({"all": [
            {"fact": "palace.{palace}.stars", "op": "contains", "value": star},
            {"fact": f"palace.{{palace}}.brightness.{star}", "op": "in", "value": list(values)},
        ]})
    return pairs[0] if len(pairs) == 1 else {"any": pairs}


def _sihua_condition(features: dict[str, Any]) -> dict[str, Any] | None:
    sihua = features["sihua"]
    if not sihua:
        return None
    preds = [
        {"fact": f"palace.{{palace}}.direct_sihua.{kind}", "op": "not_empty", "value": None}
        for kind in sihua
    ]
    return preds[0] if len(preds) == 1 else {"any": preds}


def _specificity_tags(features: dict[str, Any]) -> list[str]:
    tags: list[str] = []
    if features["stars"] and features["branches"]:
        tags.append("refined_star_branch")
    elif features["stars"] and features["palaces"]:
        tags.append("refined_star_palace")
    if features["stars"] and features["brightness_values"]:
        tags.append("refined_star_brightness")
    if features["stars"] and features["sihua"]:
        tags.append("refined_star_sihua")
    elif features["sihua"]:
        tags.append("refined_sihua")
    if (
        features["stars"]
        and len(features["stars"]) in {2, 3}
        and features["has_combo_marker"]
        and "refined_star_branch" not in tags
        and "refined_star_palace" not in tags
    ):
        tags.append("refined_star_combo")
    return tags


def _specific_conditions(features: dict[str, Any], tags: list[str]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    stars = features["stars"]
    branches = features["branches"]
    palaces = features["palaces"]
    if "refined_star_branch" in tags:
        parts.append({"all": [
            _star_presence(stars),
            {"fact": "palace.{palace}.branch", "op": "in", "value": list(branches)},
        ]})
    elif "refined_star_palace" in tags:
        pairs = []
        for palace in palaces:
            for star in stars:
                pairs.append({"all": [
                    {"fact": f"palace.{palace}.stars", "op": "contains", "value": star},
                ]})
        parts.append(pairs[0] if len(pairs) == 1 else {"any": pairs})
    if "refined_star_brightness" in tags:
        cond = _brightness_condition(features)
        if cond is not None:
            parts.append(cond)
    if "refined_star_sihua" in tags:
        parts.append(_star_presence(stars))
        cond = _sihua_condition(features)
        if cond is not None:
            parts.append(cond)
    elif "refined_sihua" in tags:
        cond = _sihua_condition(features)
        if cond is not None:
            parts.append(cond)
    if "refined_star_combo" in tags:
        parts.append({"all": [
            {"fact": "palace.{palace}.stars", "op": "contains", "value": star}
            for star in stars
        ]})
    return parts


def _modality(text: str) -> str:
    if "未必" in text or "不可一概" in text or "不可一例" in text:
        return "未必"
    if "恐" in text:
        return "恐"
    if "防" in text or "怕" in text:
        return "防"
    if any(k in text for k in ("主", "必", "定", "斷", "断")):
        return "主"
    return "原則"


def build_refined_rules(claims: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    records = list(claims) if claims is not None else claim_rules_mod._load_claims()
    sections = claim_rules_mod._load_sections()
    rules: list[dict[str, Any]] = []
    seen_text: set[tuple[str, str]] = set()
    for claim in sorted(records, key=lambda c: str(c.get("claim_id") or "")):
        sid = str(claim.get("section_id") or "")
        category = claim_rules_mod._category(sid)
        if category is None:
            continue
        raw_claim = str(claim.get("raw_text") or "").strip()
        if claim_rules_mod._skip_claim(raw_claim):
            continue
        sentences = _split_sentences(raw_claim) or [raw_claim]
        claim_id = str(claim.get("claim_id") or "")
        layers = claim_rules_mod._layers_for(sid, category)
        section = sections.get(sid, {})
        title = str(section.get("title") or sid)
        source_url, source_revision = claim_rules_mod.SOURCE_INFO.get(sid[:2], (None, None))
        moves = claim_rules_mod._moves(category, layers, sid)
        for sentence_index, raw in enumerate(sentences, 1):
            if claim_rules_mod._skip_claim(raw):
                continue
            dedupe_key = (sid, normalize_text(raw))
            if dedupe_key in seen_text:
                continue
            features = _detect_features(raw)
            tags = _specificity_tags(features)
            if not tags:
                continue
            parts = _specific_conditions(features, tags)
            if not parts:
                continue
            seen_text.add(dedupe_key)
            modality = _modality(raw)
            if modality not in ALLOWED_MODALITIES:
                modality = "原則"
            condition: dict[str, Any] = {"all": [
                {"fact": "context.layer", "op": "in", "value": list(layers)},
                *parts,
            ]}
            rule_id = (
                "QUANSHU-REFINED-RULE-" + claim_id.removeprefix("QUANSHU-")
                + f"-S{sentence_index:02d}"
            )
            rules.append({
                "rule_id": rule_id,
                "description": (
                    f"精煉古典規則 {claim_id} 句 {sentence_index}（QUANSHU/{sid} {title}；{', '.join(tags)}）："
                    "由原文抽取具體星曜／宮位／支位／亮度／四化或組合條件，作 draft 條件提示。"
                ),
                "topic": "pan_variant" if "pan_variant" in layers else "core_inference",
                "rule_kind": "inference",
                "layer_scope": layers,
                "reasoning_moves": moves,
                "modality": modality,
                "condition": condition,
                "conclusion": {
                    "summary": (
                        f"《紫微斗數全書》{title} claim {claim_id} 句 {sentence_index} 的精煉 draft 條件線索"
                        f"（{', '.join(tags)}）；只作條件性檢索與假設提示，須核對原文、"
                        "全盤與反證，不作固定斷語。"
                    ),
                    "tags": sorted({
                        "quanshu_refined_rule", "classical_quanshu", "refined_semantic_rule",
                        "draft", category, *tags,
                    }),
                },
                "source": [{
                    "work": "QUANSHU",
                    "line_start": claim.get("line_start"),
                    "line_end": claim.get("line_end"),
                    "quote": raw,
                    "claim_id": claim_id,
                    "sentence_index": sentence_index,
                    "source_url": source_url,
                    "source_revision": source_revision,
                }],
                "review_status": "draft",
            })
    return rules


def _validate_refined_rules(rules: list[dict[str, Any]], lines: list[str]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        rid = str(rule.get("rule_id") or "rule")
        if rid in seen:
            errors.append(f"{rid}: duplicate rule_id")
        seen.add(rid)
        layers = rule.get("layer_scope")
        if not isinstance(layers, list) or not layers or any(x not in ALLOWED_LAYER_SCOPES for x in layers):
            errors.append(f"{rid}: invalid layer_scope {layers!r}")
        if rule.get("modality") not in ALLOWED_MODALITIES:
            errors.append(f"{rid}: invalid modality {rule.get('modality')!r}")
        for err in validate_condition(rule.get("condition")):
            errors.append(f"{rid}: condition {err}")
        predicates = collect_predicates(rule.get("condition"))
        if len(predicates) < 2:
            errors.append(f"{rid}: refined condition requires at least two predicates")
        if not any("context.layer" not in str(p.get("fact")) for p in predicates):
            errors.append(f"{rid}: refined condition lacks a specific non-layer predicate")
        moves = rule.get("reasoning_moves")
        if not isinstance(moves, list) or not moves or any(m not in ALLOWED_REASONING_MOVES for m in moves):
            errors.append(f"{rid}: invalid reasoning_moves {moves!r}")
        if rule.get("review_status") != "draft":
            errors.append(f"{rid}: must remain draft")
        source = rule.get("source") or []
        if len(source) != 1 or not isinstance(source[0], dict):
            errors.append(f"{rid}: expected one source anchor")
            continue
        anchor = source[0]
        ls, le = anchor.get("line_start"), anchor.get("line_end")
        quote = str(anchor.get("quote") or "")
        if not (isinstance(ls, int) and isinstance(le, int) and 1 <= ls <= le <= len(lines)):
            errors.append(f"{rid}: bad source lines {ls}-{le}")
            continue
        expected = normalize_text("".join(lines[ls - 1 : le]))
        if not quote or normalize_text(quote) not in expected:
            errors.append(f"{rid}: quote not found in QUANSHU lines {ls}-{le}")
        if not anchor.get("claim_id"):
            errors.append(f"{rid}: missing claim_id")
        tags = (rule.get("conclusion") or {}).get("tags") or []
        if "refined_semantic_rule" not in tags:
            errors.append(f"{rid}: missing refined_semantic_rule tag")
    return errors


def build_document() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "ruleset_version": _ruleset_version(),
        "rules": build_refined_rules(),
    }


def write_document() -> dict[str, Any]:
    doc = build_document()
    lines = claim_rules_mod.QUANSHU_LINES_PATH.read_text(encoding="utf-8").splitlines()
    errors = _validate_refined_rules(doc["rules"], lines)
    if errors:
        raise ValueError("refined rule validation failed: " + "; ".join(errors[:8]))
    _write_yaml(OUTPUT_PATH, doc)
    return {"refined_rules": len(doc["rules"]), "ruleset_version": doc["ruleset_version"]}


def check_document() -> list[str]:
    doc = build_document()
    lines = claim_rules_mod.QUANSHU_LINES_PATH.read_text(encoding="utf-8").splitlines()
    errors = _validate_refined_rules(doc["rules"], lines)
    if not OUTPUT_PATH.exists():
        errors.append(f"quanshu_refined_rules.yaml missing: {OUTPUT_PATH}")
    else:
        try:
            actual = yaml.safe_load(OUTPUT_PATH.read_text(encoding="utf-8")) or {}
            if actual != doc:
                errors.append("quanshu_refined_rules.yaml is out of date; run scripts.kb.compile_quanshu_refined_rules --write")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"quanshu_refined_rules.yaml unreadable: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile refined QUANSHU semantic draft rules")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.write:
            print("refined rules written: " + json.dumps(write_document(), ensure_ascii=False, sort_keys=True))
            return 0
        errors = check_document()
        if errors:
            print(f"refined rules invalid: {len(errors)} error(s)", file=sys.stderr)
            for err in errors[:30]:
                print(f"  - {err}", file=sys.stderr)
            return 1
        doc = build_document()
        tags = Counter(t for r in doc["rules"] for t in (r.get("conclusion") or {}).get("tags", []) if t.startswith("refined_"))
        print(json.dumps({
            "refined_rules": len(doc["rules"]),
            "ruleset_version": doc["ruleset_version"],
            "by_specificity": dict(sorted(tags.items())),
        }, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
