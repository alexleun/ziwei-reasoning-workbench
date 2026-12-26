"""Deterministic compiler for broad QUANSHU claim-level draft rules.

This is a breadth layer over public-domain 《紫微斗數全書》 claims. It creates
source-indexed draft rules for structurally mapped sections with generic
section-context conditions, exact line/quote anchors and claim IDs. It does not
claim expert review, semantic precision or fixed predictions; finer-grained
inference still belongs to clauses/assertions/METHOD rules.
"""
from __future__ import annotations

import argparse
import copy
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
from scripts.kb.common import normalize_text
from scripts.kb.entries import CANONICAL_PALACES
from scripts.kb.rule_ambiguity import classify_rule

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "docs/kb/rules/inference"
SOURCES_PATH = RULES_DIR / "sources.yaml"
MANIFEST_PATH = RULES_DIR / "manifest.yaml"
OUTPUT_PATH = RULES_DIR / "quanshu_claim_rules.yaml"
CLAIMS_PATH = ROOT / "docs/kb/claims/quanshu_claims.jsonl"
SECTION_TREE_PATH = ROOT / "docs/kb/section_tree.yaml"
QUANSHU_LINES_PATH = ROOT / "docs/kb/sources/QUANSHU.txt"

MAIN_STAR_SECTIONS = {
    "V1-010": "紫微", "V1-011": "天機", "V1-012": "太陽", "V1-013": "武曲",
    "V1-014": "天同", "V1-015": "廉貞", "V1-016": "天府", "V1-017": "太陰",
    "V1-018": "貪狼", "V1-019": "巨門", "V1-020": "天相", "V1-021": "天梁",
    "V1-022": "七殺", "V1-023": "破軍",
}
AUX_STAR_SECTIONS = {
    "V1-024": ["文昌"], "V1-025": ["文曲"], "V1-026": ["文昌", "文曲"],
    "V1-027": ["左輔"], "V1-028": ["右弼"], "V1-029": ["天魁", "天鉞"],
    "V1-030": ["祿存"], "V1-031": ["天馬"], "V1-036": ["擎羊"], "V1-037": ["陀羅"],
    "V1-038": ["擎羊", "陀羅"], "V1-039": ["火星"], "V1-040": ["鈴星"],
    "V1-041": ["擎羊", "陀羅", "火星", "鈴星"], "V1-042": ["地空", "地劫"],
    "V1-043": ["天傷", "天使"], "V1-044": ["天刑"], "V1-045": ["天姚"],
    "V1-046": ["天哭", "天虛"],
}
SIHUA_SECTIONS = {
    "V1-032": "化祿", "V1-033": "化權", "V1-034": "化科", "V1-035": "化忌",
}
PALACE_SECTIONS = {
    "V2-059": "命宮", "V2-060": "兄弟宮", "V2-061": "夫妻宮", "V2-062": "子女宮",
    "V2-063": "財帛宮", "V2-064": "疾厄宮", "V2-065": "遷移宮", "V2-066": "交友宮",
    "V2-067": "事業宮", "V2-068": "田宅宮", "V2-069": "福德宮", "V2-070": "父母宮",
}
TEMPORAL_LAYERS = {
    "V3-081": ["big_limit"], "V3-082": ["big_limit", "annual"],
    "V3-083": ["big_limit", "annual"], "V3-084": ["annual"],
    "V3-085": ["big_limit", "annual"], "V3-086": ["annual"],
    "V3-087": ["annual"], "V3-088": ["big_limit", "annual"],
    "V3-089": ["big_limit", "annual"],
}
VERSE_METHOD_SECTIONS = {f"V1-{n:03d}" for n in range(2, 9)}
VERSE_GEJU_SECTIONS = {f"V1-{n:03d}" for n in range(47, 58)}
HEADING_RE = re.compile(
    r"^(?:歌曰|又曰|詩曰|诗曰|例曰|玉蟾先生曰|希夷先生曰|答曰|希夷先生歌曰|"
    r"希夷先生答曰|希夷先生又曰|诗曰.*|又曰.*)[：:]?$"
)

SOURCE_INFO = {
    "V1": ("https://zh.wikisource.org/wiki/紫微斗數全書/卷一", "13706661"),
    "V2": ("https://zh.wikisource.org/wiki/紫微斗數全書/卷二", "1963110"),
    "V3": ("https://zh.wikisource.org/wiki/紫微斗數全書/卷三", "2268626"),
}


def _write_yaml(path: Path, data: Any) -> None:
    path.write_text(
        yaml.safe_dump(
            data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000,
        ),
        encoding="utf-8",
    )


def _ruleset_version() -> str:
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8")) or {}
    return str(manifest.get("ruleset_version") or "0.1.0")


def _load_claims() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in CLAIMS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_sections() -> dict[str, dict[str, Any]]:
    tree = yaml.safe_load(SECTION_TREE_PATH.read_text(encoding="utf-8")) or {}
    work = next((w for w in (tree.get("works") or []) if w.get("work_id") == "QUANSHU"), {})
    return {
        str(n["section_id"]): n
        for n in (work.get("nodes") or [])
        if isinstance(n, dict) and n.get("section_id")
    }


def _category(section_id: str) -> str | None:
    if section_id in MAIN_STAR_SECTIONS or section_id in AUX_STAR_SECTIONS or section_id in SIHUA_SECTIONS:
        return "star_qa"
    if section_id in PALACE_SECTIONS:
        return "palace_chapter"
    if section_id in TEMPORAL_LAYERS:
        return "temporal_chapter"
    if section_id in VERSE_METHOD_SECTIONS:
        return "verse_method"
    if section_id in VERSE_GEJU_SECTIONS:
        return "verse_geju"
    if section_id.startswith("V3-") and 71 <= int(section_id.split("-")[1]) <= 90:
        return "temporal_or_method"
    return None


def _layers_for(section_id: str, category: str) -> list[str]:
    if section_id == "V1-026":
        return ["annual"]
    if section_id in TEMPORAL_LAYERS:
        return list(TEMPORAL_LAYERS[section_id])
    if category == "temporal_or_method" and section_id != "V3-090":
        return ["natal"]
    return ["natal"]


def _condition_for(section_id: str, category: str, layers: list[str]) -> dict[str, Any]:
    if section_id in SIHUA_SECTIONS:
        return {"all": [{
            "fact": f"palace.{{palace}}.direct_sihua.{SIHUA_SECTIONS[section_id]}",
            "op": "not_empty", "value": None,
        }]}
    if section_id in MAIN_STAR_SECTIONS:
        return {"all": [{
            "fact": "palace.{palace}.main_stars", "op": "contains",
            "value": MAIN_STAR_SECTIONS[section_id],
        }]}
    if section_id in AUX_STAR_SECTIONS:
        stars = AUX_STAR_SECTIONS[section_id]
        star_cond = (
            {"fact": "palace.{palace}.stars", "op": "contains", "value": stars[0]}
            if len(stars) == 1 else
            {"any": [
                {"fact": "palace.{palace}.stars", "op": "contains", "value": star}
                for star in stars
            ]}
        )
        if section_id == "V1-026":
            return {"all": [
                {"fact": "context.layer", "op": "equals", "value": "annual"},
                star_cond,
            ]}
        return {"all": [star_cond]}
    if section_id in PALACE_SECTIONS:
        palace = PALACE_SECTIONS[section_id]
        return {"all": [{
            "fact": f"palace.{palace}.stars", "op": "not_empty", "value": None,
        }]}
    if section_id in TEMPORAL_LAYERS:
        return {"all": [
            {"fact": "context.layer", "op": "in", "value": list(layers)},
            {"fact": "palace.{palace}.stars", "op": "not_empty", "value": None},
        ]}
    return {"all": [
        {"fact": "context.layer", "op": "in", "value": list(layers)},
        {"fact": "palace.{palace}.stars", "op": "not_empty", "value": None},
    ]}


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


def _moves(category: str, layers: list[str], section_id: str) -> list[str]:
    moves = {"立極"}
    if section_id in SIHUA_SECTIONS:
        moves.add("四化疊加")
    if any(layer in {"big_limit", "annual", "monthly", "daily", "hourly"} for layer in layers):
        moves.add("層級交叉")
        moves.add("應期觸發")
    if "pan_variant" in layers:
        moves.add("對比排除")
    if category.startswith("verse"):
        moves.add("取象語境")
    return sorted(m for m in moves if m in ALLOWED_REASONING_MOVES)


def _skip_claim(raw: str) -> bool:
    text = str(raw or "").strip()
    if len(normalize_text(text)) < 6:
        return True
    if HEADING_RE.fullmatch(text):
        return True
    if text.startswith("歌曰") and len(normalize_text(text)) <= 8:
        return True
    return False


def build_claim_rules(claims: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    records = list(claims) if claims is not None else _load_claims()
    sections = _load_sections()
    rules: list[dict[str, Any]] = []
    seen_text: set[tuple[str, str]] = set()
    for claim in sorted(records, key=lambda c: str(c.get("claim_id") or "")):
        sid = str(claim.get("section_id") or "")
        category = _category(sid)
        if category is None:
            continue
        raw = str(claim.get("raw_text") or "").strip()
        if _skip_claim(raw):
            continue
        dedupe_key = (sid, normalize_text(raw))
        if dedupe_key in seen_text:
            continue
        seen_text.add(dedupe_key)
        claim_id = str(claim.get("claim_id") or "")
        layers = _layers_for(sid, category)
        section = sections.get(sid, {})
        title = str(section.get("title") or sid)
        source_url, source_revision = SOURCE_INFO.get(sid[:2], (None, None))
        modality = _modality(raw)
        if modality not in ALLOWED_MODALITIES:
            modality = "原則"
        rule_id = "QUANSHU-CLAIM-RULE-" + claim_id.removeprefix("QUANSHU-")
        condition = _condition_for(sid, category, layers)
        rule = {
            "rule_id": rule_id,
            "description": (
                f"古典原文 claim 規則 {claim_id}（QUANSHU/{sid} {title}）："
                "broad draft 原文條件線索，非固定斷語。"
            ),
            "topic": "pan_variant" if "pan_variant" in layers else "core_inference",
            "rule_kind": "inference",
            "layer_scope": layers,
            "reasoning_moves": _moves(category, layers, sid),
            "modality": modality,
            "condition": condition,
            "conclusion": {
                "summary": (
                    f"《紫微斗數全書》{title} claim {claim_id} 的 broad draft 原文線索；"
                    "只作條件性檢索與假設提示，須合看全盤、時間層與反證，不作固定斷語。"
                ),
                "tags": sorted({
                    "quanshu_claim_rule", "classical_quanshu", "broad_source_rule",
                    "draft", category,
                }),
            },
            "source": [{
                "work": "QUANSHU",
                "line_start": claim.get("line_start"),
                "line_end": claim.get("line_end"),
                "quote": raw,
                "claim_id": claim_id,
                "source_url": source_url,
                "source_revision": source_revision,
            }],
            "review_status": "draft",
        }
        disambiguation = classify_rule(rule)
        rule["conclusion"]["disambiguation"] = disambiguation
        rule["conclusion"]["tags"] = sorted({
            *rule["conclusion"]["tags"],
            f"broad_ambiguity_{disambiguation['ambiguity_level']}",
        })
        rules.append(rule)
    return rules


def _validate_claim_rules(rules: list[dict[str, Any]], lines: list[str]) -> list[str]:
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
        if not collect_predicates(rule.get("condition")):
            errors.append(f"{rid}: no condition predicates")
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
            errors.append(f"{rid}: missing claim_id in source")
        if not str(rule.get("description") or "").strip():
            errors.append(f"{rid}: empty description")
        if not str((rule.get("conclusion") or {}).get("summary") or "").strip():
            errors.append(f"{rid}: empty conclusion summary")
        dis = (rule.get("conclusion") or {}).get("disambiguation")
        if not isinstance(dis, dict) or dis.get("ambiguity_level") not in {"low", "medium", "high"}:
            errors.append(f"{rid}: missing broad-rule disambiguation metadata")
        else:
            expected_dis = classify_rule(rule)
            if dis.get("ambiguity_level") != expected_dis.get("ambiguity_level"):
                errors.append(f"{rid}: disambiguation ambiguity_level out of date")
            if dis.get("inference_eligibility") != expected_dis.get("inference_eligibility"):
                errors.append(f"{rid}: disambiguation inference_eligibility out of date")
            if bool(dis.get("background_only")) != bool(expected_dis.get("background_only")):
                errors.append(f"{rid}: disambiguation background_only out of date")
            if not isinstance(dis.get("reasons"), list) or not dis.get("reasons"):
                errors.append(f"{rid}: disambiguation reasons must be non-empty")
            if not str(dis.get("usage_note") or "").strip():
                errors.append(f"{rid}: disambiguation usage_note missing")
            tags = set((rule.get("conclusion") or {}).get("tags") or [])
            if f"broad_ambiguity_{dis.get('ambiguity_level')}" not in tags:
                errors.append(f"{rid}: missing broad_ambiguity tag")
    return errors


def build_document() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "ruleset_version": _ruleset_version(),
        "rules": build_claim_rules(),
    }


def write_document() -> dict[str, Any]:
    doc = build_document()
    lines = QUANSHU_LINES_PATH.read_text(encoding="utf-8").splitlines()
    errors = _validate_claim_rules(doc["rules"], lines)
    if errors:
        raise ValueError("claim rule validation failed: " + "; ".join(errors[:8]))
    _write_yaml(OUTPUT_PATH, doc)
    return {"claim_rules": len(doc["rules"]), "ruleset_version": doc["ruleset_version"]}


def check_document() -> list[str]:
    doc = build_document()
    lines = QUANSHU_LINES_PATH.read_text(encoding="utf-8").splitlines()
    errors = _validate_claim_rules(doc["rules"], lines)
    if not OUTPUT_PATH.exists():
        errors.append(f"quanshu_claim_rules.yaml missing: {OUTPUT_PATH}")
    else:
        try:
            actual = yaml.safe_load(OUTPUT_PATH.read_text(encoding="utf-8")) or {}
            if actual != doc:
                errors.append("quanshu_claim_rules.yaml is out of date; run scripts.kb.compile_quanshu_claim_rules --write")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"quanshu_claim_rules.yaml unreadable: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile broad QUANSHU claim-level draft rules")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.write:
            print("claim rules written: " + json.dumps(write_document(), ensure_ascii=False, sort_keys=True))
            return 0
        errors = check_document()
        if errors:
            print(f"claim rules invalid: {len(errors)} error(s)", file=sys.stderr)
            for err in errors[:30]:
                print(f"  - {err}", file=sys.stderr)
            return 1
        doc = build_document()
        counts = Counter(r["source"][0]["work"] for r in doc["rules"])
        print(json.dumps({
            "claim_rules": len(doc["rules"]),
            "ruleset_version": doc["ruleset_version"],
            "by_work": dict(sorted(counts.items())),
            "by_ambiguity": {
                level: sum(
                    1 for r in doc["rules"]
                    if ((r.get("conclusion") or {}).get("disambiguation") or {}).get("ambiguity_level") == level
                )
                for level in ("low", "medium", "high")
            },
        }, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
