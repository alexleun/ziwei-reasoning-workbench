"""Project 2.0 M3 case practice retrieval: blind search, qualitative handles and reveal.

Cases are analogy/practice material only, never verified ground truth or
prediction labels. Similarity uses fixed structural and birth-quality feature
constants; no learned weights, source popularity or platform shortcuts.
"""
from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from scripts.kb import biography as bio
from scripts.kb import ordinary_cases as oc
from scripts.kb.entries import CANONICAL_PALACES, canonical_star_names
from scripts.kb.provenance import ToolError, canonical_json, make_evidence_id, require_absolute_chart_file, sha256_domain
from zwds.calendar import BRANCHES
from zwds.chart import build_chart
from zwds.errors import CalendarError, ChartError, InputValidationError
from zwds.rules import load_ruleset, validate_ruleset
from zwds.state import ALLOWED_LAYERS, PALACE_ORDER, YishuStateError, build_state_snapshot

# Fixed static feature weights (not learned/calibration weights).
FEATURE_WEIGHTS = {
    "ming_branch": 12,
    "shen_branch": 4,
    "wuxing_ju": 10,
    "life_master": 3,
    "body_master": 3,
    "main_star_combo": 12,
    "sihua": 4,
    "palace_main_stars": 3,
    "empty_palace_count": 2,
    "focus_palace_main_stars": 8,
    "focus_palace_branch": 4,
}
BIRTH_QUALITY_WEIGHTS = {
    "documented_time": 3,
    "approximate_time": 2,
    "branch_only": 1,
    "date_only": 0,
    "unknown": 0,
}
CORPUS_NAMES = ("ordinary", "biography")
ORDINARY_REVEAL_FIELDS = (
    "identity", "birth_data", "presenting_topics", "life_facts", "notes",
    "source", "source_chart_claims", "curation",
)
BIOGRAPHY_REVEAL_FIELDS = (
    "identity", "birth_data", "birth_time_confidence", "birth_time_basis",
    "birth_location", "birth_sources", "biography_events",
    "pre_registered_checks", "alignment", "notes",
)
ORDINARY_DEFAULT_REVEAL = (
    "identity", "birth_data", "presenting_topics", "life_facts", "notes", "source",
    "curation",
)
BIOGRAPHY_DEFAULT_REVEAL = (
    "identity", "birth_data", "birth_time_confidence", "birth_time_basis",
    "birth_location", "birth_sources", "biography_events", "notes", "alignment",
)
ANALOGY_NOTE = (
    "Cases are analogy/practice material only; reported facts are not verified "
    "ground truth and must not be counted as prediction labels or accuracy ground truth."
)
TIMING_NOTE = (
    "Case timing may be relative, self-reported or historically approximate; do not "
    "treat a post/publication date as an exact event year."
)

_CACHE: dict[str, Any] = {}


@lru_cache(maxsize=1)
def _ruleset():
    ruleset = load_ruleset()
    errors = validate_ruleset(ruleset)
    if errors:
        raise ToolError("internal_error", "ruleset validation failed", details={"errors": errors[:5]})
    return ruleset


def _corpus_signature(corpus: str) -> str:
    paths: list[Path] = []
    if corpus == "ordinary":
        paths.append(oc.ORDINARY_DIR / "cases.yaml")
        shards = oc.ORDINARY_DIR / "cases.d"
        if shards.exists():
            paths.extend(sorted(shards.glob("*.yaml")))
    else:
        paths.append(bio.MANIFEST_PATH)
        paths.extend(sorted((bio.BIO_DIR / "cases").glob("*.yaml")))
        paths.extend(sorted((bio.BIO_DIR / "alignments").glob("*.yaml")))
    payload = []
    for path in paths:
        if path.exists():
            st = path.stat()
            payload.append([str(path.relative_to(oc.ROOT)), st.st_mtime_ns, st.st_size])
    return sha256_domain("case-corpus-signature", payload)


def _load_corpus(corpus: str) -> list[dict[str, Any]]:
    sig = _corpus_signature(corpus)
    key = f"corpus:{corpus}:{sig}"
    if key in _CACHE:
        return _CACHE[key]
    if corpus == "ordinary":
        cases = oc.load_cases()
        records = [{"corpus": "ordinary", "case_id": str(c["case_id"]), "case": c} for c in cases]
    else:
        _manifest, cases, alignments = bio.load_curated()
        records = [
            {
                "corpus": "biography",
                "case_id": str(cid),
                "case": copy.deepcopy(cases[cid]),
                "alignment": copy.deepcopy(alignments.get(cid) or {}),
            }
            for cid in sorted(cases)
        ]
    _CACHE[key] = records
    return records


def _case_handle(corpus: str, case_id: str) -> str:
    digest = sha256_domain("case-handle", {"corpus": corpus, "case_id": case_id})
    return f"case:{corpus}:{digest.split(':')[-1][:24]}"


def _resolve_record(handle: Any) -> dict[str, Any]:
    if not isinstance(handle, str) or not handle.startswith("case:"):
        raise ToolError("invalid_handle", "case handle must be a handle returned by case.search")
    parts = handle.split(":")
    if len(parts) != 3 or parts[1] not in CORPUS_NAMES:
        raise ToolError("invalid_handle", f"invalid case handle: {handle!r}")
    corpus = parts[1]
    for record in _load_corpus(corpus):
        if _case_handle(corpus, record["case_id"]) == handle:
            return record
    raise ToolError("invalid_handle", "unknown or stale case handle")


def _birth_for_case(case: dict[str, Any], corpus: str) -> dict[str, Any] | None:
    birth = case.get("birth_data")
    if not isinstance(birth, dict):
        return None
    time = birth.get("time")
    branch = birth.get("time_branch")
    if corpus == "biography":
        confidence = case.get("birth_time_confidence")
        if confidence not in bio.ELIGIBLE_CONFIDENCES or not isinstance(time, str) or not time.strip():
            return None
    if not isinstance(time, str) or not time.strip():
        if not isinstance(branch, str) or not branch.strip():
            return None
        out = {k: birth[k] for k in ("calendar", "date", "time_branch", "gender", "location", "leap", "dst", "year_ganzhi") if k in birth and birth[k] is not None}
    else:
        out = {k: birth[k] for k in ("calendar", "date", "time", "gender", "location", "leap", "dst", "year_ganzhi") if k in birth and birth[k] is not None}
    return out


def extract_chart_features(chart: dict[str, Any], layer: str = "natal") -> dict[str, Any]:
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
    if layer not in ALLOWED_LAYERS:
        raise ToolError("invalid_input", f"invalid layer: {layer!r}", details={"allowed_layers": sorted(ALLOWED_LAYERS)})
    try:
        state = build_state_snapshot(chart, layer=layer)
    except YishuStateError as exc:
        msg = str(exc)
        if "layer not available" in msg:
            raise ToolError("layer_unavailable", msg, details={"layer": layer}) from exc
        raise ToolError("invalid_input", msg) from exc
    anchors = state.get("anchors") or {}
    palaces = state.get("palaces") or []
    main_by_palace: dict[str, list[str]] = {}
    all_by_palace: dict[str, list[str]] = {}
    branches: dict[str, str] = {}
    brightness: dict[str, str] = {}
    for node in palaces:
        pname = str(node.get("palace"))
        mains = sorted(
            str(s.get("name")) for s in (node.get("main_stars") or []) if isinstance(s, dict) and s.get("name")
        )
        stars = sorted(
            str(s.get("name")) for s in (node.get("stars") or []) if isinstance(s, dict) and s.get("name")
        )
        main_by_palace[pname] = mains
        all_by_palace[pname] = stars
        branches[pname] = str(node.get("branch") or "")
        for s in node.get("main_stars") or []:
            if isinstance(s, dict) and s.get("name"):
                brightness[f"{pname}.{s['name']}"] = str(s.get("brightness") or "")
    ming_mains = main_by_palace.get("命宮", [])
    sihua = copy.deepcopy((state.get("sihua") or {}).get("active") or {})
    positions = copy.deepcopy((state.get("sihua") or {}).get("positions") or {})
    empty_palaces = sorted(p for p in PALACE_ORDER if not main_by_palace.get(p))
    borrowed_palaces = sorted(
        str(node.get("palace")) for node in palaces if isinstance(node, dict) and node.get("borrowed_from")
    )
    return {
        "chart_available": True,
        "layer": layer,
        "pan_type": anchors.get("pan_type") or chart.get("pan_type") or "heaven",
        "ming_branch": anchors.get("layer_ming_branch"),
        "natal_ming_branch": anchors.get("ming_branch"),
        "shen_branch": anchors.get("shen_branch"),
        "wuxing_ju": anchors.get("wuxing_ju"),
        "life_master": anchors.get("life_master"),
        "body_master": anchors.get("body_master"),
        "main_star_combo": "+".join(ming_mains) if ming_mains else "空宮",
        "main_stars_by_palace": main_by_palace,
        "all_stars_by_palace": all_by_palace,
        "palace_branches": branches,
        "sihua": sihua,
        "sihua_placements": positions,
        "empty_palaces": empty_palaces,
        "empty_palace_count": len(empty_palaces),
        "borrowed_palaces": borrowed_palaces,
        "brightness": brightness,
        "layer_metadata": copy.deepcopy(state.get("layer_metadata") or {}),
    }


def _unavailable_features(layer: str, reason: str) -> dict[str, Any]:
    return {
        "chart_available": False,
        "layer": layer,
        "reason": reason,
    }


def _features_for_cases(corpus: str, query: dict[str, Any] | None, layer: str) -> dict[str, dict[str, Any]]:
    sig = _corpus_signature(corpus)
    query_key = canonical_json(query or {})
    cache_key = f"features:{corpus}:{sig}:{layer}:{query_key}"
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    out: dict[str, dict[str, Any]] = {}
    for record in _load_corpus(corpus):
        cid = record["case_id"]
        birth = _birth_for_case(record["case"], corpus)
        if birth is None:
            out[cid] = _unavailable_features(
                layer, "birth_time_insufficient_for_chart" if corpus == "biography" else "birth_data_unavailable"
            )
            continue
        try:
            chart = build_chart(birth, ruleset=_ruleset(), pan_type="heaven", query=query or None)
        except Exception as exc:  # noqa: BLE001
            out[cid] = _unavailable_features(layer, f"chart_build_failed:{type(exc).__name__}")
            continue
        layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
        if layer != "natal" and not isinstance(layers.get(layer), dict):
            out[cid] = _unavailable_features(layer, "layer_unavailable_for_case_chart")
            continue
        try:
            out[cid] = extract_chart_features(chart, layer=layer)
        except ToolError as exc:
            out[cid] = _unavailable_features(layer, exc.code)
    _CACHE[cache_key] = out
    return out


def _normalize_query(request: dict[str, Any]) -> dict[str, Any] | None:
    query = request.get("query")
    if query is None:
        return None
    if not isinstance(query, dict):
        raise ToolError("invalid_input", "query must be a JSON object")
    return copy.deepcopy(query)


def _chart_from_search_request(request: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
    layer = request.get("layer", "natal")
    if not isinstance(layer, str) or layer not in ALLOWED_LAYERS:
        raise ToolError("invalid_input", f"invalid layer: {layer!r}", details={"allowed_layers": sorted(ALLOWED_LAYERS)})
    query = _normalize_query(request)
    chart = None
    if "chart" in request or "chart_file" in request:
        if "chart" in request and "chart_file" in request:
            raise ToolError("invalid_input", "provide only one of chart or chart_file")
        if "chart_file" in request:
            path_val = request["chart_file"]
            if not isinstance(path_val, str) or not path_val.strip():
                raise ToolError("invalid_input", "chart_file must be a non-empty path string")
            path = require_absolute_chart_file(path_val)
            if not path.exists():
                raise ToolError("invalid_input", f"chart_file not found: {path_val}")
            try:
                chart = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                raise ToolError("invalid_input", f"invalid chart_file JSON: {exc}") from exc
        else:
            chart = request["chart"]
        if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
            raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
        # Validate requested layer explicitly for the query chart.
        extract_chart_features(chart, layer=layer)
    elif "birth" in request:
        birth = request["birth"]
        if not isinstance(birth, dict):
            raise ToolError("invalid_input", "birth must be a JSON object")
        pan = request.get("pan_type", request.get("pan"))
        if pan is None:
            pan = "heaven"
        if not isinstance(pan, str) or pan.strip().lower() not in {
            "heaven", "earth", "human", "天盤", "天盘", "地盤", "地盘", "人盤", "人盘"
        }:
            raise ToolError("invalid_input", f"pan_type must be heaven/earth/human: {pan!r}")
        pan_aliases = {
            "heaven": "heaven", "天盤": "heaven", "天盘": "heaven",
            "earth": "earth", "地盤": "earth", "地盘": "earth",
            "human": "human", "人盤": "human", "人盘": "human",
        }
        pan_norm = pan_aliases[pan.strip().lower()]
        try:
            chart = build_chart(birth, ruleset=_ruleset(), pan_type=pan_norm, query=query or None)
        except (InputValidationError, CalendarError, ChartError, ValueError, KeyError, TypeError) as exc:
            raise ToolError("invalid_input", str(exc)) from exc
        extract_chart_features(chart, layer=layer)
    return chart, layer, query


def _topics_for(record: dict[str, Any]) -> set[str]:
    if record["corpus"] == "ordinary":
        return {str(t) for t in (record["case"].get("presenting_topics") or [])}
    case = record["case"]
    topics = {str(e.get("event_type")) for e in (case.get("biography_events") or []) if isinstance(e, dict)}
    topics.add("biography")
    return topics


def _parse_hhmm_minutes(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    match = re.match(r"^\s*(\d{1,2}):(\d{2})(?::\d{2})?\s*$", value)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


SHICHEN_BOUNDARY_MINUTES = tuple(range(60, 24 * 60, 120))
BIRTH_TIME_BOUNDARY_WINDOW_MINUTES = 10


def _birth_branch_for_case(case: dict[str, Any]) -> str | None:
    birth = case.get("birth_data") if isinstance(case.get("birth_data"), dict) else {}
    branch = birth.get("time_branch")
    if isinstance(branch, str) and branch in BRANCHES:
        return branch
    minutes = _parse_hhmm_minutes(birth.get("time"))
    if minutes is None:
        return None
    hour = minutes // 60
    return BRANCHES[((hour + 1) // 2) % 12]


def _birth_time_near_shichen_boundary(case: dict[str, Any]) -> bool:
    birth = case.get("birth_data") if isinstance(case.get("birth_data"), dict) else {}
    minutes = _parse_hhmm_minutes(birth.get("time"))
    if minutes is None:
        return False
    return any(
        abs(minutes - boundary) <= BIRTH_TIME_BOUNDARY_WINDOW_MINUTES
        for boundary in SHICHEN_BOUNDARY_MINUTES
    )


def _mentioned_time_branches(text: str) -> set[str]:
    found: set[str] = set()
    for branch in BRANCHES:
        tokens = (
            f"{branch}時", f"{branch}时",
            f"時辰{branch}", f"时辰{branch}",
            f"時支{branch}", f"时支{branch}",
            f"生時{branch}", f"生时{branch}",
            f"time_branch:{branch}", f"time_branch: {branch}",
            f"time_branch={branch}",
        )
        if any(token in text for token in tokens):
            found.add(branch)
    for match in re.finditer(
        r"(?:時辰|时辰|時支|时支|生時|生时|生於|生于|出生於|出生于)\s*[:：為为是=]?\s*"
        r"([子丑寅卯辰巳午未申酉戌亥])",
        text,
    ):
        found.add(match.group(1))
    for match in re.finditer(r"([子丑寅卯辰巳午未申酉戌亥])\s*(?:時|时)", text):
        found.add(match.group(1))
    return found


def _birth_time_discrepancy_likely(case: dict[str, Any]) -> bool:
    birth_branch = _birth_branch_for_case(case)
    if birth_branch is None:
        return False
    pieces: list[str] = []
    notes = case.get("notes")
    if isinstance(notes, str):
        pieces.append(notes)
    for item in case.get("life_facts") or []:
        if isinstance(item, str):
            pieces.append(item)
        elif isinstance(item, dict):
            pieces.extend(str(v) for v in item.values() if isinstance(v, str))
    text = "\n".join(pieces)
    if not text:
        return False
    mentioned = _mentioned_time_branches(text)
    return any(branch != birth_branch for branch in mentioned)


def _curation_info_for_ordinary(case: dict[str, Any]) -> dict[str, Any] | None:
    tier = str(case.get("corpus_tier") or "calibration")
    notes = str(case.get("notes") or "")
    explicit = case.get("curation_notes")
    source = case.get("source") if isinstance(case.get("source"), dict) else {}
    source_kind = source.get("source_kind")
    is_public_web = source_kind == "public_web_case"
    is_collection = tier == "collection" or "Bulk collected" in notes or "collection tier" in notes.lower()
    discrepancy = _birth_time_discrepancy_likely(case)
    if not is_collection and not explicit and not is_public_web and not discrepancy:
        return None
    facts = [str(x) for x in (case.get("life_facts") or [])]
    combined = "\n".join(facts)
    hints: list[str] = []
    question_tokens = ("？", "?", "請問", "想問", "問題", "請教", "求解", "麻煩", "能不能", "是否")
    if any(token in combined for token in question_tokens):
        hints.append("poster_question_likely")
    reply_tokens = (
        "你朋友", "你這個", "你這", "你的時間", "回覆", "推文", "樓上", "對方",
        "你男友", "你女友", "如果你", "你應該", "你可以",
    )
    if any(token in combined for token in reply_tokens) or any(
        f.startswith(("你", "如果時辰", "時間:")) for f in facts
    ):
        hints.append("forum_reply_or_third_party_likely")
    format_tokens = (
        "敘述格式", "出生地", "時間得知方式", "紫微斗數板專用論命格式",
        "本文轉錄自", "命盤", "格式", "年 月 日", "出生資料",
    )
    if any(token in combined for token in format_tokens):
        hints.append("pasted_format_or_chart_text_likely")
    if not hints:
        hints = ["role_mix_unverified"]
    default_note = (
        "Collection-tier case may be auto-extracted from a public forum; life_facts may mix "
        "the poster's question, third-party forum replies/interpretations and pasted chart/format "
        "text. Verify poster-vs-third-party attribution before analogy/practice/error analysis; "
        "not verified ground truth or prediction labels."
    )
    note_parts: list[str] = []
    if isinstance(explicit, str) and explicit.strip():
        note_parts.append(explicit.strip())
    elif is_collection:
        note_parts.append(default_note)
    if is_public_web:
        note_parts.append(
            "Public web interpretation example: source page interpretations are not "
            "ground truth; treat as interpretation-example/analogy material and verify "
            "attribution before practice."
        )
    if discrepancy:
        note_parts.append(
            "Notes or life_facts mention a different time branch than birth_data; "
            "verify attribution/time basis before practice."
        )
    if not note_parts:
        note_parts.append(
            "Ordinary self-reported case metadata; verify source/attribution before practice."
        )
    status = (
        "auto_extracted_needs_curation" if is_collection
        else "public_web_interpretation_example" if is_public_web
        else "birth_time_discrepancy_needs_review" if discrepancy
        else "annotated"
    )
    return {
        "tier": tier,
        "status": status,
        "role_hints": sorted(set(hints)),
        "public_web_interpretation_example": is_public_web,
        "birth_time_discrepancy_likely": discrepancy,
        "curation_note": " ".join(note_parts),
    }


def _quality_flags(record: dict[str, Any], features: dict[str, Any]) -> dict[str, Any]:
    case = record["case"]
    if record["corpus"] == "ordinary":
        source = case.get("source") or {}
        source_kind = source.get("source_kind")
        curation = _curation_info_for_ordinary(case)
        boundary = _birth_time_near_shichen_boundary(case)
        discrepancy = _birth_time_discrepancy_likely(case)
        known_bias = [
            "public_interpretation_not_ground_truth"
            if source_kind in {"public_case_study", "public_web_case"}
            else "self_reported_case",
            "birth_time_may_be_branch_only",
        ]
        flags = {
            "source_partition": "ordinary_self_report",
            "source_kind": source_kind,
            "source_language": source.get("source_language") or "unspecified",
            "anonymized": bool(source.get("anonymized")),
            "birth_time_confidence": case.get("birth_time_confidence"),
            "time_basis": case.get("time_basis"),
            "location_assumption": "birth_data.location_assumption" in case.get("birth_data", {}),
            "corpus_tier": case.get("corpus_tier") or "calibration",
            "known_bias": known_bias,
            "birth_time_boundary_sensitive": boundary,
            "birth_time_discrepancy_likely": discrepancy,
            "life_facts_available": bool(case.get("life_facts")),
            "alignment_available": False,
            "chart_available": bool(features.get("chart_available")),
        }
        quality_notes: list[str] = []
        if boundary:
            boundary_note = (
                "Birth time is within 10 minutes of a shichen boundary; verify "
                "birth-time basis/branch before charting or practice."
            )
            flags["birth_time_boundary_note"] = boundary_note
            quality_notes.append(boundary_note)
        if discrepancy:
            discrepancy_note = (
                "Notes or life_facts mention a different time branch than birth_data; "
                "verify attribution/time basis before practice."
            )
            flags["birth_time_discrepancy_note"] = discrepancy_note
            quality_notes.append(discrepancy_note)
        if source_kind == "public_web_case":
            public_note = (
                "Public web interpretation example: source page interpretations are not "
                "ground truth; treat as interpretation-example/analogy material."
            )
            quality_notes.append(public_note)
        if quality_notes:
            flags["quality_notes"] = quality_notes
        if curation is not None:
            flags["curation"] = curation
            if discrepancy or source_kind == "public_web_case":
                flags["curation_notice"] = curation["curation_note"]
        if not features.get("chart_available"):
            flags["chart_unavailable_reason"] = features.get("reason")
        return flags
    source_kinds = sorted({
        str(s.get("source_kind"))
        for s in (case.get("birth_sources") or [])
        if isinstance(s, dict) and s.get("source_kind")
    })
    flags = {
        "source_partition": "biography_non_astrology",
        "source_kind": "biography",
        "birth_source_kinds": source_kinds,
        "birth_time_confidence": case.get("birth_time_confidence"),
        "time_basis": case.get("birth_time_basis"),
        "location_assumption": (case.get("birth_location") or {}).get("basis"),
        "public_figure": bool(case.get("public_figure")),
        "deceased": bool(case.get("deceased")),
        "known_bias": [
            "historical_retrospective",
            "small_reference_set",
            "biography_sources_not_astrology",
        ],
        "life_facts_available": bool(case.get("biography_events")),
        "alignment_available": bool(record.get("alignment")),
        "chart_available": bool(features.get("chart_available")),
    }
    if not features.get("chart_available"):
        flags["chart_unavailable_reason"] = features.get("reason")
    return flags


def _feature_summary(features: dict[str, Any]) -> dict[str, Any]:
    if not features.get("chart_available"):
        return {
            "chart_available": False,
            "layer": features.get("layer"),
            "reason": features.get("reason"),
        }
    return {
        "chart_available": True,
        "layer": features.get("layer"),
        "pan_type": features.get("pan_type"),
        "ming_branch": features.get("ming_branch"),
        "shen_branch": features.get("shen_branch"),
        "wuxing_ju": features.get("wuxing_ju"),
        "life_master": features.get("life_master"),
        "body_master": features.get("body_master"),
        "main_star_combo": features.get("main_star_combo"),
        "sihua": copy.deepcopy(features.get("sihua") or {}),
        "empty_palaces": copy.deepcopy(features.get("empty_palaces") or []),
        "borrowed_palaces": copy.deepcopy(features.get("borrowed_palaces") or []),
    }


def _compare_features(
    query_features: dict[str, Any] | None,
    case_features: dict[str, Any],
    *,
    focus_palace: str | None,
) -> dict[str, Any]:
    matched: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    structural_score = 0
    if not query_features:
        missing.append({
            "feature": "query_chart",
            "weight": 0,
            "reason": "query chart/birth not supplied; chart-structural similarity unavailable",
        })
        return {
            "structural_score": 0,
            "matched_features": matched,
            "missing_features": missing,
        }
    if not case_features.get("chart_available"):
        missing.append({
            "feature": "case_chart",
            "weight": 0,
            "reason": case_features.get("reason") or "case chart unavailable",
        })
        return {
            "structural_score": 0,
            "matched_features": matched,
            "missing_features": missing,
        }
    for field in ("ming_branch", "shen_branch", "wuxing_ju", "life_master", "body_master", "main_star_combo"):
        weight = FEATURE_WEIGHTS[field]
        qv = query_features.get(field)
        cv = case_features.get(field)
        if qv is not None and qv == cv:
            structural_score += weight
            matched.append({"feature": field, "weight": weight, "query": qv, "case": cv})
        else:
            missing.append({"feature": field, "weight": weight, "query": qv, "case": cv})
    q_sihua = query_features.get("sihua") or {}
    c_sihua = case_features.get("sihua") or {}
    for typ in ("化祿", "化權", "化科", "化忌"):
        weight = FEATURE_WEIGHTS["sihua"]
        qv = q_sihua.get(typ)
        cv = c_sihua.get(typ)
        feature = f"sihua.{typ}"
        if qv is not None and qv == cv:
            structural_score += weight
            matched.append({"feature": feature, "weight": weight, "query": qv, "case": cv})
        else:
            missing.append({"feature": feature, "weight": weight, "query": qv, "case": cv})
    q_main = query_features.get("main_stars_by_palace") or {}
    c_main = case_features.get("main_stars_by_palace") or {}
    matched_palaces = []
    mismatched_palaces = []
    for pname in PALACE_ORDER:
        qv = sorted(q_main.get(pname) or [])
        cv = sorted(c_main.get(pname) or [])
        if qv == cv:
            matched_palaces.append(pname)
        else:
            mismatched_palaces.append(pname)
    if matched_palaces:
        weight = FEATURE_WEIGHTS["palace_main_stars"] * len(matched_palaces)
        structural_score += weight
        matched.append({
            "feature": "palace.main_stars",
            "weight": weight,
            "matched_palaces": matched_palaces,
            "matched_count": len(matched_palaces),
        })
    if mismatched_palaces:
        missing.append({
            "feature": "palace.main_stars",
            "weight": FEATURE_WEIGHTS["palace_main_stars"] * len(mismatched_palaces),
            "mismatched_palaces": mismatched_palaces,
            "mismatched_count": len(mismatched_palaces),
        })
    weight = FEATURE_WEIGHTS["empty_palace_count"]
    q_empty = query_features.get("empty_palace_count")
    c_empty = case_features.get("empty_palace_count")
    if q_empty is not None and q_empty == c_empty:
        structural_score += weight
        matched.append({"feature": "empty_palace_count", "weight": weight, "query": q_empty, "case": c_empty})
    else:
        missing.append({"feature": "empty_palace_count", "weight": weight, "query": q_empty, "case": c_empty})
    if focus_palace is not None:
        for kind, weight in (
            ("main_stars_by_palace", FEATURE_WEIGHTS["focus_palace_main_stars"]),
            ("palace_branches", FEATURE_WEIGHTS["focus_palace_branch"]),
        ):
            feature_name = f"focus.{focus_palace}." + ("main_stars" if kind == "main_stars_by_palace" else "branch")
            qmap = query_features.get(kind) or {}
            cmap = case_features.get(kind) or {}
            qv = qmap.get(focus_palace)
            cv = cmap.get(focus_palace)
            if isinstance(qv, list):
                qv = sorted(qv)
            if isinstance(cv, list):
                cv = sorted(cv)
            if qv is not None and qv == cv:
                structural_score += weight
                matched.append({"feature": feature_name, "weight": weight, "query": qv, "case": cv})
            else:
                missing.append({"feature": feature_name, "weight": weight, "query": qv, "case": cv})
    return {
        "structural_score": structural_score,
        "matched_features": matched,
        "missing_features": missing,
    }


def _blind_card(
    record: dict[str, Any],
    features: dict[str, Any],
    version: dict[str, Any],
    *,
    similarity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    handle = _case_handle(record["corpus"], record["case_id"])
    quality = _quality_flags(record, features)
    card: dict[str, Any] = {
        "kind": "case",
        "handle": handle,
        "corpus": record["corpus"],
        "blind": True,
        "analogy_only": True,
        "ground_truth": False,
        "prediction_label": False,
        "reveal_required": True,
        "quality_flags": quality,
        "provenance_flags": {
            "corpus_partition": quality.get("source_partition"),
            "source_kind": quality.get("source_kind"),
            "birth_time_confidence": quality.get("birth_time_confidence"),
            "time_basis": quality.get("time_basis"),
        },
        "feature_summary": _feature_summary(features),
        "timing_note": TIMING_NOTE,
        "analogy_note": ANALOGY_NOTE,
        "evidence_id": make_evidence_id(
            "case",
            {
                "handle": handle,
                "corpus": record["corpus"],
                "feature_summary": _feature_summary(features),
                "quality_flags": quality,
            },
            version,
        ),
        "version_hash": sha256_domain("version", version),
    }
    if similarity is not None:
        card["similarity"] = similarity
    return card


def search_cases(request: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "chart", "chart_file", "birth", "pan_type", "pan", "query", "layer",
        "corpus", "topic", "topics", "palace", "focus_palace", "star",
        "birth_time_confidence",
        "limit", "cursor", "max_bytes",
    }
    if req_extra := sorted(set(request) - allowed):
        raise ToolError("invalid_input", f"case.search has unknown field(s): {', '.join(req_extra)}")
    corpus_raw = request.get("corpus", "ordinary")
    if not isinstance(corpus_raw, str) or corpus_raw.strip().lower() not in {"ordinary", "biography", "all"}:
        raise ToolError("invalid_input", "corpus must be ordinary, biography or all")
    corpus_filter = corpus_raw.strip().lower()
    if "topic" in request and "topics" in request:
        raise ToolError("invalid_input", "provide only one of topic or topics")
    topic_raw = request.get("topic", request.get("topics"))
    topics_filter: set[str] = set()
    if topic_raw is not None:
        if isinstance(topic_raw, str):
            topic_list = [topic_raw]
        elif isinstance(topic_raw, list):
            topic_list = topic_raw
        else:
            raise ToolError("invalid_input", "topic(s) must be a string or list of strings")
        if not topic_list or any(not isinstance(t, str) or not t.strip() for t in topic_list):
            raise ToolError("invalid_input", "topic(s) must contain non-empty strings")
        allowed_topics = set(oc.ALLOWED_TOPICS) | set(bio.EVENT_TYPES) | {"biography"}
        bad = sorted(set(topic_list) - allowed_topics)
        if bad:
            raise ToolError("invalid_input", f"invalid topic(s): {bad}", details={"allowed_topics": sorted(allowed_topics)})
        topics_filter = set(topic_list)
    if "palace" in request and "focus_palace" in request:
        raise ToolError("invalid_input", "provide only one of palace or focus_palace")
    focus_palace = request.get("palace", request.get("focus_palace"))
    if focus_palace is not None:
        if not isinstance(focus_palace, str) or focus_palace not in CANONICAL_PALACES:
            raise ToolError("invalid_input", f"invalid palace/focus_palace: {focus_palace!r}")
    star_filter = request.get("star")
    if star_filter is not None:
        if not isinstance(star_filter, str) or star_filter not in canonical_star_names():
            raise ToolError("invalid_input", f"invalid star filter: {star_filter!r}")
    conf_filter = request.get("birth_time_confidence")
    if conf_filter is not None:
        allowed_conf = {"documented_time", "approximate_time", "branch_only", "date_only", "unknown"}
        if not isinstance(conf_filter, str) or conf_filter not in allowed_conf:
            raise ToolError("invalid_input", f"invalid birth_time_confidence filter: {conf_filter!r}")

    chart, layer, query = _chart_from_search_request(request)
    query_features = extract_chart_features(chart, layer=layer) if chart is not None else None
    corpora = ["ordinary", "biography"] if corpus_filter == "all" else [corpus_filter]
    ranked: list[dict[str, Any]] = []
    for corpus in corpora:
        features_by_case = _features_for_cases(corpus, query, layer)
        for record in _load_corpus(corpus):
            case = record["case"]
            if topics_filter and not (topics_filter & _topics_for(record)):
                continue
            if conf_filter is not None and case.get("birth_time_confidence") != conf_filter:
                continue
            if star_filter is not None:
                cfeat = features_by_case.get(record["case_id"]) or {}
                if not cfeat.get("chart_available"):
                    continue
                all_stars = {
                    str(s)
                    for stars in (cfeat.get("all_stars_by_palace") or {}).values()
                    for s in (stars or [])
                }
                if star_filter not in all_stars:
                    continue
            cfeat = features_by_case.get(record["case_id"]) or _unavailable_features(layer, "features_missing")
            similarity = _compare_features(query_features, cfeat, focus_palace=focus_palace)
            confidence = str(case.get("birth_time_confidence") or "unknown")
            quality_weight = BIRTH_QUALITY_WEIGHTS.get(confidence, 0)
            quality_reason = {
                "feature": "birth_time_confidence",
                "weight": quality_weight,
                "value": confidence,
                "reason": "birth-quality feature (fixed constant)",
            }
            total_score = similarity["structural_score"] + quality_weight
            similarity_full = {
                "score": total_score,
                "score_breakdown": {
                    "structural_score": similarity["structural_score"],
                    "birth_quality_score": quality_weight,
                    "total": total_score,
                },
                "matched_features": similarity["matched_features"],
                "missing_features": similarity["missing_features"],
                "quality_feature": quality_reason,
                "feature_weights": dict(FEATURE_WEIGHTS),
                "birth_quality_weights": dict(BIRTH_QUALITY_WEIGHTS),
                "fixed_constants_note": "Fixed static structural/quality constants; no learned weights.",
            }
            card = _blind_card(record, cfeat, version, similarity=similarity_full)
            ranked.append({
                "score": total_score,
                "corpus": record["corpus"],
                "handle": card["handle"],
                "card": card,
            })
    ranked.sort(key=lambda x: (-x["score"], x["corpus"], x["handle"]))
    query_echo = {
        "corpus": corpus_filter,
        "layer": layer,
        "query": query,
        "topic": sorted(topics_filter) if topics_filter else None,
        "palace": focus_palace,
        "star": star_filter,
        "birth_time_confidence": conf_filter,
        "query_chart_supplied": chart is not None,
        "query_chart_features": _feature_summary(query_features) if query_features else None,
    }
    return {
        "query_key": query_echo,
        "query": query_echo,
        "total": len(ranked),
        "items": [r["card"] for r in ranked],
        "scoring_policy": {
            "feature_weights": dict(FEATURE_WEIGHTS),
            "birth_quality_weights": dict(BIRTH_QUALITY_WEIGHTS),
            "topic_filter_only": True,
            "source_popularity_not_used": True,
            "platform_not_used": True,
            "gender_not_used_in_ranking": True,
            "weight_type": "fixed_static_constants_not_learned",
        },
        "analogy_note": ANALOGY_NOTE,
        "timing_note": TIMING_NOTE,
    }


def get_case(request: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = {"handle"}
    extra = sorted(set(request) - allowed)
    if extra:
        raise ToolError("invalid_input", f"case.get has unknown field(s): {', '.join(extra)}")
    handle = request.get("handle")
    record = _resolve_record(handle)
    layer = "natal"
    features = _features_for_cases(record["corpus"], None, layer).get(record["case_id"]) or _unavailable_features(layer, "features_missing")
    card = _blind_card(record, features, version)
    allowed_fields = ORDINARY_REVEAL_FIELDS if record["corpus"] == "ordinary" else BIOGRAPHY_REVEAL_FIELDS
    card["available_reveal_fields"] = list(allowed_fields)
    card["reveal_requires_session"] = True
    card["reveal_policy"] = (
        "Use case.reveal with handle, explicit fields and a local session_id; "
        "reveals are recorded as case_reveal transcript events."
    )
    return {
        "case": card,
        "analogy_note": ANALOGY_NOTE,
        "timing_note": TIMING_NOTE,
    }


def reveal_case(request: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = {"handle", "fields", "reason", "session_id", "session_dir"}
    extra = sorted(set(request) - allowed)
    if extra:
        raise ToolError("invalid_input", f"case.reveal has unknown field(s): {', '.join(extra)}")
    handle = request.get("handle")
    record = _resolve_record(handle)
    corpus = record["corpus"]
    allowed_fields = list(ORDINARY_REVEAL_FIELDS if corpus == "ordinary" else BIOGRAPHY_REVEAL_FIELDS)
    default_fields = list(ORDINARY_DEFAULT_REVEAL if corpus == "ordinary" else BIOGRAPHY_DEFAULT_REVEAL)
    fields_raw = request.get("fields", default_fields)
    if isinstance(fields_raw, str):
        fields = [fields_raw]
    elif isinstance(fields_raw, list):
        fields = fields_raw
    else:
        raise ToolError("invalid_input", "fields must be a list of field names")
    if not fields or any(not isinstance(f, str) or not f.strip() for f in fields):
        raise ToolError("invalid_input", "fields must be a non-empty list of strings")
    bad_fields = sorted(set(fields) - set(allowed_fields))
    if bad_fields:
        raise ToolError(
            "invalid_input",
            f"unknown reveal field(s): {bad_fields}",
            details={"allowed_reveal_fields": allowed_fields},
        )
    # Preserve deterministic order and remove duplicates.
    selected_fields = [f for f in allowed_fields if f in set(fields)]
    reason = request.get("reason", "")
    if not isinstance(reason, str):
        raise ToolError("invalid_input", "reason must be a string")
    case = record["case"]
    revealed: dict[str, Any] = {}
    for field in selected_fields:
        if corpus == "ordinary":
            if field == "identity":
                revealed[field] = {"case_id": record["case_id"], "corpus": "ordinary"}
            elif field == "birth_data":
                revealed[field] = copy.deepcopy(case.get("birth_data") or {})
            elif field == "presenting_topics":
                revealed[field] = copy.deepcopy(case.get("presenting_topics") or [])
            elif field == "life_facts":
                revealed[field] = copy.deepcopy(case.get("life_facts") or [])
            elif field == "notes":
                revealed[field] = case.get("notes")
            elif field == "source":
                revealed[field] = copy.deepcopy(case.get("source") or {})
            elif field == "source_chart_claims":
                revealed[field] = copy.deepcopy(case.get("source_chart_claims") or {})
            elif field == "curation":
                revealed[field] = copy.deepcopy(_curation_info_for_ordinary(case) or {})
        else:
            if field == "identity":
                revealed[field] = {
                    "case_id": record["case_id"],
                    "name": case.get("name"),
                    "era": case.get("era"),
                    "public_figure": case.get("public_figure"),
                    "deceased": case.get("deceased"),
                }
            elif field == "birth_data":
                revealed[field] = copy.deepcopy(case.get("birth_data") or {})
            elif field == "birth_time_confidence":
                revealed[field] = case.get("birth_time_confidence")
            elif field == "birth_time_basis":
                revealed[field] = case.get("birth_time_basis")
            elif field == "birth_location":
                revealed[field] = copy.deepcopy(case.get("birth_location") or {})
            elif field == "birth_sources":
                revealed[field] = copy.deepcopy(case.get("birth_sources") or [])
            elif field == "biography_events":
                events = copy.deepcopy(case.get("biography_events") or [])
                for ev in events:
                    if isinstance(ev, dict):
                        ev["timing_note"] = "Historical event timing may be relative or approximate; certainty field preserved."
                revealed[field] = events
            elif field == "pre_registered_checks":
                revealed[field] = copy.deepcopy(case.get("pre_registered_checks") or [])
            elif field == "alignment":
                revealed[field] = copy.deepcopy(record.get("alignment") or {})
            elif field == "notes":
                revealed[field] = case.get("notes")
    evidence_id = make_evidence_id(
        "case-reveal",
        {"handle": handle, "corpus": corpus, "fields": selected_fields},
        version,
    )
    return {
        "handle": handle,
        "corpus": corpus,
        "blind": False,
        "revealed_fields": selected_fields,
        "revealed": revealed,
        "reveal_reason": reason,
        "contrast_only": True,
        "analogy_only": True,
        "ground_truth": False,
        "prediction_label": False,
        "not_for_accuracy_ground_truth": True,
        "analogy_note": ANALOGY_NOTE,
        "timing_note": TIMING_NOTE,
        "evidence_id": evidence_id,
        "version_hash": sha256_domain("version", version),
    }
