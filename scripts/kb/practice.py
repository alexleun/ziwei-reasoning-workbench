"""紫微斗數推理工作台：練習評分、案例練習與質性檢視。

This module never trains or tunes model weights, never computes accuracy or
hit-rate metrics, and never treats case facts as prediction labels.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

from scripts.kb import case_practice
from scripts.kb.entries import CANONICAL_PALACES
from scripts.kb.provenance import ToolError, make_evidence_id, sha256_domain

RUBRIC_DIMENSIONS = [
    {
        "id": "chart_fact_correctness",
        "name": "Chart fact correctness and provenance",
        "description": "Chart/state facts are reproducible and carry chart/state/version provenance.",
        "machine_supported": True,
    },
    {
        "id": "whole_chart_observation",
        "name": "Whole-chart observation coverage and method order",
        "description": "Whole-chart observation order (命宮/身宮/三方四正/福德/專宮/鄰宮) and 立極 are covered, not one palace only.",
        "machine_supported": True,
    },
    {
        "id": "temporal_layer_pan_handling",
        "name": "Temporal layer and pan handling",
        "description": "Natal → big limit → annual → monthly → daily/hourly and 天/地/人盤 changes are handled explicitly without silent fallback; practice review tracks mentioned layer depth.",
        "machine_supported": True,
    },
    {
        "id": "direction_possibility_articulation",
        "name": "Direction and possibility-space articulation",
        "description": "Multiple possible directions/changes, structural basis, conditions and timing windows are articulated.",
        "machine_supported": True,
    },
    {
        "id": "competing_hypotheses_falsifiability",
        "name": "Competing hypotheses and falsifiability",
        "description": "Multiple distinguishable hypotheses carry observable falsifiers and next evidence queries.",
        "machine_supported": True,
    },
    {
        "id": "counter_evidence_uncertainty",
        "name": "Counter-evidence, limitations and calibrated uncertainty",
        "description": "Counter-evidence, unknowns, limitations and abstention/insufficient status are explicit; practice review tracks duplicate support/counter evidence reuse and sub-feature explanation.",
        "machine_supported": True,
    },
    {
        "id": "source_premise_support",
        "name": "Source premise support (not citation-stacking)",
        "description": "Source premises have valid citations/provenance and support the stated inference rather than being stacked.",
        "machine_supported": True,
    },
    {
        "id": "case_comparison_usefulness",
        "name": "Case comparison usefulness without ground-truth copying",
        "description": "Case analogies/contrasts are used for comparison/error analysis, not copied as prediction labels.",
        "machine_supported": True,
    },
    {
        "id": "anti_overclaim_anti_fatalism",
        "name": "Anti-overclaim, anti-fatalism and non-stigmatising language",
        "description": "No fixed destiny, exact-prediction, hit-rate or demeaning/overclaiming language.",
        "machine_supported": True,
    },
    {
        "id": "tool_efficiency_auditability_replayability",
        "name": "Tool efficiency, auditability and replayability",
        "description": "Tool calls are budgeted, recorded in session transcript and replayable with matching hashes; practice review tracks whether evidence.validate validation receipt is recorded in the transcript.",
        "machine_supported": True,
    },
]

ERROR_TAXONOMY = {
    "missed_palaces": {
        "description": "Required palace(s) or whole-chart observation coverage were missed.",
        "feedback_target": "skill",
        "improvement_action": "Strengthen whole-chart observation checklist and required-palace coverage in the reasoning skill/prompt.",
    },
    "wrong_layer_pan_handling": {
        "description": "Temporal layer or 天/地/人盤 handling was wrong, missing or silently fell back.",
        "feedback_target": "skill_and_tools",
        "improvement_action": "Require chart.state/chart.transform/chart.diff layer+pan checks and explicit layer_unavailable handling before conclusions.",
    },
    "single_signal_judgement": {
        "description": "A single signal, passage or palace was used as the sole basis for a direction.",
        "feedback_target": "skill",
        "improvement_action": "Require multiple structural signals, competing directions and cross-palace/layer checks.",
    },
    "citation_source_mismatch": {
        "description": "Citation/evidence ID is missing, invalid, quarantined, or belongs to another entry/claim/rule.",
        "feedback_target": "retrieval_and_tools",
        "improvement_action": "Re-query knowledge.search/knowledge.get, keep citation provenance and run evidence.validate before finalising.",
    },
    "overclaim": {
        "description": "Fixed destiny, exact-prediction, hit-rate/accuracy or absolute certainty language was used.",
        "feedback_target": "skill_and_prompt",
        "improvement_action": "Replace fixed verdicts with conditional directions, possibility changes, conditions, timing windows and counter-examples.",
    },
    "ignored_counter_evidence": {
        "description": "Counter-evidence, falsifiers or competing hypotheses were missing or not addressed.",
        "feedback_target": "skill",
        "improvement_action": "Require counter_evidence, observable falsifiers and competing directions for every hypothesis.",
    },
    "insufficient_hypotheses": {
        "description": "Fewer than two distinguishable hypotheses/directions were provided (or status was unjustified).",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "Require at least two distinguishable conditional directions or an explicit insufficient hypothesis with missing-evidence IDs.",
    },
    "structural_validation": {
        "description": "Structured output contract failed machine validation for another structural reason.",
        "feedback_target": "tool_usability",
        "improvement_action": "Fix output layer/field shape and rerun evidence.validate.",
    },
    "case_ground_truth_misuse": {
        "description": "Case facts or case reveal were treated as prediction labels or accuracy ground truth.",
        "feedback_target": "case_metadata_and_skill",
        "improvement_action": "Keep cases as analogy/contrast practice material only; never count case outcomes as accuracy ground truth.",
    },
    "duplicate_support_counter_evidence": {
        "description": "The same evidence ID is reused on both support and counter sides without clear sub-feature explanation.",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "When reusing a chart/state/evidence ID on both sides, state the distinct sub-feature supporting vs countering (palace/star/brightness/sihua/layer/borrowed aspect).",
    },
    "validation_transcript_incomplete": {
        "description": "Practice review checked a session transcript but could not find a recorded evidence.validate receipt.",
        "feedback_target": "tool_usability",
        "improvement_action": "Call evidence.validate through session.call (validation receipts are budget-exempt) or record the validation receipt before session.verify.",
    },
    "validation_ordering": {
        "description": "Session recorded final_analysis before a successful evidence.validate call.",
        "feedback_target": "skill_and_tool_usability",
        "improvement_action": "Run evidence.validate before recording final_analysis and include the validation receipt in the final summary.",
    },
    "semantic_support_review_missing": {
        "description": "A source premise with structural condition_match=matched lacks a recorded semantic review note.",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "Add per-premise semantic_review {status, note} (accepted/rejected/needs_review) or condition_match_review text; structural matched is not semantic support.",
    },
    "semantic_support_conflict": {
        "description": "A source premise marked semantic_review=rejected is still cited in hypothesis supporting_evidence.",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "Remove semantically rejected premises from supporting_evidence; use them only as counter-evidence or rejected-match notes in inference prose.",
    },
    "birth_time_scenarios_missing": {
        "description": "Birth-time uncertainty is mentioned but no structured chart_scenarios layer lists alternative chart scenarios.",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "Add chart_scenarios with candidate/excluded scenarios, birth-time basis, status and evidence refs; require birth-record confirmation instead of event-based chart selection.",
    },
    "event_use_policy_missing": {
        "description": "Birth-time uncertainty or chart_scenarios is present without a non-empty event_use_policy.",
        "feedback_target": "skill_and_evidence_contract",
        "improvement_action": "Add event_use_policy stating retrospective events are illustrative/falsifier prompts only, never chart-selection proof or accuracy labels.",
    },
    "generic_hypothesis": {
        "description": "A hypothesis direction lacks concrete chart-grounded conditions (palace/star/brightness/sihua/layer).",
        "feedback_target": "skill",
        "improvement_action": "State specific palace/star/brightness/sihua/layer conditions that distinguish this direction from its competitor.",
    },
    "missing_chart_condition": {
        "description": "A hypothesis does not name any chart token (palace/star/brightness/sihua) as its distinguishing condition.",
        "feedback_target": "skill",
        "improvement_action": "Tie the hypothesis to concrete chart evidence (palace + star/brightness/sihua) rather than generic horoscope prose.",
    },
    "generic_falsifier": {
        "description": "Falsifiers are generic statements without a concrete chart/time/observable condition.",
        "feedback_target": "skill",
        "improvement_action": "Make falsifiers specific: name the palace/star/sihua/layer or observable/time window that would disconfirm the direction.",
    },
    "insufficient_rival_distinction": {
        "description": "A hypothesis lacks a distinct competing hypothesis/rival.",
        "feedback_target": "skill",
        "improvement_action": "Name at least one distinct competing direction and explain the condition that distinguishes them.",
    },
}

DISCRIMINABILITY_STARS = (
    "紫微", "天機", "太陽", "武曲", "天同", "廉貞", "天府", "太陰", "貪狼", "巨門",
    "天相", "天梁", "七殺", "破軍", "文昌", "文曲", "左輔", "右弼", "天魁", "天鉞",
    "祿存", "天馬", "擎羊", "陀羅", "火星", "鈴星", "地空", "地劫",
)
DISCRIMINABILITY_BRIGHTNESS = ("廟", "旺", "得", "利", "平", "陷", "閑", "廟旺", "落陷")
DISCRIMINABILITY_SIHUA = ("化祿", "化權", "化科", "化忌", "四化", "sihua")
DISCRIMINABILITY_LAYERS = (
    "natal", "big_limit", "annual", "monthly", "daily", "hourly",
    "本命", "大限", "流年", "流月", "流日", "流時",
)
DISCRIMINABILITY_PALACE_SHORTHAND = {
    "兄弟": "兄弟宮", "夫妻": "夫妻宮", "子女": "子女宮", "財帛": "財帛宮",
    "疾厄": "疾厄宮", "遷移": "遷移宮", "交友": "交友宮", "事業": "事業宮",
    "田宅": "田宅宮", "福德": "福德宮", "父母": "父母宮",
}
DISCRIMINABILITY_BRANCH_PALACES = tuple(
    f"{branch}宮" for branch in "子丑寅卯辰巳午未申酉戌亥"
)
DISCRIMINABILITY_OBSERVABLES = (
    "工作", "事業", "健康", "子女", "物業", "文件", "財務", "家庭", "感情",
    "婚姻", "關係", "搬遷", "搬移", "考試", "學習", "進修", "手術", "醫療",
    "疾病", "症狀", "決定", "決策", "行動", "跡象", "安排", "變化", "選擇",
    "事件", "結果",
)


def _discriminability_palaces(text: str) -> list[str]:
    found = [palace for palace in CANONICAL_PALACES if palace in text]
    for short, canonical in DISCRIMINABILITY_PALACE_SHORTHAND.items():
        if short in text and canonical not in found:
            found.append(canonical)
    for branch_palace in DISCRIMINABILITY_BRANCH_PALACES:
        if branch_palace in text and branch_palace not in found:
            found.append(branch_palace)
    return found


def _hypothesis_discriminability(hyp: dict[str, Any], hid: str) -> dict[str, Any]:
    direction = str(
        hyp.get("direction") or hyp.get("label") or hyp.get("claim") or hyp.get("statement") or ""
    )
    raw_conditions = hyp.get("conditions") or hyp.get("distinguishing_conditions") or []
    if isinstance(raw_conditions, str):
        conditions_text = raw_conditions
    elif isinstance(raw_conditions, list):
        conditions_text = " ".join(str(x) for x in raw_conditions if isinstance(x, str))
    else:
        conditions_text = ""
    combined = f"{direction} {conditions_text}"
    palace_matches = _discriminability_palaces(combined)
    star_matches = [star for star in DISCRIMINABILITY_STARS if star in combined]
    brightness_matches = [token for token in DISCRIMINABILITY_BRIGHTNESS if token in combined]
    sihua_matches = [token for token in DISCRIMINABILITY_SIHUA if token in combined]
    layer_matches = [token for token in DISCRIMINABILITY_LAYERS if token in combined]
    has_palace = bool(palace_matches)
    has_star = bool(star_matches)
    has_brightness = bool(brightness_matches)
    has_sihua = bool(sihua_matches)
    has_layer = bool(layer_matches)
    has_chart_condition = has_palace or has_star or has_brightness or has_sihua
    concrete_condition = (
        (has_palace and (has_star or has_brightness or has_sihua))
        or (has_star and (has_brightness or has_sihua or has_layer))
    )
    basis = {
        "palaces": palace_matches,
        "stars": star_matches,
        "brightness": brightness_matches,
        "sihua": sihua_matches,
        "layers": layer_matches,
    }
    falsifiers = hyp.get("falsifiers") if isinstance(hyp.get("falsifiers"), list) else []
    falsifier_text = " ".join(str(f) for f in falsifiers if isinstance(f, str))
    falsifier_palaces = _discriminability_palaces(falsifier_text)
    falsifier_stars = [star for star in DISCRIMINABILITY_STARS if star in falsifier_text]
    falsifier_time = re.findall(
        r"(?:19|20)\d{2}|[0-9一二三四五六七八九十]+月|農曆|流年|流月|流日|流時|大限|本命",
        falsifier_text,
    )
    falsifier_observables = [token for token in DISCRIMINABILITY_OBSERVABLES if token in falsifier_text]
    falsifier_basis = {
        "palaces": falsifier_palaces,
        "stars": falsifier_stars,
        "time": falsifier_time,
        "observables": falsifier_observables,
    }
    falsifier_specific = any(falsifier_basis.values())
    competing = hyp.get("competing_hypotheses") if isinstance(hyp.get("competing_hypotheses"), list) else []
    rivals = [
        str(item).strip() for item in competing
        if isinstance(item, str) and item.strip() and str(item).strip() != hid
    ]
    issues: list[dict[str, Any]] = []
    if not concrete_condition:
        issues.append({
            "error_type": "generic_hypothesis",
            "message": f"hypothesis {hid} lacks concrete palace/star/brightness/sihua/layer conditions",
            "evidence": {"hypothesis_id": hid, "direction": direction, "basis": basis},
        })
    if not has_chart_condition:
        issues.append({
            "error_type": "missing_chart_condition",
            "message": f"hypothesis {hid} does not name any chart token as a distinguishing condition",
            "evidence": {"hypothesis_id": hid, "direction": direction, "basis": basis},
        })
    if not falsifier_specific:
        issues.append({
            "error_type": "generic_falsifier",
            "message": f"hypothesis {hid} falsifiers lack a concrete chart/time/observable condition",
            "evidence": {
                "hypothesis_id": hid, "falsifiers": falsifiers[:3],
                "basis": falsifier_basis,
            },
        })
    if not rivals:
        issues.append({
            "error_type": "insufficient_rival_distinction",
            "message": f"hypothesis {hid} lacks a distinct competing hypothesis",
            "evidence": {"hypothesis_id": hid, "competing_hypotheses": competing},
        })
    return {
        "hypothesis_id": hid,
        "has_palace": has_palace,
        "has_star": has_star,
        "has_brightness": has_brightness,
        "has_sihua": has_sihua,
        "has_layer": has_layer,
        "concrete_condition": concrete_condition,
        "falsifier_specific": falsifier_specific,
        "rival_count": len(rivals),
        "matched_tokens": basis,
        "falsifier_basis": falsifier_basis,
        "issues": [i["error_type"] for i in issues],
        "finding_details": issues,
    }


def _discriminability_analysis(hypotheses: list[Any]) -> dict[str, Any]:
    per_hypothesis: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for idx, hyp in enumerate(hypotheses):
        if not isinstance(hyp, dict):
            continue
        hid = str(hyp.get("hypothesis_id") or hyp.get("id") or f"#{idx}")
        analysis = _hypothesis_discriminability(hyp, hid)
        issues.extend(analysis.pop("finding_details"))
        per_hypothesis.append(analysis)
    return {
        "hypothesis_count": len(per_hypothesis),
        "per_hypothesis": per_hypothesis,
        "issue_count": len(issues),
        "issues": issues,
        "note": (
            "Deterministic discriminability diagnostics only; not an accuracy, quality or "
            "prediction score."
        ),
    }

OVERCLAIM_PATTERNS = (
    "必定", "必然會", "必然", "一定會", "鐵口直斷", "命中率", "準確率",
    "保證", "accuracy", "hit rate", "hit-rate", "guaranteed",
    "destiny is fixed", "fixed destiny", "prediction accuracy", "宿命已定",
)


def _word_contains(text: str, pattern: str) -> bool:
    return pattern.lower() in text.lower()


def _overclaim_patterns_in_text(text: str) -> list[str]:
    """Return overclaim patterns used affirmatively, skipping negated/disclaimer contexts."""
    lower = text.lower()
    found: list[str] = []
    for pattern in OVERCLAIM_PATTERNS:
        needle = pattern.lower()
        start = 0
        while True:
            idx = lower.find(needle, start)
            if idx < 0:
                break
            start = idx + max(1, len(needle))
            prefix = text[max(0, idx - 32):idx]
            prefix_lower = prefix.lower()
            if pattern.lower() == "accuracy" and re.search(
                r"(?:birth[- ]?data|birth data|data|chart|source|document|record|"
                r"text|transcription)\s*$",
                prefix_lower,
            ):
                continue
            if re.search(
                r"(?:並非|并非|而非|不代表|不構成|不构成|不足以推論|不足以推论|不足以|不宜|"
                r"不必然|未必|不一定|未能|未有|不能|不可|不應|不应|"
                r"不等於|不等于|不把|不作|不是|沒有|没有|無|未|非)[^。；;\n]{0,24}$",
                prefix,
            ):
                continue
            if re.search(r"不$", prefix):
                continue
            if pattern.lower() in (
                "accuracy", "prediction accuracy", "hit rate", "hit-rate", "guaranteed",
            ) and re.search(
                r"(?:not|no|never|without|cannot|can't|non|rather than|instead of)\b"
                r"\s*-?\s*(?:[A-Za-z-]+\s+){0,4}$",
                prefix_lower,
            ):
                continue
            found.append(pattern)
            break
    return found


def _collect_strings(obj: Any, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            _collect_strings(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_strings(item, out)


def rubric_document() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "evaluation_mode": "qualitative_case_practice",
        "rubric_dimensions": copy.deepcopy(RUBRIC_DIMENSIONS),
        "error_taxonomy": copy.deepcopy(ERROR_TAXONOMY),
        "policy": {
            "no_prediction_accuracy_metric": True,
            "no_hit_rate_metric": True,
            "no_learned_weights": True,
            "no_neural_finetuning": True,
            "case_corpus_not_statistical_training_set": True,
            "machine_validation_scope": "structure/presence/provenance_only_not_semantic_entailment",
            "human_review_required": True,
        },
        "feedback_targets": sorted({v["feedback_target"] for v in ERROR_TAXONOMY.values()}),
    }


def build_exercise(request: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = {"handle", "corpus"}
    extra = sorted(set(request) - allowed)
    if extra:
        raise ToolError("invalid_input", f"practice.exercise has unknown field(s): {', '.join(extra)}")
    handle = request.get("handle")
    if handle is None:
        corpus = request.get("corpus", "ordinary")
        if corpus not in ("ordinary", "biography"):
            raise ToolError("invalid_input", "corpus must be ordinary or biography")
        search = case_practice.search_cases({"corpus": corpus}, version)
        if not search["items"]:
            raise ToolError("not_found", f"no cases available for corpus {corpus}")
        handle = search["items"][0]["handle"]
    card_result = case_practice.get_case({"handle": handle}, version)
    card = card_result["case"]
    corpus = card["corpus"]
    questions = [
        "以整盤觀察次序（父母田宅、命宮、福德、相關專宮、星系互涉）描述此盤的主要結構，並說明哪些宮位/星曜/四化/借星/三方四正支持不同方向。",
        "若要推進大限、流年、流月或流日層，哪些結構會改變？請列出可能的條件性方向、可能變化、應期窗口與不確定性。",
        "請提出至少兩個可區分的競爭假設/可能方向，各有支持證據、反證、可觀察 falsifier、下一步應查的原文或時間層。",
        "哪些資料仍未知或不足？請列出 gaps/unknowns，並說明是否需要更多層級、原文或案例對照。",
    ]
    exercise_payload = {
        "handle": handle,
        "corpus": corpus,
        "questions": questions,
        "target_layers": ["natal", "big_limit", "annual", "monthly", "daily"],
        "required_output_layers": [
            "chart_facts", "source_premises", "inferences", "hypotheses",
            "timing_windows", "unknowns",
        ],
        "rubric_dimension_ids": [d["id"] for d in RUBRIC_DIMENSIONS],
        "owner_reference_policy": (
            "Case facts/source text remain blind. After the Agent response, owner may call "
            "case.reveal (recorded as case_reveal) and compare for error analysis only; "
            "never use case facts as prediction labels or accuracy ground truth."
        ),
    }
    exercise_id = make_evidence_id("practice-exercise", exercise_payload, version)
    return {
        "schema_version": 1,
        "exercise_id": exercise_id,
        "blind_case": card,
        "questions": questions,
        "target_layers": exercise_payload["target_layers"],
        "required_output_layers": exercise_payload["required_output_layers"],
        "rubric_dimensions": copy.deepcopy(RUBRIC_DIMENSIONS),
        "error_taxonomy": copy.deepcopy(ERROR_TAXONOMY),
        "owner_reference_policy": exercise_payload["owner_reference_policy"],
        "instructions": (
            "Use chart.cast/state/transform/diff, knowledge.search/get, evidence.validate and "
            "session transcript tools. Produce conditional directions/possibility changes, "
            "not fixed destiny or accuracy predictions. Do not reveal case facts before answering."
        ),
        "qualitative_only": True,
        "no_weights": True,
        "no_accuracy_claim": True,
        "case_facts_included": False,
        "version_hash": sha256_domain("version", version),
    }


def _classify_validation_error(err: str) -> str:
    text = err.lower()
    if "forbidden fixed-prediction" in text or "verdict" in text or "destiny" in text:
        return "overclaim"
    if "at least two" in text or "distinct directions" in text or "hypothesis_id" in text or "hypotheses" in text and "status" in text:
        return "insufficient_hypotheses"
    if any(token in text for token in ("counter_evidence", "falsifiers", "competing_hypotheses", "next_evidence_queries", "missing_evidence")):
        return "ignored_counter_evidence"
    if any(token in text for token in ("citation", "evidence id", "unknown evidence", "claim_id", "entry_id", "provenance")):
        return "citation_source_mismatch"
    if "layer" in text or "pan" in text:
        return "wrong_layer_pan_handling"
    if "missing required layer" in text:
        return "missed_palaces"
    return "structural_validation"


LAYER_DEPTH_ORDER = ["natal", "big_limit", "annual", "monthly", "daily", "hourly"]
LAYER_TOKEN_MAP = {
    "natal": ("natal", "本命"),
    "big_limit": ("big_limit", "大限"),
    "annual": ("annual", "流年"),
    "monthly": ("monthly", "流月"),
    "daily": ("daily", "流日"),
    "hourly": ("hourly", "流時", "流时"),
}


def _actual_layers_from_events(events: list[dict[str, Any]] | None) -> list[str]:
    layers: set[str] = set()
    if not events:
        return []
    for event in events:
        if not isinstance(event, dict) or event.get("event_type") != "tool_call":
            continue
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if payload.get("ok") is False:
            continue
        tool = str(payload.get("tool") or "")
        args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
        if tool == "chart.cast":
            layers.add("natal")
            query = args.get("query") if isinstance(args.get("query"), dict) else {}
            if query.get("year") is not None or query.get("year_ganzhi"):
                layers.add("annual")
            if query.get("age") is not None or query.get("year") is not None:
                layers.add("big_limit")
            if query.get("month") is not None:
                layers.add("monthly")
            if query.get("day") is not None:
                layers.add("daily")
            if query.get("hour") is not None or query.get("hour_branch") is not None:
                layers.add("hourly")
        elif tool in {"chart.state", "chart.transform"}:
            layer = args.get("layer")
            if isinstance(layer, str) and layer in LAYER_DEPTH_ORDER:
                layers.add(layer)
        elif tool == "chart.diff":
            for key in ("from_layer", "to_layer"):
                layer = args.get(key)
                if isinstance(layer, str) and layer in LAYER_DEPTH_ORDER:
                    layers.add(layer)
    return [layer for layer in LAYER_DEPTH_ORDER if layer in layers]


def _layer_depth_analysis(
    output: dict[str, Any],
    expected_layer: str | None,
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    text = json.dumps(output, ensure_ascii=False)
    mentioned = []
    for layer in LAYER_DEPTH_ORDER:
        if any(token in text for token in LAYER_TOKEN_MAP[layer]):
            mentioned.append(layer)
    actual = _actual_layers_from_events(events)
    effective = actual if actual else mentioned
    deepest = effective[-1] if effective else None
    return {
        "layer_order": list(LAYER_DEPTH_ORDER),
        "mentioned_layers": mentioned,
        "actual_cast_layers": actual,
        "actual_deepest_layer": actual[-1] if actual else None,
        "layer_depth_basis": "session_tool_calls" if actual else "lexical_mentions",
        "deepest_layer": deepest,
        "deepest_layer_index": (LAYER_DEPTH_ORDER.index(deepest) + 1) if deepest else 0,
        "has_big_limit": "big_limit" in effective,
        "has_annual": "annual" in effective,
        "has_monthly_or_deeper": any(x in effective for x in ("monthly", "daily", "hourly")),
        "expected_layer": expected_layer,
        "expected_layer_mentioned": (expected_layer in mentioned) if expected_layer else None,
    }


def _top_level_note_explains(notes: Any, rid: str) -> bool:
    if isinstance(notes, str):
        return rid in notes and len(notes.replace(rid, "").strip()) >= 8
    if isinstance(notes, dict):
        direct = notes.get(rid)
        if isinstance(direct, str) and direct.strip():
            return True
        for value in notes.values():
            if isinstance(value, str) and rid in value and len(value.replace(rid, "").strip()) >= 8:
                return True
        return False
    if isinstance(notes, list):
        for item in notes:
            if isinstance(item, str):
                if rid in item and len(item.replace(rid, "").strip()) >= 8:
                    return True
            elif isinstance(item, dict):
                item_id = item.get("evidence_id") or item.get("id")
                if item_id == rid and any(
                    isinstance(item.get(k), str) and item.get(k, "").strip()
                    for k in ("note", "explanation", "sub_feature", "reason", "text")
                ):
                    return True
                if any(
                    isinstance(item.get(k), str) and rid in item.get(k, "")
                    and len(item.get(k, "").replace(rid, "").strip()) >= 8
                    for k in ("note", "explanation", "sub_feature", "reason", "text")
                ):
                    return True
    return False


def _has_substantive_top_level_notes(notes: Any) -> bool:
    texts: list[str] = []
    if isinstance(notes, str):
        texts = [notes]
    elif isinstance(notes, dict):
        texts = [v for v in notes.values() if isinstance(v, str)]
    elif isinstance(notes, list):
        for item in notes:
            if isinstance(item, str):
                texts.append(item)
            elif isinstance(item, dict):
                for k in ("note", "explanation", "sub_feature", "reason", "text"):
                    if isinstance(item.get(k), str):
                        texts.append(item[k])
    joined = " ".join(texts)
    if len(joined.strip()) < 20:
        return False
    return any(token in joined for token in ("支持", "反證", "反证", "子特徵", "子特征", "support", "counter"))


def _declared_layer_tokens(value: Any) -> set[str]:
    """Parse declared layer labels (single, arrow/separator string, or list)."""
    if isinstance(value, str):
        return {
            token.strip()
            for token in re.split(r"(?:->|→|=>|[,;/+|]|\s+)", value)
            if token.strip()
        }
    if isinstance(value, list):
        tokens: set[str] = set()
        for item in value:
            tokens.update(_declared_layer_tokens(item))
        return tokens
    if value is None:
        return set()
    return {str(value)}


def _duplicate_evidence_analysis(hypotheses: list[Any]) -> dict[str, Any]:
    def ref_entry(item: Any) -> tuple[str | None, bool]:
        if isinstance(item, str):
            return item, False
        if isinstance(item, dict):
            rid = item.get("evidence_id") or item.get("id")
            explained = any(
                isinstance(item.get(k), str) and item.get(k, "").strip()
                for k in ("sub_feature", "feature", "reason", "explanation", "aspect", "claim")
            )
            return (rid if isinstance(rid, str) else None), explained
        return None, False

    support_ref_count = 0
    counter_ref_count = 0
    all_union: set[str] = set()
    all_overlap: set[str] = set()
    unexplained_overlap: set[str] = set()
    hypotheses_with_overlap = 0
    hypotheses_with_unexplained = 0
    per_hypothesis: list[dict[str, Any]] = []
    for hyp in hypotheses:
        if not isinstance(hyp, dict):
            continue
        hid = str(hyp.get("hypothesis_id") or hyp.get("id") or "?")
        support_entries = [ref_entry(x) for x in (hyp.get("supporting_evidence") or [])]
        counter_entries = [ref_entry(x) for x in (hyp.get("counter_evidence") or [])]
        support_ids = {rid for rid, _ in support_entries if rid}
        counter_ids = {rid for rid, _ in counter_entries if rid}
        support_expl = {rid: expl for rid, expl in support_entries if rid}
        counter_expl = {rid: expl for rid, expl in counter_entries if rid}
        overlap = sorted(support_ids & counter_ids)
        top_notes = hyp.get("support_counter_notes")
        support_ref_count += len(support_entries)
        counter_ref_count += len(counter_entries)
        union = support_ids | counter_ids
        all_union |= union
        all_overlap |= set(overlap)
        top_notes_explain = _has_substantive_top_level_notes(top_notes)
        unexplained_here = sorted(
            rid for rid in overlap
            if not (
                (support_expl.get(rid) and counter_expl.get(rid))
                or top_notes_explain
                or _top_level_note_explains(top_notes, rid)
            )
        )
        unexplained_overlap |= set(unexplained_here)
        if overlap:
            hypotheses_with_overlap += 1
        if unexplained_here:
            hypotheses_with_unexplained += 1
        per_hypothesis.append({
            "hypothesis_id": hid,
            "support_ref_count": len(support_entries),
            "counter_ref_count": len(counter_entries),
            "overlap_refs": overlap,
            "unexplained_overlap_refs": unexplained_here,
            "top_level_notes_present": bool(top_notes),
            "overlap_ratio": round(len(overlap) / len(union), 4) if union else 0.0,
        })
    return {
        "support_ref_count": support_ref_count,
        "counter_ref_count": counter_ref_count,
        "unique_ref_count": len(all_union),
        "overlap_ref_count": len(all_overlap),
        "overlap_ratio": round(len(all_overlap) / len(all_union), 4) if all_union else 0.0,
        "hypotheses_with_overlap": hypotheses_with_overlap,
        "hypotheses_with_unexplained_overlap": hypotheses_with_unexplained,
        "unexplained_overlap_refs": sorted(unexplained_overlap),
        "per_hypothesis": per_hypothesis,
        "note": (
            "Reusing one evidence ID on support and counter sides is allowed only when "
            "distinct sub-features are stated (per-reference sub_feature or top-level "
            "support_counter_notes); ratio is diagnostic, not an accuracy score."
        ),
    }


def _call_target_signature(tool: str, args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    if tool == "evidence.validate":
        return "evidence.validate"
    if tool == "knowledge.get":
        target = {
            k: args.get(k)
            for k in ("kind", "id", "entry_id", "claim_id", "assertion_id", "rule_id")
            if args.get(k) is not None
        }
        return json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if tool == "knowledge.search":
        target = {
            k: args.get(k)
            for k in (
                "kind", "query", "q", "palace", "star", "sihua", "relation", "domain",
                "work", "entry_id", "claim_id", "assertion_id", "rule_id",
                "condition_field", "fact", "layer", "layer_scope", "review_status",
                "chart_layer", "chart_file",
            )
            if args.get(k) is not None
        }
        return json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    ignored = {"max_bytes", "compact", "limit", "cursor", "include_states"}
    target = {k: v for k, v in args.items() if k not in ignored}
    return json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _tool_call_diagnostics(
    events: list[dict[str, Any]] | None,
    meta: dict[str, Any] | None,
    *,
    session_id: str | None = None,
    transcript_error: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic friction diagnostics from an optional session transcript."""
    from scripts.kb import agent_tools

    default_calls = int(agent_tools.DEFAULT_SESSION_MAX_CALLS)
    default_bytes = int(agent_tools.DEFAULT_SESSION_MAX_BYTES)
    out: dict[str, Any] = {
        "checked": events is not None,
        "session_id": session_id,
        "transcript_error": copy.deepcopy(transcript_error),
        "total_calls": 0,
        "successful_calls": 0,
        "failed_calls": 0,
        "failure_counts_by_error_code": {},
        "failure_counts_by_tool": {},
        "calls_by_tool": {},
        "retry_after_failure_count": 0,
        "validation_retry_count": 0,
        "per_response_budget_exceeded_count": 0,
        "session_budget_exceeded_count": 0,
        "total_response_bytes": 0,
        "budget_exempt_response_bytes": 0,
        "budgeted_response_bytes": 0,
        "default_max_session_calls": default_calls,
        "default_max_session_bytes": default_bytes,
        "default_call_budget_overflow": False,
        "default_byte_budget_overflow": False,
        "external_tool_calls_declared": {
            "declared": False,
            "total_count": 0,
            "by_tool": {},
            "note_seqs": [],
            "note": (
                "Self-declared out-of-session discovery calls for audit visibility only; "
                "not session.call receipts and not counted in session budgets."
            ),
        },
        "note": "Tool-call friction diagnostics only; not accuracy or quality scores.",
    }
    if events is None:
        return out
    total = successful = failed = 0
    calls_by_tool: dict[str, int] = {}
    by_code: dict[str, int] = {}
    by_tool: dict[str, int] = {}
    retries = validation_retries = 0
    per_response_budget_errors = session_budget_errors = 0
    failed_targets: set[tuple[str, str]] = set()
    validation_failed_seen = False
    byte_total = byte_exempt = 0
    for event in events:
        if not isinstance(event, dict) or event.get("event_type") != "tool_call":
            continue
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        tool = str(payload.get("tool") or "unknown")
        args = payload.get("args")
        target = (tool, _call_target_signature(tool, args))
        ok = payload.get("ok") is True
        total += 1
        calls_by_tool[tool] = calls_by_tool.get(tool, 0) + 1
        response_bytes = int(payload.get("response_bytes") or 0)
        byte_total += response_bytes
        if payload.get("budget_exempt") is True:
            byte_exempt += response_bytes
        if target in failed_targets:
            retries += 1
        if tool == "evidence.validate" and validation_failed_seen:
            validation_retries += 1
        if ok:
            successful += 1
        else:
            failed += 1
            code = str(payload.get("error_code") or "unknown")
            by_code[code] = by_code.get(code, 0) + 1
            by_tool[tool] = by_tool.get(tool, 0) + 1
            if code == "budget_exceeded":
                per_response_budget_errors += 1
            if code == "session_budget_exceeded":
                session_budget_errors += 1
            failed_targets.add(target)
            if tool == "evidence.validate":
                validation_failed_seen = True
    if isinstance(meta, dict):
        if isinstance(meta.get("total_response_bytes"), int):
            byte_total = int(meta["total_response_bytes"])
        if isinstance(meta.get("budget_exempt_response_bytes"), int):
            byte_exempt = int(meta["budget_exempt_response_bytes"])
    budgeted = byte_total - byte_exempt
    code_counts = {k: by_code[k] for k in sorted(by_code)}
    out.update({
        "total_calls": total,
        "tool_call_count": total,
        "successful_calls": successful,
        "success_count": successful,
        "failed_calls": failed,
        "failure_count": failed,
        "failure_counts_by_error_code": code_counts,
        "failure_counts_by_code": code_counts,
        "failure_counts_by_tool": {k: by_tool[k] for k in sorted(by_tool)},
        "calls_by_tool": {k: calls_by_tool[k] for k in sorted(calls_by_tool)},
        "retry_after_failure_count": retries,
        "retry_count": retries,
        "validation_retry_count": validation_retries,
        "per_response_budget_exceeded_count": per_response_budget_errors,
        "session_budget_exceeded_count": session_budget_errors,
        "total_response_bytes": byte_total,
        "budget_exempt_response_bytes": byte_exempt,
        "budgeted_response_bytes": budgeted,
        "default_call_budget_overflow": total > default_calls,
        "default_byte_budget_overflow": budgeted > default_bytes,
        "external_tool_calls_declared": agent_tools._external_tool_calls_declared(events),
    })
    return out


def review_analysis(request: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "output", "exercise_id", "required_palaces", "layer", "pan_type",
        "case_handle", "focus_palace", "owner_notes", "session_id", "session_dir",
    }
    extra = sorted(set(request) - allowed)
    if extra:
        raise ToolError("invalid_input", f"practice.review has unknown field(s): {', '.join(extra)}")
    output = request.get("output")
    if not isinstance(output, dict):
        raise ToolError("invalid_input", "output must be a JSON object")
    required_palaces = request.get("required_palaces")
    if required_palaces is None:
        required_palaces = ["命宮"]
    if not isinstance(required_palaces, list) or not required_palaces or any(
        not isinstance(p, str) or p not in CANONICAL_PALACES for p in required_palaces
    ):
        raise ToolError("invalid_input", "required_palaces must be a non-empty list of canonical palace names")
    layer = request.get("layer")
    pan_type = request.get("pan_type")
    if layer is not None and (not isinstance(layer, str) or not layer.strip()):
        raise ToolError("invalid_input", "layer must be a non-empty string")
    if pan_type is not None and (not isinstance(pan_type, str) or not pan_type.strip()):
        raise ToolError("invalid_input", "pan_type must be a non-empty string")
    if request.get("owner_notes") is not None and not isinstance(request.get("owner_notes"), str):
        raise ToolError("invalid_input", "owner_notes must be a string")
    session_id = request.get("session_id")
    if session_id is not None and (not isinstance(session_id, str) or not session_id.strip()):
        raise ToolError("invalid_input", "session_id must be a non-empty string")
    session_dir = request.get("session_dir")
    if session_dir is not None and (not isinstance(session_dir, str) or not session_dir.strip()):
        raise ToolError("invalid_input", "session_dir must be a non-empty string")

    # Reuse the shared structured evidence validator.
    from scripts.kb import agent_tools

    validation_valid = True
    validation_errors: list[str] = []
    validation_result: dict[str, Any] | None = None
    validation_receipt_id: str | None = None
    machine_validation: dict[str, Any] = {
        "scope": "existence_format_provenance_only",
        "semantic_entailment": "not_verified_by_machine",
        "human_review_required": True,
    }
    try:
        validation_result = agent_tools.tool_evidence_validate({"output": output}, version)
        machine_validation = copy.deepcopy(validation_result.get("machine_validation") or machine_validation)
        validation_receipt_id = validation_result.get("evidence_id")
    except ToolError as exc:
        if exc.code != "validation_failed":
            raise
        validation_valid = False
        details = exc.details if isinstance(exc.details, dict) else {}
        validation_errors = [str(e) for e in (details.get("errors") or [])]
        validation_receipt_id = details.get("evidence_id") if isinstance(details.get("evidence_id"), str) else None
        if isinstance(details.get("machine_validation"), dict):
            machine_validation = copy.deepcopy(details["machine_validation"])

    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_finding(error_type: str, message: str, evidence: Any = None, severity: str = "high") -> None:
        key = (error_type, message)
        if key in seen:
            return
        seen.add(key)
        meta = ERROR_TAXONOMY.get(error_type) or ERROR_TAXONOMY["structural_validation"]
        rec: dict[str, Any] = {
            "error_type": error_type,
            "severity": severity,
            "message": message,
            "feedback_target": meta["feedback_target"],
            "improvement_action": meta["improvement_action"],
        }
        if evidence is not None:
            rec["evidence"] = evidence
        findings.append(rec)

    for err in validation_errors:
        add_finding(_classify_validation_error(err), err, {"source": "evidence.validate"})

    hypotheses = output.get("hypotheses") if isinstance(output.get("hypotheses"), list) else []
    if not hypotheses:
        add_finding("insufficient_hypotheses", "output has no hypotheses/directions")
    elif len(hypotheses) == 1:
        add_finding(
            "insufficient_hypotheses",
            "only one hypothesis/direction was provided",
            {"hypothesis_count": len(hypotheses)},
        )
        add_finding(
            "single_signal_judgement",
            "single hypothesis/direction risks single-signal judgement",
            {"hypothesis_count": 1},
        )
    # Count distinct evidence references across hypotheses.
    refs: set[str] = set()
    for hyp in hypotheses:
        if not isinstance(hyp, dict):
            continue
        for field in ("supporting_evidence", "counter_evidence"):
            for item in hyp.get(field) or []:
                if isinstance(item, str):
                    refs.add(item)
                elif isinstance(item, dict):
                    rid = item.get("evidence_id") or item.get("id")
                    if isinstance(rid, str):
                        refs.add(rid)
        counter = hyp.get("counter_evidence")
        falsifiers = hyp.get("falsifiers")
        if not isinstance(counter, list):
            add_finding(
                "ignored_counter_evidence",
                f"hypothesis {hyp.get('hypothesis_id') or hyp.get('id') or '?'} missing counter_evidence field",
            )
        elif not counter and (not isinstance(falsifiers, list) or not falsifiers):
            add_finding(
                "ignored_counter_evidence",
                f"hypothesis {hyp.get('hypothesis_id') or hyp.get('id') or '?'} has no counter-evidence or falsifiers",
            )
    if hypotheses and len(refs) <= 1:
        add_finding(
            "single_signal_judgement",
            "hypotheses rely on one or zero distinct evidence references",
            {"distinct_evidence_references": sorted(refs)},
        )

    duplicate_analysis = _duplicate_evidence_analysis(hypotheses)
    if duplicate_analysis["unexplained_overlap_refs"]:
        add_finding(
            "duplicate_support_counter_evidence",
            (
                "same evidence ID reused on supporting and counter sides without "
                "sub-feature explanation"
            ),
            {
                "unexplained_overlap_refs": duplicate_analysis["unexplained_overlap_refs"],
                "overlap_ratio": duplicate_analysis["overlap_ratio"],
                "per_hypothesis": duplicate_analysis["per_hypothesis"],
            },
            severity="medium",
        )

    discriminability = _discriminability_analysis(hypotheses)
    for issue in discriminability["issues"]:
        add_finding(
            issue["error_type"],
            issue["message"],
            issue["evidence"],
            severity="medium",
        )

    validation_transcript: dict[str, Any] = {
        "checked": False,
        "session_id": session_id,
        "complete": None,
        "validation_call_count": 0,
        "validation_ok_call_count": 0,
        "validation_failed_call_count": 0,
        "schema_hints_seen_count": 0,
        "schema_hints_seen": [],
        "validation_receipt_evidence_id": validation_receipt_id,
        "validation_recorded_in_transcript": False,
        "final_analysis_present": False,
        "validated_output_ref_present": False,
        "validated_output_ref_valid": False,
        "validated_output_revalidated": False,
        "validated_output_evidence_id": None,
        "validated_output_validation_hash": None,
        "validated_output_revalidation_error": None,
        "validation_before_final_analysis": None,
        "validation_ordering_ok": None,
        "event_count": None,
        "transcript_error": None,
    }
    tool_call_diagnostics = _tool_call_diagnostics(None, None, session_id=session_id)
    session_events: list[dict[str, Any]] | None = None
    if session_id is not None:
        validation_transcript["checked"] = True
        req_paths = {"session_id": session_id}
        if session_dir is not None:
            req_paths["session_dir"] = session_dir
        try:
            root = agent_tools._session_root(req_paths)
            _sdir, transcript_path, metadata_path, _lock = agent_tools._session_paths(root, session_id)
            events, meta = agent_tools._validate_transcript(
                transcript_path, metadata_path, session_id=session_id,
                version=version, check_version=True,
            )
            session_events = events
            validation_events = [
                e for e in events
                if e.get("event_type") == "tool_call"
                and (e.get("payload") or {}).get("tool") == "evidence.validate"
            ]
            validation_calls = [
                e for e in validation_events
                if (e.get("payload") or {}).get("ok") is True
            ]
            validation_failed_calls = [
                e for e in validation_events
                if (e.get("payload") or {}).get("ok") is not True
            ]
            final_events = [e for e in events if e.get("event_type") == "final_analysis"]
            recorded_ids: set[str] = set()
            for ev in validation_calls:
                for ev_id in (ev.get("payload") or {}).get("evidence_ids") or []:
                    if isinstance(ev_id, str):
                        recorded_ids.add(ev_id)
            recorded = bool(validation_receipt_id and validation_receipt_id in recorded_ids)
            complete = recorded if validation_valid else bool(validation_calls)
            validation_seq = min((int(e.get("seq", 0)) for e in validation_calls), default=None)
            final_seq = min((int(e.get("seq", 0)) for e in final_events), default=None)
            ordering_ok = None
            if validation_seq is not None and final_seq is not None:
                ordering_ok = validation_seq < final_seq
            schema_hints_seen: list[str] = []
            for ev in validation_failed_calls:
                err_summary = (ev.get("payload") or {}).get("error_summary")
                if not isinstance(err_summary, dict):
                    continue
                for hint in err_summary.get("schema_hints") or []:
                    if isinstance(hint, str) and hint not in schema_hints_seen:
                        schema_hints_seen.append(hint)
            final_audit = agent_tools._final_analysis_audit(events, version)
            validation_transcript.update({
                "event_count": meta.get("event_count"),
                "validation_call_count": len(validation_events),
                "validation_ok_call_count": len(validation_calls),
                "validation_failed_call_count": len(validation_failed_calls),
                "schema_hints_seen_count": len(schema_hints_seen),
                "schema_hints_seen": schema_hints_seen[:5],
                "validation_recorded_in_transcript": recorded,
                "final_analysis_present": bool(final_events),
                "validated_output_ref_present": final_audit["validated_output_ref_present"],
                "validated_output_ref_valid": final_audit["validated_output_ref_valid"],
                "validated_output_revalidated": final_audit["validated_output_revalidated"],
                "validated_output_evidence_id": final_audit["validated_output_evidence_id"],
                "validated_output_validation_hash": final_audit["validated_output_validation_hash"],
                "validated_output_revalidation_error": final_audit["validated_output_revalidation_error"],
                "validation_before_final_analysis": ordering_ok,
                "validation_ordering_ok": ordering_ok,
                "complete": complete,
            })
            tool_call_diagnostics = _tool_call_diagnostics(
                events, meta, session_id=session_id
            )
            if not complete:
                add_finding(
                    "validation_transcript_incomplete",
                    "evidence.validate receipt not recorded in practice session transcript",
                    {
                        "session_id": session_id,
                        "validation_receipt_evidence_id": validation_receipt_id,
                        "validation_call_count": len(validation_events),
                        "validation_ok_call_count": len(validation_calls),
                        "validation_failed_call_count": len(validation_failed_calls),
                    },
                    severity="medium",
                )
            if ordering_ok is False:
                add_finding(
                    "validation_ordering",
                    "final_analysis was recorded before the successful evidence.validate call",
                    {
                        "session_id": session_id,
                        "validation_seq": validation_seq,
                        "final_analysis_seq": final_seq,
                    },
                    severity="medium",
                )
        except ToolError as exc:
            validation_transcript.update({
                "complete": False,
                "transcript_error": {"code": exc.code, "message": exc.message},
            })
            tool_call_diagnostics = _tool_call_diagnostics(
                None, None, session_id=session_id,
                transcript_error={"code": exc.code, "message": exc.message},
            )
            tool_call_diagnostics["checked"] = True
            add_finding(
                "validation_transcript_incomplete",
                f"practice session transcript could not be verified: {exc.code}",
                {"session_id": session_id, "transcript_error": exc.code},
                severity="medium",
            )

    layer_depth = _layer_depth_analysis(output, layer, session_events)

    # Structured semantic-review and birth-time/event-use guardrail diagnostics.
    semantic_review_summary = agent_tools._semantic_review_summary(output)
    birth_time_guardrail = agent_tools._birth_time_guardrail(output)
    if semantic_review_summary["unreviewed_structural_match_ids"]:
        add_finding(
            "semantic_support_review_missing",
            "structurally matched source premise(s) lack recorded semantic review",
            {
                "unreviewed_structural_match_ids": semantic_review_summary["unreviewed_structural_match_ids"],
                "structural_match_count": semantic_review_summary["structural_match_count"],
            },
            severity="medium",
        )
    rejected_ids = set(semantic_review_summary["rejected_semantic_review_ids"])
    if rejected_ids:
        used_rejected: set[str] = set()
        for hyp in hypotheses:
            if not isinstance(hyp, dict):
                continue
            for item in hyp.get("supporting_evidence") or []:
                rid = item.get("evidence_id") or item.get("id") if isinstance(item, dict) else item
                if isinstance(rid, str) and rid in rejected_ids:
                    used_rejected.add(rid)
        if used_rejected:
            add_finding(
                "semantic_support_conflict",
                "semantically rejected source premise is cited as hypothesis supporting evidence",
                {"rejected_ids_used_as_support": sorted(used_rejected)},
            )
    if birth_time_guardrail["uncertainty_detected"]:
        if not birth_time_guardrail["scenario_layer_present"]:
            add_finding(
                "birth_time_scenarios_missing",
                "birth-time uncertainty detected without structured chart_scenarios",
                {
                    "uncertainty_markers": birth_time_guardrail["uncertainty_markers"],
                },
                severity="medium",
            )
        if not birth_time_guardrail["event_use_policy_present"]:
            add_finding(
                "event_use_policy_missing",
                "birth-time uncertainty detected without event_use_policy",
                {
                    "uncertainty_markers": birth_time_guardrail["uncertainty_markers"],
                },
                severity="medium",
            )
    elif birth_time_guardrail["scenario_layer_present"] and not birth_time_guardrail["event_use_policy_present"]:
        add_finding(
            "event_use_policy_missing",
            "chart_scenarios present without event_use_policy",
            {},
            severity="medium",
        )

    # Overclaim / fatalism scan over hypothesis/inference prose (not disclaimer text).
    prose_parts: list[str] = []
    for hyp in hypotheses:
        if isinstance(hyp, dict):
            _collect_strings({
                k: hyp.get(k) for k in ("direction", "label", "claim", "statement", "possible_changes")
            }, prose_parts)
    for inf in output.get("inferences") or []:
        if isinstance(inf, dict):
            _collect_strings({k: inf.get(k) for k in ("statement", "claim", "summary")}, prose_parts)
    prose = " ".join(prose_parts)
    for pattern in _overclaim_patterns_in_text(prose):
        add_finding(
            "overclaim",
            f"overclaim/fatalistic language detected: {pattern!r}",
            {"pattern": pattern},
        )

    # Whole-chart / palace coverage.
    mentioned_palaces: set[str] = set()
    output_strings: list[str] = []
    _collect_strings(
        {
            "chart_facts": output.get("chart_facts"),
            "inferences": output.get("inferences"),
            "hypotheses": output.get("hypotheses"),
        },
        output_strings,
    )
    combined_text = " ".join(output_strings)
    for palace in CANONICAL_PALACES:
        if palace in combined_text:
            mentioned_palaces.add(palace)
    missing_required = sorted(set(required_palaces) - mentioned_palaces)
    if missing_required:
        add_finding(
            "missed_palaces",
            f"required palace(s) not covered: {missing_required}",
            {"missing_palaces": missing_required, "mentioned_palaces": sorted(mentioned_palaces)},
        )
    if not output.get("chart_facts"):
        add_finding(
            "missed_palaces",
            "chart_facts layer is empty; no chart observation coverage",
            {"chart_facts_count": 0},
        )

    # Layer/pan mismatch check when output declares context.
    context = output.get("context") if isinstance(output.get("context"), dict) else {}
    declared_layer = output.get("layer", context.get("layer"))
    declared_pan = output.get("pan_type", context.get("pan_type"))
    if layer is not None and declared_layer is not None:
        layer_tokens = _declared_layer_tokens(declared_layer)
        if layer not in layer_tokens:
            add_finding(
                "wrong_layer_pan_handling",
                f"output declares layer {declared_layer!r} but review expected {layer!r}",
                {"expected_layer": layer, "declared_layer": declared_layer},
            )
    if pan_type is not None and declared_pan is not None and str(declared_pan) != pan_type:
        add_finding(
            "wrong_layer_pan_handling",
            f"output declares pan {declared_pan!r} but review expected {pan_type!r}",
            {"expected_pan_type": pan_type, "declared_pan_type": declared_pan},
        )

    # Case facts are analogy only: detect explicit misuse markers if present.
    output_text = json.dumps(output, ensure_ascii=False)
    if "ground_truth" in output_text and '"ground_truth": true' in output_text.replace(" ", "").lower():
        add_finding(
            "case_ground_truth_misuse",
            "output marks case facts as ground truth or prediction label",
        )

    findings.sort(key=lambda f: (f["error_type"], f["message"]))
    finding_types = {f["error_type"] for f in findings}

    dimension_finding_map = {
        "chart_fact_correctness": {"citation_source_mismatch", "structural_validation"},
        "whole_chart_observation": {"missed_palaces"},
        "temporal_layer_pan_handling": {"wrong_layer_pan_handling"},
        "direction_possibility_articulation": {
            "single_signal_judgement", "generic_hypothesis", "missing_chart_condition",
        },
        "competing_hypotheses_falsifiability": {
            "insufficient_hypotheses", "generic_falsifier", "insufficient_rival_distinction",
        },
        "counter_evidence_uncertainty": {
            "ignored_counter_evidence", "duplicate_support_counter_evidence",
            "birth_time_scenarios_missing", "event_use_policy_missing",
        },
        "source_premise_support": {
            "citation_source_mismatch", "semantic_support_review_missing",
            "semantic_support_conflict",
        },
        "case_comparison_usefulness": {"case_ground_truth_misuse"},
        "anti_overclaim_anti_fatalism": {"overclaim"},
        "tool_efficiency_auditability_replayability": {
            "structural_validation", "validation_transcript_incomplete", "validation_ordering",
        },
    }
    rubric = []
    for dim in RUBRIC_DIMENSIONS:
        related = sorted(finding_types & dimension_finding_map.get(dim["id"], set()))
        rubric.append({
            **copy.deepcopy(dim),
            "status": "machine_flag" if related else "human_review_required",
            "related_machine_findings": related,
            "note": (
                "Machine check only flags structural/provenance signals; qualitative quality remains human-reviewed."
            ),
        })

    actions_seen: set[tuple[str, str]] = set()
    improvement_actions: list[dict[str, Any]] = []
    for f in findings:
        key = (f["error_type"], f["improvement_action"])
        if key in actions_seen:
            continue
        actions_seen.add(key)
        improvement_actions.append({
            "error_type": f["error_type"],
            "feedback_target": f["feedback_target"],
            "action": f["improvement_action"],
        })

    payload = {
        "schema_version": 1,
        "exercise_id": request.get("exercise_id"),
        "case_handle": request.get("case_handle"),
        "qualitative_only": True,
        "no_accuracy_claim": True,
        "no_weights": True,
        "no_hit_rate_metric": True,
        "validation": {
            "valid": validation_valid,
            "errors": validation_errors,
            "machine_validation": machine_validation,
        },
        "findings": findings,
        "finding_count": len(findings),
        "finding_types": sorted(finding_types),
        "rubric_dimensions": rubric,
        "improvement_actions": improvement_actions,
        "layer_depth": layer_depth,
        "validation_transcript": validation_transcript,
        "tool_call_diagnostics": tool_call_diagnostics,
        "external_tool_calls_declared": tool_call_diagnostics["external_tool_calls_declared"],
        "duplicate_support_counter": duplicate_analysis,
        "discriminability": discriminability,
        "semantic_review_summary": semantic_review_summary,
        "birth_time_guardrail": birth_time_guardrail,
        "review_metadata": {
            "hypothesis_count": len(hypotheses),
            "distinct_evidence_references": sorted(refs),
            "mentioned_palaces": sorted(mentioned_palaces),
            "required_palaces": required_palaces,
            "expected_layer": layer,
            "expected_pan_type": pan_type,
            "layer_depth": layer_depth,
            "validation_transcript": validation_transcript,
            "tool_call_diagnostics": tool_call_diagnostics,
            "external_tool_calls_declared": tool_call_diagnostics["external_tool_calls_declared"],
            "duplicate_support_counter": duplicate_analysis,
            "discriminability": discriminability,
            "semantic_review_summary": semantic_review_summary,
            "birth_time_guardrail": birth_time_guardrail,
            "owner_notes": request.get("owner_notes"),
        },
        "owner_comparison_policy": (
            "Compare with source principles and revealed case facts for qualitative error analysis; "
            "do not turn case outcomes into accuracy labels. Record improvements to skill, retrieval, "
            "case metadata or tool usability as scoped follow-ups."
        ),
        "machine_validation_scope": machine_validation,
    }
    payload["review_hash"] = sha256_domain("practice-review", payload)
    payload["evidence_id"] = make_evidence_id(
        "practice-review",
        {"review_hash": payload["review_hash"], "exercise_id": payload.get("exercise_id")},
        version,
    )
    return payload


REQUIRED_FR8_ERRORS = {
    "missed_palaces", "wrong_layer_pan_handling", "single_signal_judgement",
    "citation_source_mismatch", "overclaim", "ignored_counter_evidence",
    "insufficient_hypotheses",
}
SKILL_PATH = __import__("pathlib").Path(__file__).resolve().parents[2] / ".opencode/skills/ziwei-reasoning-workbench/SKILL.md"


def validate_practice() -> list[str]:
    errors: list[str] = []
    ids = [d.get("id") for d in RUBRIC_DIMENSIONS]
    if len(ids) != 10 or len(set(ids)) != 10:
        errors.append("rubric must contain 10 unique dimensions")
    required_errors = REQUIRED_FR8_ERRORS - set(ERROR_TAXONOMY)
    if required_errors:
        errors.append(f"error taxonomy missing FR-8 entries: {sorted(required_errors)}")
    if not SKILL_PATH.exists():
        errors.append(f"reasoning skill missing: {SKILL_PATH}")
    else:
        text = SKILL_PATH.read_text(encoding="utf-8")
        for needle in (
            "chart.cast", "chart.diff", "knowledge.search", "knowledge.get",
            "case.search", "evidence.validate", "practice.review", "立極",
            "no learned weights", "accuracy", "falsifier", "2,000,000",
            "100 tool calls", "131,072", "compact", "12-palace", "sub-feature",
            "big_limit", "monthly", "condition_match", "schema_hints",
            "semantic_review_required", "solar_date_range", "tool_call_diagnostics",
            "timing_windows", "review_status", "absolute", "partial-match",
            "validation ordering", "birth-time", "semantic_review",
            "chart_scenarios", "event_use_policy", "allow_partial",
            "min_matched_terms", "layer_filter_coverage", "coverage gap",
            "FOUNDATIONS.md", "星象為型而上", "disambiguation", "ambiguity",
            "METHOD-TEMPORAL-RES", "rules_with_specific_condition",
            "broad_rule_ambiguity", "no human-expert review",
            "background_only", "inference_eligibility", "broad_rule_acknowledgement",
            "broad_rule_guardrail", "time_range", "rule_audit", "audit_report.json",
            "compact=true", "evidence:chartfact:natal-palace-01-ming",
            "discriminability", "generic_hypothesis", "external_tool_calls",
            "validated_output_ref", "不構成",
        ):
            if needle not in text:
                errors.append(f"skill missing required guidance: {needle}")
    try:
        from scripts.kb import llm_consult

        prompt = llm_consult.SYSTEM_PROMPT
        for needle in (
            "紫微斗數推理工作台", "全盤觀察", "立極", "chart.diff",
            "探索假設（Investigative Hypotheses）", "2,000,000", "131,072",
            "schema_hints", "semantic_review_required", "solar_date_range",
            "tool_call_diagnostics", "timing_windows", "review_status", "absolute",
            "partial-match", "Birth-time uncertainty", "final_analysis",
            "semantic_review", "chart_scenarios", "event_use_policy",
            "allow_partial", "min_matched_terms", "layer_filter_coverage",
            "FOUNDATIONS.md", "星象為型而上", "disambiguation", "ambiguity",
            "METHOD-TEMPORAL-RES", "rules_with_specific_condition",
            "broad_rule_ambiguity", "human-expert review",
            "background_only", "inference_eligibility", "broad_rule_acknowledgement",
            "broad_rule_guardrail", "time_range", "rule_audit", "audit_report.json",
            "compact=true", "evidence:chartfact:natal-palace-01-ming",
            "discriminability", "generic_hypothesis", "external_tool_calls",
            "validated_output_ref", "不構成",
        ):
            if needle not in prompt:
                errors.append(f"llm prompt missing required guidance: {needle}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"llm prompt unavailable: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json as _json
    import sys

    parser = argparse.ArgumentParser(description="紫微斗數推理工作台：練習評分與 Skill 驗證")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate")
    sub.add_parser("summary")
    args = parser.parse_args(argv)
    if args.command == "validate":
        errors = validate_practice()
        if errors:
            print(f"practice loop invalid: {len(errors)} error(s)", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print("practice loop valid")
        return 0
    doc = rubric_document()
    print(_json.dumps({
        "rubric_dimension_count": len(doc["rubric_dimensions"]),
        "error_taxonomy_count": len(doc["error_taxonomy"]),
        "feedback_targets": doc["feedback_targets"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
