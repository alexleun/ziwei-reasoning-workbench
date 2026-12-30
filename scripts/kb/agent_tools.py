"""紫微斗數推理工作台 Agent tool contract: chart, knowledge, session and evidence tools.

The CLI is JSON-in / JSON-out.  Each command reads one JSON object request from
``--input-file``, ``--input-json`` or stdin and writes one deterministic JSON
envelope on stdout (or a structured JSON error envelope on stderr with a
non-zero exit code).  See ``docs/TOOL_CONTRACT.md``.
"""
from __future__ import annotations

import argparse
import base64
import copy
import fcntl
import json
import os
import platform
import re
import select
import sqlite3
import sys
import time
import unicodedata
import uuid
from collections import Counter
from datetime import datetime, timezone
from datetime import date as Date
from datetime import timedelta
from pathlib import Path
from typing import Any

from scripts.inference import engine as inference_engine
from scripts.inference.facts import get_fact_providers
from scripts.inference.schema import ALLOWED_LAYER_SCOPES, ALLOWED_MODALITIES, collect_predicates
from scripts.kb import assertions as assertions_mod
from scripts.kb import clauses as clauses_mod
from scripts.kb import case_practice as case_practice_mod
from scripts.kb import change_analysis as change_analysis_mod
from scripts.kb import entries as entries_mod
from scripts.kb import index as index_mod
from scripts.kb import practice as practice_mod
from scripts.kb import rule_audit as rule_audit_mod
from scripts.kb.rule_ambiguity import (
    AMBIGUITY_LEVELS,
    ambiguity_summary,
    get_rule_disambiguation,
    is_broad_rule,
)
from scripts.kb.provenance import (
    EXIT_CODES,
    SPEC_VERSION,
    TOOL_SCHEMA_VERSION,
    ToolError,
    canonical_json,
    make_evidence_id,
    request_hash,
    require_absolute_chart_file,
    result_hash,
    sha256_domain,
    version_hash,
    version_metadata,
)
from zwds.calendar import BRANCHES, lunar_to_solar_date, solar_to_lunar
from zwds.chart import build_chart
from zwds.errors import CalendarError, ChartError, InputValidationError
from zwds.rules import load_ruleset, validate_ruleset
from zwds.state import ALLOWED_LAYERS, YishuStateError, build_state_snapshot, validate_state_snapshot

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SESSION_ROOT = ROOT / "var" / "sessions"
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

REPLAYABLE_TOOLS = {
    "chart.cast",
    "chart.state",
    "chart.render",
    "chart.render_html",
    "chart.transform",
    "chart.diff",
    "chart.timeline",
    "chart.check_boundary",
    "knowledge.search",
    "knowledge.get",
    "case.search",
    "case.get",
    "practice.rubric",
    "practice.exercise",
    "practice.review",
    "evidence.validate",
}
SESSION_COMMANDS = {
    "session.init",
    "session.call",
    "session.record",
    "session.get",
    "session.verify",
    "session.replay",
}
CASE_COMMANDS = {"case.search", "case.get", "case.reveal"}
PRACTICE_COMMANDS = {"practice.rubric", "practice.exercise", "practice.review"}
ALL_COMMANDS = REPLAYABLE_TOOLS | SESSION_COMMANDS | CASE_COMMANDS | PRACTICE_COMMANDS | {"validate", "benchmark"}
SESSION_RECORD_TYPES = {
    "hypothesis", "revision", "unknown", "evidence", "final_analysis", "note",
    "case_reveal", "practice_exercise", "practice_review",
}
SESSION_EVENT_TYPES = {"session_init", "tool_call"} | SESSION_RECORD_TYPES
DEFAULT_SESSION_MAX_BYTES = 2000000
DEFAULT_SESSION_MAX_CALLS = 100
HYPOTHESIS_STATUSES = {"conditional", "contested", "weakened", "insufficient"}
FORBIDDEN_QUANTIFIER_KEYS = {
    "verdict",
    "destiny",
    "exact_prediction",
    "prediction_accuracy",
    "accuracy",
}
SEARCH_DEFAULT_BYTES = 24000
GET_DEFAULT_BYTES = 131072
MIN_BYTES = 2048
MAX_BYTES = 131072
SEARCH_DEFAULT_LIMIT = 10
SEARCH_MAX_LIMIT = 50
QUERY_MAX_CHARS = 1000

SICHUA_ALIASES = {
    "祿": "化祿", "禄": "化祿", "化祿": "化祿", "化禄": "化祿",
    "權": "化權", "权": "化權", "化權": "化權", "化权": "化權",
    "科": "化科", "化科": "化科",
    "忌": "化忌", "化忌": "化忌",
}
RELATION_ALIASES = {
    "opposite": "opposite", "對宮": "opposite", "对宫": "opposite",
    "trines": "trines", "三合": "trines", "三合會": "trines",
    "neighbors": "neighbors", "鄰宮": "neighbors", "邻宫": "neighbors",
    "sanfang_sizheng": "sanfang_sizheng", "三方四正": "sanfang_sizheng",
}
RELATION_TERMS = {
    "opposite": ["opposite", "對宮", "对宫"],
    "trines": ["trines", "三合"],
    "neighbors": ["neighbors", "鄰宮", "邻宫"],
    "sanfang_sizheng": ["sanfang_sizheng", "三方四正"],
}


# ---------------------------------------------------------------------------
# Envelope / shared helpers
# ---------------------------------------------------------------------------


def _dump_envelope(envelope: dict[str, Any]) -> str:
    return json.dumps(envelope, ensure_ascii=False, sort_keys=True, indent=2)


def build_envelope(
    tool: str,
    result: dict[str, Any],
    *,
    request: Any,
    version: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": TOOL_SCHEMA_VERSION,
        "tool": tool,
        "tool_version": str(version.get("engine_version") or "unknown"),
        "ok": True,
        "version": copy.deepcopy(version),
        "provenance": {
            "request_hash": request_hash(request),
            "result_hash": result_hash(tool, result, version),
            "version_hash": version_hash(version),
        },
        "result": result,
    }


def build_error_envelope(
    tool: str,
    error: ToolError,
    *,
    request: Any,
    version: dict[str, Any],
) -> dict[str, Any]:
    prov: dict[str, Any] = {"version_hash": version_hash(version)}
    if request is not None:
        try:
            prov["request_hash"] = request_hash(request)
        except Exception:  # noqa: BLE001
            pass
    return {
        "schema_version": TOOL_SCHEMA_VERSION,
        "tool": tool,
        "tool_version": str(version.get("engine_version") or "unknown"),
        "ok": False,
        "version": copy.deepcopy(version),
        "provenance": prov,
        "error": error.to_dict(),
    }


def _require_dict(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ToolError("invalid_input", f"{name} must be a JSON object")
    return value


def _check_keys(obj: dict[str, Any], allowed: set[str], name: str = "request") -> None:
    extra = sorted(set(obj) - allowed)
    if extra:
        raise ToolError(
            "invalid_input",
            f"{name} has unknown field(s): {', '.join(extra)}",
            details={"unknown_fields": extra, "allowed_fields": sorted(allowed)},
        )


def _require_str(obj: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or (not allow_empty and not val.strip()):
        raise ToolError("invalid_input", f"{key} must be a non-empty string")
    return val


def _optional_int(obj: dict[str, Any], key: str, default: int | None = None) -> int | None:
    val = obj.get(key, default)
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int):
        raise ToolError("invalid_input", f"{key} must be an integer")
    return val


def _norm_text(value: Any) -> str:
    if not isinstance(value, str):
        value = canonical_json(value)
    return unicodedata.normalize("NFKC", value).translate(SIMPLIFIED_TERM_MAP).lower()


def _json_text(value: Any) -> str:
    try:
        return canonical_json(value)
    except Exception:  # noqa: BLE001
        return str(value)


def _collect_evidence_ids(obj: Any, out: set[str] | None = None) -> list[str]:
    if out is None:
        out = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "evidence_id" and isinstance(value, str) and value:
                out.add(value)
            elif key == "evidence_ids" and isinstance(value, list):
                for item in value:
                    if isinstance(item, str) and item:
                        out.add(item)
            else:
                _collect_evidence_ids(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_evidence_ids(item, out)
    return sorted(out)


REFERENCE_FIELDS = {
    "supporting_evidence", "counter_evidence", "evidence_ids", "premise_ids", "references",
}


def _collect_reference_value(value: Any, out: set[str]) -> None:
    if isinstance(value, str):
        if value.startswith("evidence:"):
            out.add(value)
    elif isinstance(value, dict):
        for key in ("evidence_id", "id"):
            ref = value.get(key)
            if isinstance(ref, str) and ref.startswith("evidence:"):
                out.add(ref)
    elif isinstance(value, list):
        for item in value:
            _collect_reference_value(item, out)


def _collect_referenced_evidence_ids(obj: Any, out: set[str] | None = None) -> list[str]:
    """Collect evidence IDs from explicit reference fields only.

    Prose note fields (e.g. support_counter_notes) are intentionally ignored even
    when their text begins with ``evidence:``.
    """
    if out is None:
        out = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in REFERENCE_FIELDS:
                _collect_reference_value(value, out)
    return sorted(out)


def _parse_max_bytes(req: dict[str, Any], default: int) -> int:
    val = _optional_int(req, "max_bytes", default)
    assert val is not None
    if val < MIN_BYTES or val > MAX_BYTES:
        raise ToolError(
            "invalid_input",
            f"max_bytes must be between {MIN_BYTES} and {MAX_BYTES}",
            details={"max_bytes": val},
        )
    return val


def _per_response_size_details(
    tool: str,
    required_bytes: int,
    max_bytes: int,
    *,
    item: bool = False,
    kind: str | None = None,
    id: str | None = None,
) -> dict[str, Any]:
    """Deterministic error detail for per-response max_bytes failures.

    Explicitly separates per-response response sizing from session budgets.
    """
    suggested = min(MAX_BYTES, max(required_bytes, MIN_BYTES))
    retryable = required_bytes <= MAX_BYTES
    default = GET_DEFAULT_BYTES if tool == "knowledge.get" else SEARCH_DEFAULT_BYTES
    if retryable:
        retry_hint = (
            f"{tool} per-response max_bytes is too small (scope=per_response_max_bytes, "
            f"not session_budget_exceeded); retry with max_bytes >= {suggested} "
            f"(up to {MAX_BYTES}) or omit max_bytes (default {default})."
        )
    else:
        retry_hint = (
            f"{tool} response requires {required_bytes} bytes, above the per-response "
            f"maximum max_bytes {MAX_BYTES} (scope=per_response_max_bytes, "
            "not session_budget_exceeded); reduce/filter the result instead of raising max_bytes."
        )
    details: dict[str, Any] = {
        "scope": "per_response_max_bytes",
        "not_session_budget": True,
        "required_bytes": required_bytes,
        "max_bytes": max_bytes,
        "suggested_max_bytes": suggested,
        "max_allowed_max_bytes": MAX_BYTES,
        "retryable": retryable,
        "retry_hint": retry_hint,
    }
    if item:
        details["item_too_large"] = True
    if kind is not None:
        details["kind"] = kind
    if id is not None:
        details["id"] = id
    return details


# ---------------------------------------------------------------------------
# chart.cast / chart.state
# ---------------------------------------------------------------------------


def _normalize_pan_type(pan_type: Any) -> str:
    if pan_type is None:
        return "heaven"
    if not isinstance(pan_type, str) or not pan_type.strip():
        raise ToolError("invalid_input", "pan_type must be heaven/earth/human")
    val = pan_type.strip().lower()
    aliases = {
        "heaven": "heaven", "天盤": "heaven", "天盘": "heaven",
        "earth": "earth", "地盤": "earth", "地盘": "earth",
        "human": "human", "人盤": "human", "人盘": "human",
    }
    if val not in aliases:
        raise ToolError("invalid_input", f"pan_type must be heaven/earth/human: {pan_type!r}")
    return aliases[val]


CHART_CAST_ALLOWED = {
    "birth", "calendar", "date", "time", "time_branch", "gender", "location",
    "leap", "dst", "year_ganzhi", "correction_mode", "longitude",
    "timezone_offset_minutes", "pan_type", "pan", "query", "case_id", "compact",
}
BIRTH_KEYS = {
    "calendar", "date", "time", "time_branch", "gender", "location", "leap",
    "dst", "year_ganzhi", "correction_mode", "longitude", "timezone_offset_minutes",
}
QUERY_KEYS = {"year", "age", "month", "day", "hour", "hour_branch", "day_ganzhi", "year_ganzhi", "leap"}


def _layer_digest(chart: dict[str, Any], layer: str) -> dict[str, Any] | None:
    """Compact, useful summary for one time layer (natal or queried layer)."""
    try:
        state = build_state_snapshot(chart, layer=layer)
    except Exception:  # noqa: BLE001
        return None
    palaces = [p for p in (state.get("palaces") or []) if isinstance(p, dict)]
    ming = next((p for p in palaces if p.get("is_ming")), None)
    main_by_palace: dict[str, list[dict[str, Any]]] = {}
    for p in palaces:
        stars = []
        for st in p.get("main_stars") or []:
            if not isinstance(st, dict):
                continue
            rec = {"name": st.get("name")}
            if st.get("brightness"):
                rec["brightness"] = st.get("brightness")
            if st.get("sihua"):
                rec["sihua"] = list(st.get("sihua") or [])
            if st.get("natal_sihua"):
                rec["natal_sihua"] = list(st.get("natal_sihua") or [])
            stars.append(rec)
        main_by_palace[str(p.get("palace") or "")] = stars
    ming_palace = None
    if ming is not None:
        ming_palace = {
            "palace": ming.get("palace"),
            "branch": ming.get("branch"),
            "stem": ming.get("stem"),
            "natal_palace": ming.get("natal_palace"),
            "main_stars": [
                {
                    **{k: st.get(k) for k in ("name", "brightness", "sihua", "natal_sihua") if st.get(k) not in (None, [])},
                }
                for st in (ming.get("main_stars") or []) if isinstance(st, dict)
            ],
            "borrowed_from": copy.deepcopy(ming.get("borrowed_from")),
            "borrowed_star_names": sorted(
                str(st.get("name")) for st in (ming.get("borrowed_stars") or [])
                if isinstance(st, dict) and st.get("name")
            ),
        }
    metadata = copy.deepcopy(state.get("layer_metadata") or {})
    digest = {
        "layer": layer,
        "layer_metadata": metadata,
        "anchors": copy.deepcopy(state.get("anchors") or {}),
        "sihua": copy.deepcopy(state.get("sihua") or {}),
        "ming_palace": ming_palace,
        "main_stars_by_palace": main_by_palace,
    }
    for key in ("solar_date_range", "time_range"):
        if metadata.get(key) is not None:
            digest[key] = copy.deepcopy(metadata.get(key))
    return digest


def _compact_chart_summary(chart: dict[str, Any]) -> dict[str, Any]:
    birth = chart.get("birth") or {}
    palaces = []
    for p in chart.get("palaces") or []:
        if not isinstance(p, dict):
            continue
        stars = [s for s in (p.get("stars") or []) if isinstance(s, dict)]
        main = [
            {"name": s.get("name"), "brightness": s.get("brightness"), "sihua": list(s.get("sihua") or [])}
            for s in stars if s.get("category") == "主曜"
        ]
        aux = sorted(
            str(s.get("name")) for s in stars
            if s.get("category") in {"輔曜", "佐曜", "煞曜"} and s.get("name")
        )
        palaces.append({
            "palace": p.get("palace"),
            "branch": p.get("branch"),
            "stem": p.get("stem"),
            "is_ming": bool(p.get("is_ming")),
            "is_shen": bool(p.get("is_shen")),
            "main_stars": main,
            "key_auxiliary_stars": aux,
        })
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    available_layers = ["natal"] + sorted(str(k) for k in layers if isinstance(layers.get(k), dict))
    layer_summaries = {}
    for layer_name in available_layers:
        digest = _layer_digest(chart, layer_name)
        if digest is not None:
            layer_summaries[layer_name] = digest
    inp = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    corrected = inp.get("corrected") if isinstance(inp.get("corrected"), dict) else {}
    return {
        "schema_version": chart.get("schema_version"),
        "ruleset_version": chart.get("ruleset_version"),
        "chart_metadata": copy.deepcopy(chart.get("chart_metadata") or {}),
        "pan_type": chart.get("pan_type"),
        "pan_metadata": copy.deepcopy(chart.get("pan_metadata") or {}),
        "ming_branch": chart.get("ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "wuxing_ju": chart.get("wuxing_ju"),
        "ju_number": chart.get("ju_number"),
        "life_master": chart.get("life_master"),
        "body_master": chart.get("body_master"),
        "dou_jun": chart.get("dou_jun"),
        "sihua": copy.deepcopy(chart.get("sihua") or {}),
        "birth": {
            "year_ganzhi": birth.get("year_ganzhi"),
            "lunar": copy.deepcopy(birth.get("lunar") or {}),
            "hour_branch": birth.get("hour_branch"),
            "corrected_time": birth.get("corrected_time"),
            "corrected_date": birth.get("corrected_date"),
            "correction_mode": birth.get("correction_mode"),
        },
        "correction": {
            "mode": corrected.get("correction_mode"),
            "corrected_time": corrected.get("corrected_time"),
            "corrected_date": corrected.get("corrected_date"),
            "hour_branch": corrected.get("hour_branch"),
            "city_offset_minutes": corrected.get("city_offset_minutes"),
            "longitude_correction_minutes": corrected.get("longitude_correction_minutes"),
            "equation_of_time_applied": corrected.get("equation_of_time_applied"),
            "equation_of_time_minutes": corrected.get("equation_of_time_minutes"),
            "dst_applied": corrected.get("dst_applied"),
        },
        "palaces": palaces,
        "available_layers": available_layers,
        "layer_summaries": layer_summaries,
    }


def _compact_state_summary(state: dict[str, Any]) -> dict[str, Any]:
    palaces = []
    for node in state.get("palaces") or []:
        if not isinstance(node, dict):
            continue
        main = [
            {
                "name": s.get("name"),
                "brightness": s.get("brightness"),
                "sihua": list(s.get("sihua") or []),
                "natal_sihua": list(s.get("natal_sihua") or []),
            }
            for s in (node.get("main_stars") or []) if isinstance(s, dict)
        ]
        aux = sorted(str(s.get("name")) for s in (node.get("auxiliary_stars") or []) if s.get("name"))
        mal = sorted(str(s.get("name")) for s in (node.get("malefic_stars") or []) if s.get("name"))
        palaces.append({
            "palace": node.get("palace"),
            "branch": node.get("branch"),
            "stem": node.get("stem"),
            "natal_palace": node.get("natal_palace"),
            "is_ming": bool(node.get("is_ming")),
            "is_natal_ming": bool(node.get("is_natal_ming")),
            "is_shen_branch": bool(node.get("is_shen_branch")),
            "main_stars": main,
            "auxiliary_star_names": aux,
            "malefic_star_names": mal,
            "borrowed_from": copy.deepcopy(node.get("borrowed_from")),
            "borrowed_star_names": sorted(
                str(s.get("name")) for s in (node.get("borrowed_stars") or []) if isinstance(s, dict) and s.get("name")
            ),
            "relations": copy.deepcopy((state.get("relations") or {}).get(node.get("palace"))),
        })
    return {
        "layer": state.get("layer"),
        "layer_metadata": copy.deepcopy(state.get("layer_metadata") or {}),
        "anchors": copy.deepcopy(state.get("anchors") or {}),
        "sihua": copy.deepcopy(state.get("sihua") or {}),
        "available_layers": copy.deepcopy(state.get("available_layers") or []),
        "branch_to_palace": copy.deepcopy(state.get("branch_to_palace") or {}),
        "palaces": palaces,
    }


def _validate_query(query: Any) -> dict[str, Any]:
    if query is None:
        return {}
    if not isinstance(query, dict):
        raise ToolError("invalid_input", "query must be a JSON object")
    extra = sorted(set(query) - QUERY_KEYS)
    if extra:
        raise ToolError(
            "invalid_input",
            f"query has unknown field(s): {', '.join(extra)}",
            details={"unknown_fields": extra, "allowed_fields": sorted(QUERY_KEYS)},
        )
    out = copy.deepcopy(query)
    for key in ("year", "age", "month", "day"):
        if key in out and out[key] is not None:
            if isinstance(out[key], bool) or not isinstance(out[key], int):
                raise ToolError("invalid_input", f"query.{key} must be an integer")
    for key in ("hour", "hour_branch", "day_ganzhi", "year_ganzhi"):
        if key in out and out[key] is not None and not isinstance(out[key], str):
            raise ToolError("invalid_input", f"query.{key} must be a string")
    if "leap" in out and out["leap"] is not None and not isinstance(out["leap"], bool):
        raise ToolError("invalid_input", "query.leap must be a boolean")
    return out


def tool_chart_cast(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, CHART_CAST_ALLOWED)
    if "case_id" in req:
        raise ToolError(
            "invalid_input",
            "chart.cast requires explicit birth input; case_id is not accepted",
        )
    if "birth" in req:
        if not isinstance(req["birth"], dict):
            raise ToolError("invalid_input", "birth must be a JSON object")
        _check_keys(req["birth"], BIRTH_KEYS | {"case_id"}, "birth")
        if "case_id" in req["birth"]:
            raise ToolError("invalid_input", "case_id is not accepted in chart.cast")
        if any(k in req for k in BIRTH_KEYS):
            raise ToolError("invalid_input", "provide birth fields either under birth or at top level, not both")
        birth = copy.deepcopy(req["birth"])
    else:
        birth = {k: copy.deepcopy(req[k]) for k in BIRTH_KEYS if k in req}
    if not birth:
        raise ToolError("invalid_input", "chart.cast requires explicit birth input")
    if "pan_type" in req and "pan" in req:
        raise ToolError("invalid_input", "provide only one of pan_type or pan")
    pan = _normalize_pan_type(req.get("pan_type", req.get("pan")))
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    query = _validate_query(req.get("query"))
    try:
        ruleset = load_ruleset()
    except Exception as exc:  # noqa: BLE001
        raise ToolError("internal_error", f"ruleset load failed: {exc}") from exc
    errors = validate_ruleset(ruleset)
    if errors:
        raise ToolError("internal_error", "ruleset validation failed", details={"errors": errors[:5]})
    try:
        chart = build_chart(birth, ruleset=ruleset, pan_type=pan, query=query or None)
    except (InputValidationError, CalendarError, ChartError, ValueError, KeyError, TypeError) as exc:
        raise ToolError("invalid_input", str(exc)) from exc
    input_hash = sha256_domain(
        "birth-input",
        {
            "birth": birth,
            "pan_type": pan,
            "query": query,
            "anshing_ruleset_version": version.get("anshing_ruleset_version"),
        },
    )
    chart_hash = sha256_domain("chart", chart)
    evidence_id = make_evidence_id(
        "chart",
        {"input_hash": input_hash, "chart_hash": chart_hash},
        version,
    )
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    available_layers = ["natal"] + sorted(str(k) for k in layers)
    result: dict[str, Any] = {
        "chart": chart,
        "chart_hash": chart_hash,
        "input_hash": input_hash,
        "pan_type": pan,
        "available_layers": available_layers,
        "evidence_id": evidence_id,
    }
    if compact:
        return {
            "chart_hash": chart_hash,
            "input_hash": input_hash,
            "pan_type": pan,
            "available_layers": available_layers,
            "evidence_id": evidence_id,
            "compact": True,
            "chart_summary": _compact_chart_summary(chart),
        }
    return result


CHART_STATE_ALLOWED = {"chart", "chart_file", "layer", "pan_type", "pan", "compact"}


def tool_chart_state(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, CHART_STATE_ALLOWED)
    if "chart" in req and "chart_file" in req:
        raise ToolError("invalid_input", "provide only one of chart or chart_file")
    if "chart_file" in req:
        path_val = _require_str(req, "chart_file")
        path = require_absolute_chart_file(path_val)
        if not path.exists():
            raise ToolError("invalid_input", f"chart_file not found: {path_val}")
        try:
            chart = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"invalid chart_file JSON: {exc}") from exc
    elif "chart" in req:
        chart = req["chart"]
    else:
        raise ToolError("invalid_input", "chart.state requires chart or chart_file")
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
    layer = _require_str(req, "layer").strip().lower()
    if layer not in ALLOWED_LAYERS:
        raise ToolError(
            "invalid_input",
            f"invalid layer: {layer!r}",
            details={"allowed_layers": sorted(ALLOWED_LAYERS)},
        )
    if "pan_type" in req and "pan" in req:
        raise ToolError("invalid_input", "provide only one of pan_type or pan")
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    chart_pan = _normalize_pan_type(chart.get("pan_type", "heaven"))
    if "pan_type" in req or "pan" in req:
        requested_pan = _normalize_pan_type(req.get("pan_type", req.get("pan")))
        if requested_pan != chart_pan:
            raise ToolError(
                "invalid_input",
                f"pan_type mismatch: chart is {chart_pan}, request is {requested_pan}",
                details={"chart_pan_type": chart_pan, "requested_pan_type": requested_pan},
            )
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    available_layers = ["natal"] + sorted(str(k) for k in layers if isinstance(layers.get(k), dict))
    if layer != "natal" and not isinstance(layers.get(layer), dict):
        raise ToolError(
            "layer_unavailable",
            f"layer not available in chart: {layer}; cast chart with query for that layer",
            details={"layer": layer, "available_layers": available_layers, "pan_type": chart_pan},
        )
    try:
        state = build_state_snapshot(chart, layer=layer)
    except YishuStateError as exc:
        msg = str(exc)
        if "layer not available" in msg:
            raise ToolError(
                "layer_unavailable",
                msg,
                details={"layer": layer, "available_layers": available_layers, "pan_type": chart_pan},
            ) from exc
        raise ToolError("invalid_input", msg) from exc
    state_errors = validate_state_snapshot(state)
    if state_errors:
        raise ToolError("invalid_input", "invalid state snapshot", details={"errors": state_errors})
    chart_hash = sha256_domain("chart", chart)
    state_hash = sha256_domain(
        "state",
        {
            "state": state,
            "layer": layer,
            "chart_hash": chart_hash,
            "pan_type": chart_pan,
            "state_operator_version": version.get("engine_version"),
        },
    )
    evidence_id = make_evidence_id(
        "state",
        {"state_hash": state_hash, "layer": layer, "chart_hash": chart_hash},
        version,
    )
    result: dict[str, Any] = {
        "state": state,
        "state_hash": state_hash,
        "chart_hash": chart_hash,
        "layer": layer,
        "pan_type": chart_pan,
        "available_layers": available_layers,
        "evidence_id": evidence_id,
    }
    if compact:
        return {
            "state_hash": state_hash,
            "chart_hash": chart_hash,
            "layer": layer,
            "pan_type": chart_pan,
            "available_layers": available_layers,
            "evidence_id": evidence_id,
            "compact": True,
            "state_summary": _compact_state_summary(state),
        }
    return result


CHART_RENDER_ALLOWED = {
    "chart", "chart_file", "include_shensha", "title", "output_file", "format",
}


def _render_chart_request(
    req: dict[str, Any], version: dict[str, Any], *, force_format: str | None = None
) -> dict[str, Any]:
    _check_keys(req, CHART_RENDER_ALLOWED)
    if "chart" in req and "chart_file" in req:
        raise ToolError("invalid_input", "provide only one of chart or chart_file")
    if "chart_file" in req:
        path_val = _require_str(req, "chart_file")
        path = require_absolute_chart_file(path_val)
        if not path.exists():
            raise ToolError("invalid_input", f"chart_file not found: {path_val}")
        try:
            chart = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"invalid chart_file JSON: {exc}") from exc
    elif "chart" in req:
        chart = req["chart"]
    else:
        raise ToolError("invalid_input", "chart.render requires chart or chart_file")
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
    include_shensha = req.get("include_shensha", False)
    if not isinstance(include_shensha, bool):
        raise ToolError("invalid_input", "include_shensha must be a boolean")
    title = req.get("title", "紫微斗數命盤")
    if not isinstance(title, str) or not title.strip():
        raise ToolError("invalid_input", "title must be a non-empty string")
    fmt = force_format or req.get("format", "svg")
    if not isinstance(fmt, str) or fmt.strip().lower() not in {"svg", "html"}:
        raise ToolError(
            "invalid_input",
            f"format must be 'svg' or 'html': {req.get('format')!r}",
            details={"allowed_formats": ["svg", "html"]},
        )
    fmt = fmt.strip().lower()
    chart_hash = sha256_domain("chart", chart)
    result: dict[str, Any] = {}
    output_payload: str
    if fmt == "html":
        try:
            from zwds.render import render_chart_html, render_chart_svg

            html = render_chart_html(chart, include_shensha=include_shensha, title=title)
            svg_hash = sha256_domain(
                "svg",
                {"svg": render_chart_svg(chart, include_shensha=include_shensha, title=title)},
            )
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"HTML render failed: {exc}") from exc
        html_hash = sha256_domain("html", {"html": html})
        evidence_id = make_evidence_id(
            "chart-html",
            {"html_hash": html_hash, "svg_hash": svg_hash, "chart_hash": chart_hash, "include_shensha": include_shensha},
            version,
        )
        result = {
            "format": "html",
            "html": html,
            "html_hash": html_hash,
            "svg_hash": svg_hash,
            "chart_hash": chart_hash,
            "include_shensha": include_shensha,
            "title": title,
            "evidence_id": evidence_id,
        }
        output_payload = html
    else:
        try:
            from zwds.render import render_chart_svg

            svg = render_chart_svg(chart, include_shensha=include_shensha, title=title)
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"SVG render failed: {exc}") from exc
        svg_hash = sha256_domain("svg", {"svg": svg})
        evidence_id = make_evidence_id(
            "chart-svg",
            {"svg_hash": svg_hash, "chart_hash": chart_hash, "include_shensha": include_shensha},
            version,
        )
        result = {
            "format": "svg",
            "svg": svg,
            "svg_hash": svg_hash,
            "chart_hash": chart_hash,
            "include_shensha": include_shensha,
            "title": title,
            "evidence_id": evidence_id,
        }
        output_payload = svg
    if req.get("output_file") is not None:
        out_path_val = _require_str(req, "output_file")
        out_path = Path(out_path_val)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_payload, encoding="utf-8")
        result["output_file"] = str(out_path)
    return result


def tool_chart_render(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return _render_chart_request(req, version)


def tool_chart_render_html(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return _render_chart_request(req, version, force_format="html")


def _extract_birth_from_request(req: dict[str, Any]) -> dict[str, Any]:
    if "birth" in req:
        if not isinstance(req["birth"], dict):
            raise ToolError("invalid_input", "birth must be a JSON object")
        _check_keys(req["birth"], BIRTH_KEYS | {"case_id"}, "birth")
        if "case_id" in req["birth"]:
            raise ToolError("invalid_input", "case_id is not accepted in birth input")
        if any(k in req for k in BIRTH_KEYS):
            raise ToolError("invalid_input", "provide birth fields either under birth or at top level, not both")
        birth = copy.deepcopy(req["birth"])
    else:
        birth = {k: copy.deepcopy(req[k]) for k in BIRTH_KEYS if k in req}
    if not birth:
        raise ToolError("invalid_input", "explicit birth input is required")
    return birth


def _chart_signature(chart: dict[str, Any]) -> dict[str, Any]:
    inp = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    corrected = inp.get("corrected") if isinstance(inp.get("corrected"), dict) else {}
    birth = chart.get("birth") if isinstance(chart.get("birth"), dict) else {}
    lunar = birth.get("lunar") if isinstance(birth.get("lunar"), dict) else {}
    main_by_palace: dict[str, list[Any]] = {}
    for p in chart.get("palaces") or []:
        if not isinstance(p, dict):
            continue
        main_by_palace[str(p.get("palace") or "")] = [
            s.get("name") for s in (p.get("stars") or [])
            if isinstance(s, dict) and s.get("category") == "主曜"
        ]
    return {
        "corrected_date": corrected.get("corrected_date"),
        "corrected_time": corrected.get("corrected_time"),
        "hour_branch": corrected.get("hour_branch"),
        "day_ganzhi": birth.get("day_ganzhi"),
        "lunar_date": f"{lunar.get('year')}-{lunar.get('month')}-{lunar.get('day')}",
        "leap": bool(lunar.get("leap")),
        "wuxing_ju": chart.get("wuxing_ju"),
        "ming_branch": chart.get("ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "life_master": chart.get("life_master"),
        "body_master": chart.get("body_master"),
        "main_stars_by_palace": main_by_palace,
    }


def _diff_signature(base: dict[str, Any], other: dict[str, Any]) -> list[str]:
    return sorted(k for k in base if base.get(k) != other.get(k))


def _shift_birth_date(birth: dict[str, Any], day_shift: int) -> dict[str, Any]:
    out = copy.deepcopy(birth)
    if day_shift == 0:
        return out
    date_str = str(out.get("date") or "")
    calendar = str(out.get("calendar") or "").lower()
    if calendar == "solar":
        out["date"] = (Date.fromisoformat(date_str) + timedelta(days=day_shift)).isoformat()
    else:
        y, m, d = (int(x) for x in date_str.split("-"))
        leap = bool(out.get("leap", False))
        solar = lunar_to_solar_date(y, m, d, leap) + timedelta(days=day_shift)
        rec = solar_to_lunar(solar.year, solar.month, solar.day)
        l = rec["lunar"]
        out["date"] = f"{int(l['year']):04d}-{int(l['month']):02d}-{int(l['day']):02d}"
        out["leap"] = bool(l.get("leap", False))
    return out


def _format_offset_date(offset: int) -> str:
    sign = "+" if offset >= 0 else "-"
    a = abs(offset)
    return f"{sign}{a // 60:02d}:{a % 60:02d}"


def tool_chart_check_boundary(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    allowed = BIRTH_KEYS | {
        "birth", "pan_type", "pan", "window_minutes", "step_minutes",
        "include_correction_modes", "include_dst_sensitivity",
    }
    _check_keys(req, allowed)
    birth = _extract_birth_from_request(req)
    if "pan_type" in req and "pan" in req:
        raise ToolError("invalid_input", "provide only one of pan_type or pan")
    pan = _normalize_pan_type(req.get("pan_type", req.get("pan")))
    window = _optional_int(req, "window_minutes", 60)
    step = _optional_int(req, "step_minutes", 15)
    assert window is not None and step is not None
    if window < 1 or window > 180:
        raise ToolError("invalid_input", "window_minutes must be between 1 and 180")
    if step < 1 or step > 60:
        raise ToolError("invalid_input", "step_minutes must be between 1 and 60")
    include_modes = req.get("include_correction_modes", True)
    include_dst = req.get("include_dst_sensitivity", True)
    if not isinstance(include_modes, bool):
        raise ToolError("invalid_input", "include_correction_modes must be a boolean")
    if not isinstance(include_dst, bool):
        raise ToolError("invalid_input", "include_dst_sensitivity must be a boolean")
    ruleset = load_ruleset()
    errors = validate_ruleset(ruleset)
    if errors:
        raise ToolError("internal_error", "ruleset validation failed", details={"errors": errors[:5]})

    def _build(b: dict[str, Any]) -> dict[str, Any]:
        return build_chart(b, ruleset=ruleset, pan_type=pan)

    baseline_chart = _build(birth)
    baseline_norm = baseline_chart.get("input") or {}
    baseline_sig = _chart_signature(baseline_chart)
    baseline_corrected = baseline_norm.get("corrected") or {}
    baseline_hash = sha256_domain("chart", baseline_chart)
    raw_time = str((baseline_norm.get("original") or {}).get("time") or "")
    raw_h, raw_m = (int(x) for x in raw_time.split(":")[:2])
    raw_minutes = raw_h * 60 + raw_m
    base_date_str = str((baseline_norm.get("original") or {}).get("date") or birth.get("date") or "")
    base_calendar = str(baseline_norm.get("calendar") or birth.get("calendar") or "solar").lower()

    offsets = set(range(-window, window + 1, step))
    offsets.add(-window)
    offsets.add(0)
    offsets.add(window)
    candidates: list[dict[str, Any]] = []
    for offset in sorted(offsets):
        total = raw_minutes + offset
        day_shift = total // (24 * 60)
        cand_minutes = total % (24 * 60)
        cand_time = f"{cand_minutes // 60:02d}:{cand_minutes % 60:02d}"
        cand_birth = _shift_birth_date(birth, day_shift)
        cand_birth["time"] = cand_time
        cand_birth.pop("time_branch", None)
        # Keep the input date for day_shift=0 to avoid lunar round-trip noise.
        if day_shift == 0:
            cand_birth["date"] = birth.get("date")
            if "leap" in birth:
                cand_birth["leap"] = birth.get("leap")
        try:
            cand_chart = _build(cand_birth)
        except Exception as exc:  # noqa: BLE001
            candidates.append({
                "offset_minutes": offset,
                "offset_label": _format_offset_date(offset),
                "input_time": cand_time,
                "error": f"{type(exc).__name__}: {exc}",
            })
            continue
        sig = _chart_signature(cand_chart)
        changed = _diff_signature(baseline_sig, sig)
        cand_hash = sha256_domain("chart", cand_chart)
        corrected = ((cand_chart.get("input") or {}).get("corrected") or {})
        candidates.append({
            "offset_minutes": offset,
            "offset_label": _format_offset_date(offset),
            "input_time": cand_time,
            "corrected_time": corrected.get("corrected_time"),
            "corrected_date": corrected.get("corrected_date"),
            "hour_branch": corrected.get("hour_branch"),
            "chart_hash": cand_hash,
            "chart_changed": cand_hash != baseline_hash,
            "changed_fields": changed,
        })

    # Group contiguous candidate offsets by hour branch + corrected date for readability.
    segments: list[dict[str, Any]] = []
    for cand in candidates:
        if "error" in cand:
            continue
        key = (cand.get("corrected_date"), cand.get("hour_branch"))
        if segments and segments[-1]["_key"] == key:
            seg = segments[-1]
            seg["end_offset_minutes"] = cand["offset_minutes"]
            seg["end_offset_label"] = cand["offset_label"]
            seg["end_input_time"] = cand["input_time"]
            seg["candidate_count"] += 1
        else:
            segments.append({
                "_key": key,
                "start_offset_minutes": cand["offset_minutes"],
                "end_offset_minutes": cand["offset_minutes"],
                "start_offset_label": cand["offset_label"],
                "end_offset_label": cand["offset_label"],
                "start_input_time": cand["input_time"],
                "end_input_time": cand["input_time"],
                "corrected_date": cand.get("corrected_date"),
                "hour_branch": cand.get("hour_branch"),
                "candidate_count": 1,
            })
    for seg in segments:
        seg.pop("_key", None)

    valid_candidates = [c for c in candidates if "error" not in c]
    hour_branches = sorted({str(c.get("hour_branch")) for c in valid_candidates if c.get("hour_branch")})
    dates = sorted({str(c.get("corrected_date")) for c in valid_candidates if c.get("corrected_date")})
    changed_candidates = [c for c in valid_candidates if c.get("chart_changed")]
    summary = {
        "baseline_input_time": raw_time,
        "baseline_corrected_time": baseline_corrected.get("corrected_time"),
        "baseline_corrected_date": baseline_corrected.get("corrected_date"),
        "baseline_hour_branch": baseline_corrected.get("hour_branch"),
        "candidate_count": len(valid_candidates),
        "hour_branches_in_window": hour_branches,
        "corrected_dates_in_window": dates,
        "shichen_boundary_within_window": len(hour_branches) > 1,
        "date_boundary_within_window": len(dates) > 1,
        "chart_changes_within_window": bool(changed_candidates),
        "changed_candidate_count": len(changed_candidates),
        "window_minutes": window,
        "step_minutes": step,
    }
    warnings: list[str] = []
    if summary["shichen_boundary_within_window"]:
        warnings.append(
            f"Within ±{window} minutes, corrected shichen spans {hour_branches}; confirm the birth "
            "record or present multiple chart scenarios instead of choosing one silently."
        )
    if summary["date_boundary_within_window"]:
        warnings.append(
            f"Within ±{window} minutes, correction crosses a calendar date boundary ({dates}); "
            "check day pillar and lunar date sensitivity."
        )
    if summary["chart_changes_within_window"] and not summary["shichen_boundary_within_window"]:
        warnings.append("Chart output changes within the scan window even when the hour branch is stable.")
    if baseline_corrected.get("equation_of_time_applied"):
        warnings.append(
            "true_solar_time mode applied the NOAA/Spencer equation-of-time approximation; "
            "historical timezone or DST rules outside the ruleset tables still require verification."
        )

    mode_sensitivity: dict[str, Any] = {"included": include_modes, "modes": {}}
    if include_modes:
        for mode in ("trad_luoyang", "clock", "true_solar_time"):
            mb = copy.deepcopy(birth)
            mb["correction_mode"] = mode
            try:
                mchart = _build(mb)
                msig = _chart_signature(mchart)
                mcorrected = ((mchart.get("input") or {}).get("corrected") or {})
                mode_sensitivity["modes"][mode] = {
                    "available": True,
                    "corrected_time": mcorrected.get("corrected_time"),
                    "corrected_date": mcorrected.get("corrected_date"),
                    "hour_branch": mcorrected.get("hour_branch"),
                    "chart_hash": sha256_domain("chart", mchart),
                    "chart_changed_from_baseline": sha256_domain("chart", mchart) != baseline_hash,
                    "changed_fields": _diff_signature(baseline_sig, msig),
                }
            except Exception as exc:  # noqa: BLE001
                mode_sensitivity["modes"][mode] = {
                    "available": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        mode_hashes = {
            v.get("chart_hash") for v in mode_sensitivity["modes"].values()
            if isinstance(v, dict) and v.get("available")
        }
        mode_sensitivity["chart_differs_across_modes"] = len(mode_hashes) > 1

    dst_sensitivity: dict[str, Any] = {
        "included": include_dst,
        "baseline_dst_period": copy.deepcopy(baseline_corrected.get("dst_period")),
        "checks": {},
    }
    if include_dst:
        for dst_mode in ("auto", "yes", "no"):
            db = copy.deepcopy(birth)
            db["dst"] = dst_mode
            try:
                dchart = _build(db)
                dcorrected = ((dchart.get("input") or {}).get("corrected") or {})
                dsig = _chart_signature(dchart)
                dst_sensitivity["checks"][dst_mode] = {
                    "available": True,
                    "dst_applied": bool(dcorrected.get("dst_applied")),
                    "dst_period": copy.deepcopy(dcorrected.get("dst_period")),
                    "corrected_time": dcorrected.get("corrected_time"),
                    "corrected_date": dcorrected.get("corrected_date"),
                    "hour_branch": dcorrected.get("hour_branch"),
                    "chart_hash": sha256_domain("chart", dchart),
                    "chart_changed_from_baseline": sha256_domain("chart", dchart) != baseline_hash,
                    "changed_fields": _diff_signature(baseline_sig, dsig),
                }
            except Exception as exc:  # noqa: BLE001
                dst_sensitivity["checks"][dst_mode] = {
                    "available": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        dst_hashes = {
            v.get("chart_hash") for v in dst_sensitivity["checks"].values()
            if isinstance(v, dict) and v.get("available")
        }
        dst_sensitivity["chart_differs_across_dst_modes"] = len(dst_hashes) > 1
        if dst_sensitivity["chart_differs_across_dst_modes"]:
            warnings.append(
                "Historical DST setting (auto/yes/no) changes the chart for this date; verify the "
                "birth record and applicable historical DST period."
            )

    payload = {
        "correction_mode": baseline_norm.get("correction_mode"),
        "pan_type": pan,
        "baseline": {
            "input_time": raw_time,
            "input_date": base_date_str,
            "corrected_time": baseline_corrected.get("corrected_time"),
            "corrected_date": baseline_corrected.get("corrected_date"),
            "hour_branch": baseline_corrected.get("hour_branch"),
            "chart_hash": baseline_hash,
        },
        "summary": summary,
        "candidates": candidates,
        "segments": segments,
        "correction_mode_sensitivity": mode_sensitivity,
        "dst_sensitivity": dst_sensitivity,
        "warnings": warnings,
        "note": (
            "Deterministic boundary scan only; it reports chart/shichen sensitivity and never "
            "selects a chart from life events or claims predictive accuracy."
        ),
    }
    boundary_hash = sha256_domain("chart-boundary", payload)
    input_hash = sha256_domain(
        "birth-input",
        {
            "birth": birth,
            "pan_type": pan,
            "window_minutes": window,
            "step_minutes": step,
            "anshing_ruleset_version": version.get("anshing_ruleset_version"),
        },
    )
    evidence_id = make_evidence_id(
        "boundary",
        {"boundary_hash": boundary_hash, "input_hash": input_hash, "baseline_chart_hash": baseline_hash},
        version,
    )
    result = dict(payload)
    result.update({
        "boundary_hash": boundary_hash,
        "input_hash": input_hash,
        "baseline_chart_hash": baseline_hash,
        "evidence_id": evidence_id,
    })
    return result


CHART_TIMELINE_ALLOWED = BIRTH_KEYS | {
    "birth", "pan_type", "pan", "mode", "years", "start_year", "end_year",
    "year", "months",
}


def tool_chart_timeline(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, CHART_TIMELINE_ALLOWED)
    birth = _extract_birth_from_request(req)
    if "pan_type" in req and "pan" in req:
        raise ToolError("invalid_input", "provide only one of pan_type or pan")
    pan = _normalize_pan_type(req.get("pan_type", req.get("pan")))
    mode = req.get("mode", "annual")
    if not isinstance(mode, str) or mode.strip().lower() not in {"annual", "monthly"}:
        raise ToolError(
            "invalid_input",
            f"mode must be 'annual' or 'monthly': {mode!r}",
            details={"allowed_modes": ["annual", "monthly"]},
        )
    mode = mode.strip().lower()
    years: list[int] = []
    if req.get("years") is not None:
        raw_years = req["years"]
        if not isinstance(raw_years, list) or not raw_years:
            raise ToolError("invalid_input", "years must be a non-empty list of integers")
        for item in raw_years:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ToolError("invalid_input", "years must contain integers")
            years.append(item)
    elif req.get("start_year") is not None or req.get("end_year") is not None:
        start = _optional_int(req, "start_year")
        end = _optional_int(req, "end_year")
        if start is None or end is None:
            raise ToolError("invalid_input", "start_year and end_year must both be provided")
        if end < start:
            raise ToolError("invalid_input", "end_year must be >= start_year")
        years = list(range(start, end + 1))
    elif req.get("year") is not None:
        y = req["year"]
        if isinstance(y, bool) or not isinstance(y, int):
            raise ToolError("invalid_input", "year must be an integer")
        years = [y]
    if mode == "annual":
        if not years:
            raise ToolError("invalid_input", "annual timeline requires years, start_year/end_year or year")
        years = sorted(set(years))
        if len(years) > 50:
            raise ToolError("invalid_input", "timeline supports at most 50 years per request")
        if any(y < 1 or y > 9999 for y in years):
            raise ToolError("invalid_input", "year out of range")
    else:
        if len(set(years)) != 1:
            raise ToolError("invalid_input", "monthly timeline requires a single year (year or start_year=end_year)")
        target_year = years[0]
        if target_year < 1 or target_year > 9999:
            raise ToolError("invalid_input", "year out of range")
        raw_months = req.get("months")
        if raw_months is None:
            months = list(range(1, 13))
        else:
            if not isinstance(raw_months, list) or not raw_months:
                raise ToolError("invalid_input", "months must be a non-empty list of integers 1..12")
            months = []
            for item in raw_months:
                if isinstance(item, bool) or not isinstance(item, int) or not (1 <= item <= 12):
                    raise ToolError("invalid_input", "months must contain integers between 1 and 12")
                months.append(item)
            months = sorted(set(months))
        years = [target_year]
        query_list = [{"year": target_year, "month": m} for m in months]
    if mode == "annual":
        query_list = [{"year": y} for y in years]

    ruleset = load_ruleset()
    errors = validate_ruleset(ruleset)
    if errors:
        raise ToolError("internal_error", "ruleset validation failed", details={"errors": errors[:5]})
    items: list[dict[str, Any]] = []
    for q in query_list:
        q_chart = build_chart(copy.deepcopy(birth), ruleset=ruleset, pan_type=pan, query=q)
        layer_name = mode
        layer_obj = (q_chart.get("layers") or {}).get(layer_name)
        if not isinstance(layer_obj, dict):
            raise ToolError("layer_unavailable", f"timeline layer unavailable: {layer_name}")
        digest = _layer_digest(q_chart, layer_name) or {}
        try:
            state = build_state_snapshot(q_chart, layer=layer_name)
        except YishuStateError as exc:
            raise ToolError("invalid_input", str(exc)) from exc
        chash = sha256_domain("chart", q_chart)
        shash = change_analysis_mod.state_hash(state, q_chart, layer_name, version)
        meta = digest.get("layer_metadata") or {}
        label = (
            f"{q['year']} 流年" if mode == "annual"
            else f"{q['year']}年{q['month']}月 流月"
        )
        item_payload = {
            "label": label,
            "query": q,
            "layer": layer_name,
            "year": q.get("year"),
            "month": q.get("month"),
            "year_ganzhi": meta.get("year_ganzhi"),
            "month_ganzhi": meta.get("month_ganzhi"),
            "lunar_month": meta.get("lunar_month"),
            "leap": meta.get("leap"),
            "layer_ming_branch": (digest.get("anchors") or {}).get("layer_ming_branch") or meta.get("ming_branch"),
            "ming_palace": digest.get("ming_palace"),
            "sihua": digest.get("sihua"),
            "main_stars_by_palace": digest.get("main_stars_by_palace"),
            "solar_date_range": digest.get("solar_date_range"),
            "chart_hash": chash,
            "state_hash": shash,
        }
        item_evidence_id = make_evidence_id(
            "timeline-item",
            {"layer": layer_name, "query": q, "chart_hash": chash, "state_hash": shash},
            version,
        )
        item_payload["evidence_id"] = item_evidence_id
        items.append(item_payload)

    timeline_hash = sha256_domain(
        "chart-timeline",
        {
            "mode": mode,
            "queries": query_list,
            "items": [
                {"query": i["query"], "chart_hash": i["chart_hash"], "state_hash": i["state_hash"]}
                for i in items
            ],
            "pan_type": pan,
        },
    )
    input_hash = sha256_domain(
        "birth-input",
        {
            "birth": birth,
            "pan_type": pan,
            "mode": mode,
            "queries": query_list,
            "anshing_ruleset_version": version.get("anshing_ruleset_version"),
        },
    )
    evidence_id = make_evidence_id(
        "timeline",
        {"timeline_hash": timeline_hash, "input_hash": input_hash},
        version,
    )
    summary = {
        "item_count": len(items),
        "mode": mode,
        "years": years,
        "unique_layer_ming_branches": sorted({
            str(i.get("layer_ming_branch")) for i in items if i.get("layer_ming_branch")
        }),
        "sihua_series": {
            typ: [((i.get("sihua") or {}).get(typ)) for i in items]
            for typ in ("化祿", "化權", "化科", "化忌")
        },
    }
    return {
        "mode": mode,
        "pan_type": pan,
        "years": years,
        "months": [q["month"] for q in query_list] if mode == "monthly" else [],
        "item_count": len(items),
        "summary": summary,
        "items": items,
        "timeline_hash": timeline_hash,
        "input_hash": input_hash,
        "evidence_id": evidence_id,
        "note": (
            "Batch timeline summaries come from deterministic chart layers; each item exposes "
            "layer ming branch, sihua and main stars by palace. Re-derive detailed state with "
            "chart.state when needed; never use life events to select a chart."
        ),
    }


def tool_chart_transform(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return change_analysis_mod.tool_chart_transform(req, version)


def tool_chart_diff(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return change_analysis_mod.tool_chart_diff(req, version)


# ---------------------------------------------------------------------------
# Knowledge retrieval
# ---------------------------------------------------------------------------


def _knowledge_context() -> dict[str, Any]:
    try:
        index_mod.ensure_index_ready()
    except Exception as exc:  # noqa: BLE001
        raise ToolError("index_unavailable", f"knowledge index unavailable: {exc}") from exc
    try:
        quarantined = assertions_mod.load_quarantined_assertions()
        entries_all = index_mod.load_entries_catalog()
        assertions_all = index_mod.load_assertions_catalog()
        rules_all = index_mod.load_rules_catalog()
        clauses_all = index_mod.load_clauses_catalog()
    except Exception as exc:  # noqa: BLE001
        raise ToolError("index_unavailable", f"knowledge catalog load failed: {exc}") from exc
    quarantined_entry_ids = {
        str(item.get("entry_id")) for item in quarantined if isinstance(item, dict) and item.get("entry_id")
    }
    quarantined_assertion_ids = {
        str(item.get("assertion_id")) for item in quarantined if isinstance(item, dict) and item.get("assertion_id")
    }
    active_entries = [
        e for e in entries_all if str(e.get("entry_id")) not in quarantined_entry_ids
    ]
    entries_by_id = {str(e.get("entry_id")): e for e in active_entries}
    entries_all_by_id = {str(e.get("entry_id")): e for e in entries_all}

    active_assertions = [
        a for a in assertions_all
        if str(a.get("assertion_id")) not in quarantined_assertion_ids
        and str(a.get("entry_id")) not in quarantined_entry_ids
    ]
    active_assertion_ids = {str(a.get("assertion_id")) for a in active_assertions}
    assertions_by_id = {str(a.get("assertion_id")): a for a in active_assertions}

    claims, quarantined_claim_ids, all_claims_by_id = _load_claims(
        entries_by_id, entries_all_by_id, quarantined_entry_ids
    )
    claims_by_id = {str(c["claim_id"]): c for c in claims}

    active_rules: list[dict[str, Any]] = []
    quarantined_rule_ids: set[str] = set()
    for rule in rules_all:
        linked_q = False
        for ref in rule.get("knowledge_refs") or []:
            if not isinstance(ref, dict):
                continue
            if str(ref.get("entry_id") or "") in quarantined_entry_ids:
                linked_q = True
                break
            if str(ref.get("assertion_id") or "") in quarantined_assertion_ids:
                linked_q = True
                break
            for cid in ref.get("claim_ids") or []:
                if str(cid) in quarantined_claim_ids:
                    linked_q = True
                    break
            if linked_q:
                break
        if linked_q:
            quarantined_rule_ids.add(str(rule.get("rule_id")))
        else:
            active_rules.append(rule)
    rules_by_id = {str(r.get("rule_id")): r for r in active_rules}
    rules_all_by_id = {str(r.get("rule_id")): r for r in rules_all}
    section_titles: dict[str, str] = {}
    try:
        for work_doc in entries_mod.load_section_works().values():
            for node in work_doc.get("nodes") or []:
                if isinstance(node, dict) and node.get("section_id"):
                    section_titles[str(node["section_id"])] = str(node.get("title") or "")
    except Exception:  # noqa: BLE001
        section_titles = {}
    for clause in clauses_all:
        if isinstance(clause, dict):
            clause["section_title"] = section_titles.get(str(clause.get("section_id")))
    clauses_by_id = {str(c.get("clause_id")): c for c in clauses_all}
    return {
        "entries_all": entries_all,
        "entries": active_entries,
        "entries_by_id": entries_by_id,
        "entries_all_by_id": entries_all_by_id,
        "assertions": active_assertions,
        "assertions_by_id": assertions_by_id,
        "assertion_ids": active_assertion_ids,
        "rules": active_rules,
        "rules_by_id": rules_by_id,
        "rules_all_by_id": rules_all_by_id,
        "clauses": clauses_all,
        "clauses_by_id": clauses_by_id,
        "clause_ids": set(clauses_by_id),
        "claims": claims,
        "claims_by_id": claims_by_id,
        "all_claims_by_id": all_claims_by_id,
        "quarantined_entry_ids": quarantined_entry_ids,
        "quarantined_assertion_ids": quarantined_assertion_ids,
        "quarantined_claim_ids": quarantined_claim_ids,
        "quarantined_rule_ids": quarantined_rule_ids,
    }


def _load_claims(
    active_entries_by_id: dict[str, dict[str, Any]],
    all_entries_by_id: dict[str, dict[str, Any]],
    quarantined_entry_ids: set[str],
) -> tuple[list[dict[str, Any]], set[str], dict[str, dict[str, Any]]]:
    db = index_mod.ensure_index_ready()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        links: dict[str, list[str]] = {}
        for cid, eid in con.execute(
            "SELECT claim_id, entry_id FROM entry_claims ORDER BY claim_id, ordinal"
        ).fetchall():
            links.setdefault(str(cid), []).append(str(eid))
        rows = con.execute(
            "SELECT claim_id, work, section_id, block_type, page_start, page_end, "
            "line_start, line_end, raw_text, source_lines_json, source_status, review_status, "
            "transcription_file, transcription_line_start, transcription_line_end, "
            "printed_page_start, printed_page_end FROM claims ORDER BY claim_id"
        ).fetchall()
    finally:
        con.close()
    searchable: list[dict[str, Any]] = []
    quarantined_claim_ids: set[str] = set()
    all_by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        (cid, work, section_id, block_type, page_start, page_end, line_start, line_end,
         raw_text, source_lines_json, source_status, review_status, transcription_file,
         transcription_line_start, transcription_line_end, printed_page_start,
         printed_page_end) = row
        cid = str(cid)
        linked = links.get(cid, [])
        active_links = [eid for eid in linked if eid in active_entries_by_id]
        quarantined_links = [eid for eid in linked if eid in quarantined_entry_ids]
        rec: dict[str, Any] = {
            "claim_id": cid,
            "work": work,
            "section_id": section_id,
            "block_type": block_type,
            "page_start": page_start,
            "page_end": page_end,
            "line_start": line_start,
            "line_end": line_end,
            "raw_text": raw_text,
            "source_lines": json.loads(source_lines_json) if source_lines_json else [],
            "source_status": source_status,
            "review_status": review_status,
            "entry_ids": active_links,
        }
        for key, val in (
            ("transcription_file", transcription_file),
            ("transcription_line_start", transcription_line_start),
            ("transcription_line_end", transcription_line_end),
            ("printed_page_start", printed_page_start),
            ("printed_page_end", printed_page_end),
        ):
            if val is not None:
                rec[key] = val
        rec["_all_entry_ids"] = linked
        rec["_active_entry_ids"] = active_links
        rec["_quarantined_links"] = quarantined_links
        all_by_id[cid] = rec
        # A claim is excluded from search/counts when all its linked entries are quarantined.
        if linked and not active_links:
            quarantined_claim_ids.add(cid)
            continue
        if quarantined_links and not active_links:
            quarantined_claim_ids.add(cid)
            continue
        # Remove private helper keys from the public record.
        public = {k: v for k, v in rec.items() if not k.startswith("_")}
        searchable.append(public)
    return searchable, quarantined_claim_ids, all_by_id


def _entry_citations(entry: dict[str, Any]) -> list[str]:
    eid = str(entry.get("entry_id") or "")
    cites = sorted({
        f"[{eid}/{p.get('claim_id')}]"
        for p in (entry.get("passages") or [])
        if isinstance(p, dict) and p.get("claim_id")
    })
    if not cites and eid:
        cites = [f"[{eid}]"]
    return cites


def _assertion_citations(assertion: dict[str, Any]) -> list[str]:
    eid = str(assertion.get("entry_id") or "")
    cites = sorted({
        f"[{eid}/{cid}]" for cid in (assertion.get("claim_ids") or []) if str(cid)
    })
    if not cites and eid:
        cites = [f"[{eid}]"]
    return cites


def _claim_citations(claim: dict[str, Any]) -> list[str]:
    cid = str(claim.get("claim_id") or "")
    cites = sorted({
        f"[{eid}/{cid}]" for eid in (claim.get("entry_ids") or []) if str(eid)
    })
    if not cites and cid:
        cites = [f"[{cid}]"]
    return cites


def _rule_citations(rule: dict[str, Any]) -> list[str]:
    rid = str(rule.get("rule_id") or "")
    return [f"[{rid}]"] if rid else []


def _clause_citations(clause: dict[str, Any]) -> list[str]:
    cid = str(clause.get("clause_id") or "")
    return [f"[{cid}]"] if cid else []


def _source_anchor(provenance: Any, passage: dict[str, Any] | None = None) -> dict[str, Any]:
    prov = provenance if isinstance(provenance, dict) else {}
    anchor: dict[str, Any] = {
        "work": prov.get("work"),
        "work_title": prov.get("work_title"),
        "section_id": prov.get("section_id"),
        "section_title": prov.get("section_title"),
        "source_file": prov.get("source_file"),
        "page_range": prov.get("page_range"),
        "line_range": prov.get("line_range"),
    }
    if passage:
        for key in (
            "claim_id", "page_start", "page_end", "line_start", "line_end",
            "source_status", "transcription_file", "printed_page_start",
        ):
            if passage.get(key) is not None:
                anchor[key] = passage.get(key)
    return {k: v for k, v in anchor.items() if v is not None}


def _relevant_entry_passages(entry: dict[str, Any], query_terms: list[str] | None = None) -> list[dict[str, Any]]:
    passages = [
        (idx, p) for idx, p in enumerate(entry.get("passages") or [])
        if isinstance(p, dict) and str(p.get("raw_text") or "").strip()
    ]
    if not passages:
        return []
    domain = str(entry.get("domain") or "")
    max_passages = 4 if domain in {"palace_overview", "palace_star"} else 2
    max_chars = 2200 if domain == "palace_overview" else 1200
    terms = [t for t in (query_terms or []) if t]

    def score(item: tuple[int, dict[str, Any]]) -> tuple[int, int, int]:
        idx, passage = item
        text = _norm_text(passage.get("raw_text") or "")
        matched = sum(1 for term in terms if term in text)
        # Prefer passages with substantive content over bare heading fragments.
        return (-matched, 0 if len(text) >= 24 else 1, idx)

    ordered = sorted(passages, key=score) if terms else sorted(passages, key=lambda x: (0 if len(str(x[1].get("raw_text") or "")) >= 24 else 1, x[0]))
    out: list[dict[str, Any]] = []
    used_chars = 0
    entry_id = str(entry.get("entry_id") or "")
    for _idx, passage in ordered:
        raw_text = str(passage.get("raw_text") or "")
        if out and used_chars >= max_chars:
            break
        if len(out) >= max_passages:
            break
        out.append({
            "claim_id": passage.get("claim_id"),
            "raw_text": raw_text,
            "page_start": passage.get("page_start"),
            "page_end": passage.get("page_end"),
            "line_start": passage.get("line_start"),
            "line_end": passage.get("line_end"),
            "source_status": passage.get("source_status"),
            "review_status": passage.get("review_status"),
            "citation": f"[{entry_id}/{passage.get('claim_id')}]" if passage.get("claim_id") else f"[{entry_id}]",
        })
        used_chars += len(raw_text)
    return out


def _status_fields(review_status: Any, kind: str) -> dict[str, Any]:
    status = str(review_status or "draft")
    reviewed = status == "reviewed"
    if kind == "entry":
        group = "reviewed_source_entry" if reviewed else "draft_source_entry"
        note = (
            "Source entry premise; preserve draft/reviewed status; not verified truth."
        )
    elif kind == "claim":
        group = "source_claim"
        note = "Source claim/passage; review_status preserved; not verified truth."
    elif kind == "assertion":
        group = "reviewed_assertion" if reviewed else "draft_assertion"
        note = (
            "Reviewed computational assertion reference; not verified truth, not prediction."
            if reviewed else "Draft assertion; not reviewed evidence, not verified truth."
        )
    elif kind == "clause":
        if status == "reviewed":
            group = "reviewed_clause"
            note = "Reviewed clause decomposition with exact source quote; analytical fields remain interpretation, not verified truth or prediction."
        elif status == "rejected":
            group = "rejected_clause"
            note = "Rejected clause; not positive support and not verified truth."
        elif status == "needs_review":
            group = "needs_review_clause"
            note = "Clause needs semantic review; quote is source text, analytical fields are not verified truth."
        else:
            group = "draft_clause"
            note = "Draft clause decomposition; exact source quote preserved, derived condition/outcome fields are not reviewed evidence or prediction."
    else:
        group = "reviewed_rule" if reviewed else "draft_rule"
        note = (
            "Reviewed computational rule reference; not verified truth, not prediction."
            if reviewed else "Draft rule; not reviewed evidence, not verified truth."
        )
    return {
        "reviewed": reviewed,
        "draft": not reviewed,
        "status_group": group,
        "status_note": note,
    }


def _entry_card(
    entry: dict[str, Any],
    version: dict[str, Any],
    matched_fields: list[str],
    *,
    query_terms: list[str] | None = None,
) -> dict[str, Any]:
    passages = [p for p in (entry.get("passages") or []) if isinstance(p, dict)]
    cites = _entry_citations(entry)
    excerpt = str(passages[0].get("raw_text") or "") if passages else str(entry.get("quote") or "")
    status_fields = _status_fields(entry.get("review_status"), "entry")
    relevant = (
        _relevant_entry_passages(entry, query_terms)
        if str(entry.get("domain") or "") == "palace_overview" else []
    )
    item = {
        "kind": "entry",
        "id": entry["entry_id"],
        "entry_id": entry["entry_id"],
        "work": entry.get("work"),
        "work_title": entry.get("work_title"),
        "section_id": entry.get("section_id"),
        "section_title": entry.get("section_title"),
        "domain": entry.get("domain"),
        "title": entry.get("title"),
        "subjects": copy.deepcopy(entry.get("subjects") or {}),
        "modality": entry.get("modality"),
        "review_status": entry.get("review_status"),
        "status_label": str(entry.get("review_status") or "draft"),
        **status_fields,
        "passage_count": len(passages),
        "excerpt": excerpt[:600],
        "citations": cites,
        "source_anchor": _source_anchor(entry.get("provenance"), passages[0] if passages else None),
        "provenance": copy.deepcopy(entry.get("provenance") or {}),
        "matched_fields": matched_fields,
        "evidence_id": make_evidence_id(
            "entry",
            {"entry_id": entry["entry_id"], "content_hash": sha256_domain("entry-content", entry)},
            version,
        ),
        "version_hash": version_hash(version),
    }
    if relevant:
        item["relevant_passages"] = relevant
    return item


def _entry_full(entry: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    item = _entry_card(entry, version, [])
    item.update({
        "record": copy.deepcopy(entry),
        "passages": copy.deepcopy(entry.get("passages") or []),
        "chart_facts": copy.deepcopy(entry.get("chart_facts") or []),
        "reasoning_moves": copy.deepcopy(entry.get("reasoning_moves") or []),
        "related_entries": copy.deepcopy(entry.get("related_entries") or []),
    })
    item.pop("excerpt", None)
    return item


def _claim_card(claim: dict[str, Any], kind: str, version: dict[str, Any], matched_fields: list[str]) -> dict[str, Any]:
    status_fields = _status_fields(claim.get("review_status"), "claim")
    return {
        "kind": kind,
        "id": claim["claim_id"],
        "claim_id": claim["claim_id"],
        "entry_ids": copy.deepcopy(claim.get("entry_ids") or []),
        "work": claim.get("work"),
        "section_id": claim.get("section_id"),
        "block_type": claim.get("block_type"),
        "page_start": claim.get("page_start"),
        "page_end": claim.get("page_end"),
        "line_start": claim.get("line_start"),
        "line_end": claim.get("line_end"),
        "raw_text": claim.get("raw_text"),
        "source_status": claim.get("source_status"),
        "review_status": claim.get("review_status"),
        "status_label": str(claim.get("review_status") or "source_claim"),
        **status_fields,
        "citations": _claim_citations(claim),
        "source_anchor": _source_anchor({
            "work": claim.get("work"),
            "section_id": claim.get("section_id"),
        }, claim),
        "matched_fields": matched_fields,
        "evidence_id": make_evidence_id(
            "claim",
            {"claim_id": claim["claim_id"], "content_hash": sha256_domain("claim-content", claim)},
            version,
        ),
        "version_hash": version_hash(version),
    }


def _assertion_card(assertion: dict[str, Any], version: dict[str, Any], matched_fields: list[str]) -> dict[str, Any]:
    passages = [p for p in (assertion.get("passages") or []) if isinstance(p, dict)]
    status_fields = _status_fields(assertion.get("review_status"), "assertion")
    raw_quote = assertion.get("quote")
    quote_preview = raw_quote
    quote_truncated = False
    if isinstance(raw_quote, str) and len(raw_quote) > 500:
        quote_preview = raw_quote[:500] + "…"
        quote_truncated = True
    return {
        "kind": "assertion",
        "id": assertion["assertion_id"],
        "assertion_id": assertion["assertion_id"],
        "entry_id": assertion.get("entry_id"),
        "entry_title": assertion.get("entry_title"),
        "entry_domain": assertion.get("entry_domain"),
        "work": assertion.get("work"),
        "section_id": assertion.get("section_id"),
        "layer_scope": copy.deepcopy(assertion.get("layer_scope") or []),
        "conditions": copy.deepcopy(assertion.get("conditions")),
        "outcome": copy.deepcopy(assertion.get("outcome")),
        "modality": assertion.get("modality"),
        "review_status": assertion.get("review_status"),
        "status_label": str(assertion.get("review_status") or "draft"),
        **status_fields,
        "claim_ids": copy.deepcopy(assertion.get("claim_ids") or []),
        "quote": quote_preview,
        "quote_chars": len(raw_quote) if isinstance(raw_quote, str) else None,
        "quote_truncated": quote_truncated,
        "subjects": copy.deepcopy(assertion.get("subjects") or {}),
        "citations": _assertion_citations(assertion),
        "passage_count": len(passages),
        "source_anchor": _source_anchor(assertion.get("provenance"), passages[0] if passages else None),
        "provenance": copy.deepcopy(assertion.get("provenance") or {}),
        "matched_fields": matched_fields,
        "evidence_id": make_evidence_id(
            "assertion",
            {
                "assertion_id": assertion["assertion_id"],
                "content_hash": sha256_domain("assertion-content", assertion),
            },
            version,
        ),
        "version_hash": version_hash(version),
    }


def _assertion_full(assertion: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    item = _assertion_card(assertion, version, [])
    item.update({
        "quote": assertion.get("quote"),
        "quote_truncated": False,
        "record": copy.deepcopy(assertion),
        "passages": copy.deepcopy(assertion.get("passages") or []),
    })
    return item


def _rule_card(rule: dict[str, Any], version: dict[str, Any], matched_fields: list[str]) -> dict[str, Any]:
    status_fields = _status_fields(rule.get("review_status"), "rule")
    return {
        "kind": "rule",
        "id": rule["rule_id"],
        "rule_id": rule["rule_id"],
        "description": rule.get("description"),
        "topic": rule.get("topic"),
        "rule_kind": rule.get("rule_kind"),
        "layer_scope": copy.deepcopy(rule.get("layer_scope") or []),
        "reasoning_moves": copy.deepcopy(rule.get("reasoning_moves") or []),
        "modality": rule.get("modality"),
        "condition": copy.deepcopy(rule.get("condition")),
        "conclusion": copy.deepcopy(rule.get("conclusion")),
        "source": copy.deepcopy(rule.get("source") or []),
        "knowledge_refs": copy.deepcopy(rule.get("knowledge_refs") or []),
        "disambiguation": get_rule_disambiguation(rule),
        "review_status": rule.get("review_status"),
        "status_label": str(rule.get("review_status") or "draft"),
        **status_fields,
        "citations": _rule_citations(rule),
        "matched_fields": matched_fields,
        "evidence_id": make_evidence_id(
            "rule",
            {"rule_id": rule["rule_id"], "content_hash": sha256_domain("rule-content", rule)},
            version,
        ),
        "version_hash": version_hash(version),
    }


def _clause_card(
    clause: dict[str, Any], version: dict[str, Any], matched_fields: list[str]
) -> dict[str, Any]:
    status_fields = _status_fields(clause.get("review_status"), "clause")
    passages = [p for p in (clause.get("passages") or []) if isinstance(p, dict)]
    source_anchor = _source_anchor(
        {
            "work": clause.get("work"),
            "section_id": clause.get("section_id"),
            "section_title": clause.get("section_title"),
        },
        passages[0] if passages else None,
    )
    for key in ("source_url", "source_revision"):
        if clause.get(key) is not None:
            source_anchor[key] = clause.get(key)
    return {
        "kind": "clause",
        "id": clause["clause_id"],
        "clause_id": clause["clause_id"],
        "work": clause.get("work"),
        "section_id": clause.get("section_id"),
        "section_title": clause.get("section_title"),
        "claim_id": clause.get("claim_id"),
        "quote": clause.get("quote"),
        "line_start": clause.get("line_start"),
        "line_end": clause.get("line_end"),
        "source_url": clause.get("source_url"),
        "source_revision": clause.get("source_revision"),
        "subject": copy.deepcopy(clause.get("subject") or {}),
        "condition_text": clause.get("condition_text"),
        "condition_expr": copy.deepcopy(clause.get("condition_expr")),
        "outcome_text": clause.get("outcome_text"),
        "outcome_tags": copy.deepcopy(clause.get("outcome_tags") or []),
        "modality": clause.get("modality"),
        "polarity": clause.get("polarity"),
        "caveats": copy.deepcopy(clause.get("caveats") or []),
        "notes": clause.get("notes"),
        "review_status": clause.get("review_status"),
        "status_label": str(clause.get("review_status") or "draft"),
        **status_fields,
        "semantic_review": copy.deepcopy(clause.get("semantic_review") or {}),
        "assertion_ids": copy.deepcopy(clause.get("assertion_ids") or []),
        "rule_ids": copy.deepcopy(clause.get("rule_ids") or []),
        "review_record_id": clause.get("review_record_id"),
        "citations": _clause_citations(clause),
        "passage_count": len(passages),
        "source_anchor": source_anchor,
        "provenance": {
            "work": clause.get("work"),
            "section_id": clause.get("section_id"),
            "claim_id": clause.get("claim_id"),
            "source_url": clause.get("source_url"),
            "source_revision": clause.get("source_revision"),
            "line_range": [clause.get("line_start"), clause.get("line_end")],
        },
        "matched_fields": matched_fields,
        "evidence_id": make_evidence_id(
            "clause",
            {"clause_id": clause["clause_id"], "content_hash": sha256_domain("clause-content", clause)},
            version,
        ),
        "version_hash": version_hash(version),
    }


def _clause_full(clause: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    item = _clause_card(clause, version, [])
    item.update({
        "record": copy.deepcopy(clause),
        "passages": copy.deepcopy(clause.get("passages") or []),
        "source_passage": copy.deepcopy(clause.get("passage") or {}),
    })
    return item


def _candidate_from_entry(entry: dict[str, Any]) -> dict[str, Any]:
    passages_text = " ".join(
        str(p.get("raw_text") or "") for p in (entry.get("passages") or []) if isinstance(p, dict)
    )
    subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
    metadata = " ".join(str(x) for x in (
        entry.get("entry_id"), entry.get("work"),
        entry.get("section_id"), entry.get("section_title"), entry.get("domain"),
        entry.get("modality"),
    ) if x)
    haystack = _norm_text(" ".join([
        passages_text, entry.get("title") or "", _json_text(subjects), metadata,
    ]))
    claim_ids = {str(p.get("claim_id")) for p in (entry.get("passages") or []) if isinstance(p, dict) and p.get("claim_id")}
    return {
        "kind": "entry",
        "id": str(entry["entry_id"]),
        "record": entry,
        "title_text": _norm_text(entry.get("title") or ""),
        "subjects_text": _norm_text(subjects),
        "condition_text": _norm_text(_json_text(entry.get("chart_facts") or [])),
        "passages_text": _norm_text(passages_text),
        "metadata_text": _norm_text(metadata),
        "haystack": haystack,
        "fact_strings": [_norm_text(str(f.get("fact") or "")) for f in (entry.get("chart_facts") or []) if isinstance(f, dict)],
        "entry_id": str(entry["entry_id"]),
        "claim_ids": claim_ids,
        "assertion_ids": set(),
        "rule_ids": set(),
        "entry_ids": {str(entry["entry_id"])},
        "subject_stars": {_norm_text(s) for s in (subjects.get("stars") or [])},
        "subject_palaces": {_norm_text(p) for p in (subjects.get("palaces") or [])},
        "works": {str(entry.get("work"))} if entry.get("work") else set(),
        "domains": {str(entry.get("domain"))} if entry.get("domain") else set(),
        "review_status": entry.get("review_status"),
    }


def _candidate_from_claim(claim: dict[str, Any], kind: str, ctx: dict[str, Any]) -> dict[str, Any]:
    linked_entries = [
        ctx["entries_by_id"][eid] for eid in (claim.get("entry_ids") or []) if eid in ctx["entries_by_id"]
    ]
    linked_text = _json_text([
        {
            "title": e.get("title"),
            "subjects": e.get("subjects"),
            "domain": e.get("domain"),
            "work": e.get("work"),
            "section_id": e.get("section_id"),
        }
        for e in linked_entries
    ])
    metadata = " ".join(str(x) for x in (
        claim.get("claim_id"), claim.get("work"), claim.get("section_id"), claim.get("block_type"),
        claim.get("source_status"), claim.get("review_status"),
    ) if x)
    haystack = _norm_text(" ".join([claim.get("raw_text") or "", linked_text, metadata]))
    stars: set[str] = set()
    palaces: set[str] = set()
    works = {str(claim.get("work"))} if claim.get("work") else set()
    domains: set[str] = set()
    claim_ids_by_entry: dict[str, set[str]] = {}
    for entry in linked_entries:
        subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
        stars.update(_norm_text(s) for s in (subjects.get("stars") or []))
        palaces.update(_norm_text(p) for p in (subjects.get("palaces") or []))
        if entry.get("work"):
            works.add(str(entry["work"]))
        if entry.get("domain"):
            domains.add(str(entry["domain"]))
        for p in entry.get("passages") or []:
            if isinstance(p, dict) and p.get("claim_id"):
                claim_ids_by_entry.setdefault(entry["entry_id"], set()).add(str(p["claim_id"]))
    return {
        "kind": kind,
        "id": str(claim["claim_id"]),
        "record": claim,
        "title_text": "",
        "subjects_text": _norm_text(linked_text),
        "condition_text": "",
        "passages_text": _norm_text(claim.get("raw_text") or ""),
        "metadata_text": _norm_text(metadata),
        "haystack": haystack,
        "fact_strings": [],
        "entry_id": None,
        "claim_id": str(claim["claim_id"]),
        "claim_ids": {str(claim["claim_id"])} | {
            cid for eid in (claim.get("entry_ids") or []) for cid in claim_ids_by_entry.get(eid, set())
        },
        "assertion_ids": set(),
        "rule_ids": set(),
        "entry_ids": {str(eid) for eid in (claim.get("entry_ids") or [])},
        "subject_stars": stars,
        "subject_palaces": palaces,
        "works": works,
        "domains": domains,
        "review_status": claim.get("review_status"),
    }


def _candidate_from_assertion(assertion: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    entry = ctx["entries_by_id"].get(str(assertion.get("entry_id")))
    subjects = assertion.get("subjects") if isinstance(assertion.get("subjects"), dict) else {}
    if not subjects and entry:
        subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
    passages_text = " ".join(
        str(p.get("raw_text") or "") for p in (assertion.get("passages") or []) if isinstance(p, dict)
    )
    condition_text = _json_text({
        "layer_scope": assertion.get("layer_scope"),
        "conditions": assertion.get("conditions"),
        "outcome": assertion.get("outcome"),
        "quote": assertion.get("quote"),
    })
    metadata = " ".join(str(x) for x in (
        assertion.get("assertion_id"), assertion.get("entry_id"), assertion.get("entry_title"),
        assertion.get("entry_domain"), assertion.get("work"), assertion.get("section_id"),
        assertion.get("section_title"), assertion.get("modality"), assertion.get("review_status"),
    ) if x)
    haystack = _norm_text(" ".join([
        condition_text, passages_text, assertion.get("quote") or "", _json_text(subjects), metadata,
    ]))
    facts = [
        _norm_text(str(p.get("fact") or ""))
        for p in collect_predicates(assertion.get("conditions"))
        if isinstance(p, dict)
    ]
    linked_entry_ids = {str(assertion.get("entry_id"))} if assertion.get("entry_id") else set()
    works = {str(assertion.get("work"))} if assertion.get("work") else set()
    domains = {str(assertion.get("entry_domain"))} if assertion.get("entry_domain") else set()
    if entry:
        if entry.get("work"):
            works.add(str(entry["work"]))
        if entry.get("domain"):
            domains.add(str(entry["domain"]))
    return {
        "kind": "assertion",
        "id": str(assertion["assertion_id"]),
        "record": assertion,
        "title_text": _norm_text(assertion.get("entry_title") or ""),
        "subjects_text": _norm_text(subjects),
        "condition_text": _norm_text(condition_text),
        "passages_text": _norm_text(passages_text),
        "metadata_text": _norm_text(metadata),
        "haystack": haystack,
        "fact_strings": facts,
        "entry_id": str(assertion.get("entry_id")) if assertion.get("entry_id") else None,
        "claim_ids": {str(c) for c in (assertion.get("claim_ids") or []) if c},
        "assertion_ids": {str(assertion["assertion_id"])},
        "rule_ids": set(),
        "entry_ids": linked_entry_ids,
        "subject_stars": {_norm_text(s) for s in (subjects.get("stars") or [])},
        "subject_palaces": {_norm_text(p) for p in (subjects.get("palaces") or [])},
        "works": works,
        "domains": domains,
        "review_status": assertion.get("review_status"),
    }


def _candidate_from_rule(rule: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    facts = [
        _norm_text(str(p.get("fact") or ""))
        for p in collect_predicates(rule.get("condition"))
        if isinstance(p, dict)
    ]
    condition_text = _json_text({
        "layer_scope": rule.get("layer_scope"),
        "condition": rule.get("condition"),
        "conclusion": rule.get("conclusion"),
        "description": rule.get("description"),
        "source": rule.get("source"),
    })
    metadata = " ".join(str(x) for x in (
        rule.get("rule_id"), rule.get("topic"), rule.get("rule_kind"), rule.get("modality"),
        rule.get("review_status"), _json_text(rule.get("reasoning_moves") or []),
    ) if x)
    haystack = _norm_text(" ".join([condition_text, rule.get("description") or "", metadata]))
    entry_ids: set[str] = set()
    assertion_ids: set[str] = set()
    claim_ids: set[str] = set()
    works: set[str] = set()
    domains: set[str] = set()
    subject_stars: set[str] = set()
    subject_palaces: set[str] = set()
    for ref in rule.get("knowledge_refs") or []:
        if not isinstance(ref, dict):
            continue
        if ref.get("entry_id"):
            entry_ids.add(str(ref["entry_id"]))
            e = ctx["entries_by_id"].get(str(ref["entry_id"]))
            if e:
                if e.get("work"):
                    works.add(str(e["work"]))
                if e.get("domain"):
                    domains.add(str(e["domain"]))
                subj = e.get("subjects") if isinstance(e.get("subjects"), dict) else {}
                subject_stars.update(_norm_text(s) for s in (subj.get("stars") or []))
                subject_palaces.update(_norm_text(p) for p in (subj.get("palaces") or []))
        if ref.get("assertion_id"):
            assertion_ids.add(str(ref["assertion_id"]))
            a = ctx["assertions_by_id"].get(str(ref["assertion_id"]))
            if a:
                if a.get("work"):
                    works.add(str(a["work"]))
                if a.get("entry_domain"):
                    domains.add(str(a["entry_domain"]))
                subj = a.get("subjects") if isinstance(a.get("subjects"), dict) else {}
                subject_stars.update(_norm_text(s) for s in (subj.get("stars") or []))
                subject_palaces.update(_norm_text(p) for p in (subj.get("palaces") or []))
        for cid in ref.get("claim_ids") or []:
            claim_ids.add(str(cid))
    for src in rule.get("source") or []:
        if isinstance(src, dict) and src.get("work"):
            works.add(str(src["work"]))
    return {
        "kind": "rule",
        "id": str(rule["rule_id"]),
        "record": rule,
        "title_text": _norm_text(rule.get("description") or ""),
        "subjects_text": "",
        "condition_text": _norm_text(condition_text),
        "passages_text": "",
        "metadata_text": _norm_text(metadata),
        "haystack": haystack,
        "fact_strings": facts,
        "entry_id": None,
        "claim_ids": claim_ids,
        "assertion_ids": assertion_ids,
        "rule_ids": {str(rule["rule_id"])},
        "entry_ids": entry_ids,
        "subject_stars": subject_stars,
        "subject_palaces": subject_palaces,
        "works": works,
        "domains": domains,
        "disambiguation": get_rule_disambiguation(rule),
        "review_status": rule.get("review_status"),
    }


def _candidate_from_clause(clause: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    subjects = clause.get("subject") if isinstance(clause.get("subject"), dict) else {}
    # Clause search is anchored to the decomposed quote/condition, not the full
    # parent claim paragraph (which can mention unrelated stars in other sentences).
    passages_text = str(clause.get("quote") or "")
    condition_text = _json_text({
        "condition_text": clause.get("condition_text"),
        "condition_expr": clause.get("condition_expr"),
        "outcome_text": clause.get("outcome_text"),
        "caveats": clause.get("caveats"),
        "modality": clause.get("modality"),
        "polarity": clause.get("polarity"),
    })
    metadata = " ".join(str(x) for x in (
        clause.get("clause_id"), clause.get("work"), clause.get("section_id"),
        clause.get("section_title"), clause.get("claim_id"),
        clause.get("review_status"), clause.get("notes"),
        _json_text(clause.get("outcome_tags") or []),
        _json_text(clause.get("assertion_ids") or []),
        _json_text(clause.get("rule_ids") or []),
        _json_text(clause.get("semantic_review") or {}),
    ) if x)
    haystack = _norm_text(" ".join([
        clause.get("quote") or "", condition_text, passages_text,
        clause.get("section_title") or "", _json_text(subjects), metadata,
    ]))
    facts = [
        _norm_text(str(p.get("fact") or ""))
        for p in collect_predicates(clause.get("condition_expr"))
        if isinstance(p, dict)
    ]
    layer_scope = [str(x) for x in (subjects.get("layer_scope") or [])]
    return {
        "kind": "clause",
        "id": str(clause["clause_id"]),
        "record": clause,
        "title_text": _norm_text(str(clause.get("section_title") or "") + " " + str(clause.get("quote") or "")),
        "subjects_text": _norm_text(subjects),
        "condition_text": _norm_text(condition_text),
        "passages_text": _norm_text(passages_text or (clause.get("quote") or "")),
        "metadata_text": _norm_text(metadata),
        "haystack": haystack,
        "fact_strings": facts,
        "entry_id": None,
        "claim_ids": {str(clause.get("claim_id"))} if clause.get("claim_id") else set(),
        "assertion_ids": {str(x) for x in (clause.get("assertion_ids") or [])},
        "rule_ids": {str(x) for x in (clause.get("rule_ids") or [])},
        "clause_ids": {str(clause["clause_id"])},
        "entry_ids": set(),
        "sections": {str(clause.get("section_id"))} if clause.get("section_id") else set(),
        "subject_stars": {_norm_text(s) for s in (subjects.get("stars") or [])},
        "subject_palaces": {_norm_text(p) for p in (subjects.get("palaces") or [])},
        "subject_sihua": {_norm_text(s) for s in (subjects.get("sihua") or [])},
        "layer_scope": layer_scope,
        "works": {str(clause.get("work"))} if clause.get("work") else set(),
        "domains": set(),
        "review_status": clause.get("review_status"),
    }


def _normalize_kind(raw: Any) -> str:
    if raw is None:
        return "entry"
    if not isinstance(raw, str) or not raw.strip():
        raise ToolError("invalid_input", "kind must be one of entry/claim/passage/assertion/rule/clause")
    val = raw.strip().lower()
    aliases = {
        "entry": "entry", "entries": "entry",
        "claim": "claim", "claims": "claim",
        "passage": "passage", "passages": "passage",
        "assertion": "assertion", "assertions": "assertion",
        "rule": "rule", "rules": "rule",
        "clause": "clause", "clauses": "clause",
    }
    if val not in aliases:
        raise ToolError(
            "invalid_input",
            f"kind must be one of entry/claim/passage/assertion/rule/clause: {raw!r}",
        )
    return aliases[val]


SIMPLIFIED_TERM_MAP = str.maketrans({
    "宫": "宮", "禄": "祿", "权": "權", "马": "馬", "钺": "鉞",
    "财": "財", "业": "業", "迁": "遷", "阴": "陰", "阳": "陽",
    "机": "機", "杀": "殺", "门": "門", "贪": "貪", "辅": "輔",
    "贞": "貞", "军": "軍", "铃": "鈴", "罗": "羅", "盘": "盤",
    "层": "層", "时": "時", "间": "間", "与": "與", "为": "為",
    "无": "無", "实": "實", "际": "際", "变": "變", "动": "動",
    "学": "學", "习": "習", "证": "證", "书": "書", "资": "資",
    "压": "壓", "关": "關", "数": "數", "术": "術", "隐": "隱",
    "论": "論", "庙": "廟", "贵": "貴", "贱": "賤", "显": "顯",
    "应": "應", "运": "運", "岁": "歲", "叠": "疊", "冲": "沖",
    "会": "會", "照": "照", "缘": "緣", "华": "華", "盖": "蓋",
})
QUERY_TERM_ALIASES = {
    "命盘": "命宮",
    "命盤": "命宮",
    "星盘": "命宮",
    "星盤": "命宮",
}


def _canonical_query_term(term: str) -> str:
    term = term.translate(SIMPLIFIED_TERM_MAP)
    return QUERY_TERM_ALIASES.get(term, term)


def _query_terms(query: str | None) -> tuple[str, list[str]]:
    if query is None:
        return "", []
    if not isinstance(query, str):
        raise ToolError("invalid_input", "query must be a string")
    if len(query) > QUERY_MAX_CHARS:
        raise ToolError(
            "query_too_long",
            f"query must be at most {QUERY_MAX_CHARS} characters",
            details={"length": len(query), "max": QUERY_MAX_CHARS},
        )
    norm = _norm_text(query).strip()
    if not norm:
        return "", []
    terms = [_canonical_query_term(t) for t in re.split(r"\s+", norm) if t]
    return norm, terms


def _encode_cursor(offset: int, query_hash_value: str, vhash: str) -> str:
    payload = {
        "v": 1,
        "offset": offset,
        "query_hash": query_hash_value,
        "version_hash": vhash,
    }
    raw = canonical_json(payload).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: Any, expected_qhash: str, expected_vhash: str) -> int:
    if not isinstance(cursor, str) or not cursor.strip():
        raise ToolError("invalid_cursor", "cursor must be a non-empty string")
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ToolError("invalid_cursor", f"cursor is not valid: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ToolError("invalid_cursor", "unsupported cursor format")
    offset = payload.get("offset")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ToolError("invalid_cursor", "cursor offset is invalid")
    if payload.get("query_hash") != expected_qhash:
        raise ToolError("invalid_cursor", "cursor does not match this query")
    if payload.get("version_hash") != expected_vhash:
        raise ToolError("invalid_cursor", "cursor version mismatch; restart the search")
    return offset


def _score_query_terms(candidate: dict[str, Any], terms: list[str]) -> tuple[int, list[str]]:
    score = 0
    matched: set[str] = set()
    for term in terms:
        if term == _norm_text(candidate["id"]):
            score += 100
            matched.add("id")
        if term in candidate["title_text"]:
            score += 60
            matched.add("title")
        if term in candidate["subjects_text"]:
            score += 45
            matched.add("subjects")
        if term in candidate["condition_text"]:
            score += 35
            matched.add("condition")
        if term in candidate["passages_text"]:
            score += 25
            matched.add("passage")
        if term in candidate["metadata_text"]:
            score += 10
            matched.add("metadata")
    return score, sorted(matched)


def _match_fields(
    candidate: dict[str, Any], terms: list[str], *, partial: bool = False
) -> tuple[bool, int, list[str], list[str]]:
    if not terms:
        return True, 0, [], []
    haystack = candidate["haystack"]
    matched_terms = [term for term in terms if term in haystack]
    if partial:
        if not matched_terms:
            return False, 0, [], []
    elif len(matched_terms) != len(terms):
        return False, 0, [], []
    score, matched = _score_query_terms(candidate, matched_terms)
    return True, score, matched, matched_terms


def _knowledge_chart_from_request(req: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, str | None]:
    if "chart" not in req and "chart_file" not in req:
        return None, None, None
    if "chart" in req and "chart_file" in req:
        raise ToolError("invalid_input", "provide only one of chart or chart_file")
    if "chart_file" in req:
        path_val = _require_str(req, "chart_file")
        path = require_absolute_chart_file(path_val)
        if not path.exists():
            raise ToolError("invalid_input", f"chart_file not found: {path_val}")
        try:
            chart = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"invalid chart_file JSON: {exc}") from exc
    else:
        chart = req["chart"]
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
    raw_layer = req.get("chart_layer", req.get("layer", "natal"))
    if not isinstance(raw_layer, str) or raw_layer not in ALLOWED_LAYERS:
        raise ToolError(
            "invalid_input",
            f"invalid chart_layer: {raw_layer!r}",
            details={"allowed_layers": sorted(ALLOWED_LAYERS)},
        )
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    if raw_layer != "natal" and not isinstance(layers.get(raw_layer), dict):
        available = ["natal"] + sorted(str(k) for k in layers if isinstance(layers.get(k), dict))
        raise ToolError(
            "layer_unavailable",
            f"layer not available in chart: {raw_layer}",
            details={"layer": raw_layer, "available_layers": available},
        )
    return chart, raw_layer, sha256_domain("chart", chart)


CONDITION_SEMANTIC_CAVEAT = (
    "Structural condition evaluation only: it does not verify the rule's textual "
    "star/subject, gender applicability, layer scope or semantic support; review "
    "the source rule text and subject before citing."
)


def _condition_match_hint(
    record: dict[str, Any],
    kind: str,
    chart: dict[str, Any],
    layer: str,
    palace: str | None,
) -> dict[str, Any]:
    if kind == "clause":
        condition = record.get("condition_expr")
        subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
        layer_scope = [str(x) for x in (subject.get("layer_scope") or [])]
    else:
        condition = record.get("conditions") if kind == "assertion" else record.get("condition")
        layer_scope = [str(x) for x in (record.get("layer_scope") or [])]
    layer_in_scope = (layer in layer_scope) if layer_scope else True
    base: dict[str, Any] = {
        "layer": layer,
        "layer_scope": layer_scope,
        "layer_in_scope": layer_in_scope,
        "semantic_review_required": True,
        "semantic_caveat": CONDITION_SEMANTIC_CAVEAT,
    }
    if kind == "rule":
        dis = get_rule_disambiguation(record)
        base["rule_ambiguity"] = {
            "ambiguity_level": dis.get("ambiguity_level", "none"),
            "ambiguous": bool(dis.get("ambiguous", False)),
            "specificity": dis.get("specificity"),
            "requires_explicit_source_review": bool(dis.get("requires_explicit_source_review", False)),
        }
    if kind == "clause" and condition is None:
        return {
            **base,
            "status": "not_evaluable",
            "matched": None,
            "reason": "clause has no executable condition_expr; use condition_text and quote for semantic review",
        }
    if not layer_in_scope:
        return {
            **base,
            "status": "out_of_layer_scope",
            "matched": None,
            "reason": f"layer {layer!r} not in layer_scope {layer_scope}",
        }
    try:
        condition_json = json.dumps(condition, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        condition_json = str(condition)
    placeholder_used = "{palace}" in condition_json
    if placeholder_used and palace is None:
        return {
            **base,
            "status": "requires_palace",
            "matched": None,
            "placeholder_present": True,
            "reason": "condition uses {palace}; pass palace for condition-aware hint",
        }
    try:
        effective = assertions_mod._substitute_condition(condition, palace) if placeholder_used else copy.deepcopy(condition)
        truth, evidence = inference_engine._evaluate_condition(
            effective, chart, layer, get_fact_providers()
        )
        status = inference_engine._status_from_truth(truth)
        compact: list[dict[str, Any]] = []
        for item in (evidence or [])[:8]:
            if not isinstance(item, dict):
                continue
            rec = {
                k: item.get(k)
                for k in ("fact", "op", "expected", "actual", "status") if k in item
            }
            if item.get("borrowed_from"):
                rec["borrowed_from"] = item.get("borrowed_from")
            compact.append(rec)
        return {
            **base,
            "status": status,
            "matched": truth,
            "placeholder_present": placeholder_used,
            "palace_used": palace if placeholder_used else None,
            "evidence_count": len(evidence or []),
            "evidence": compact,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            **base,
            "status": "unknown",
            "matched": None,
            "placeholder_present": placeholder_used,
            "reason": f"condition evaluation unavailable: {type(exc).__name__}: {exc}",
        }


PATTERN_ALIASES = {
    "石中隱玉": {
        "display_name": "石中隱玉",
        "stars": ["巨門"],
        "branches": ["子", "午"],
        "expanded_terms": ["巨門", "子午"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": (
            "「石中隱玉」是傳統格名，常見說法指巨門居子午宮（或身命居子午逢巨門），"
            "並須合看三方四正、科權祿與煞忌。知識庫未必已拆出獨立條文；以下以巨門＋子午"
            "作條件檢索提示，不是固定富貴或吉凶斷語。"
        ),
    },
    "紫府朝垣": {
        "display_name": "紫府朝垣",
        "stars": ["紫微", "天府"],
        "branches": [],
        "expanded_terms": ["紫微", "天府"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指紫微、天府相會或朝拱；須合看宮位、廟陷、輔佐與四化，不作單一富貴斷語。",
    },
    "府相朝垣": {
        "display_name": "府相朝垣",
        "stars": ["天府", "天相"],
        "branches": [],
        "expanded_terms": ["天府", "天相"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指天府、天相朝會；須合看命宮、三方四正與四化，不作單一吉凶斷語。",
    },
    "日月並明": {
        "display_name": "日月並明",
        "stars": ["太陽", "太陰"],
        "branches": ["卯", "酉"],
        "expanded_terms": ["太陽", "太陰"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指太陽、太陰皆得位或並明；須合看廟陷、日夜生與對宮，不作必然貴顯論。",
    },
    "機月同梁": {
        "display_name": "機月同梁",
        "stars": ["天機", "太陰", "天同", "天梁"],
        "branches": [],
        "expanded_terms": ["天機", "太陰", "天同", "天梁"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指天機、太陰、天同、天梁會照；須合看宮位結構与四化，不作職業或命運定論。",
    },
    "火貪格": {
        "display_name": "火貪格",
        "stars": ["火星", "貪狼"],
        "branches": [],
        "expanded_terms": ["火星", "貪狼"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指火星與貪狼同度或會照；須合看廟陷、四化與反證，不作突然暴發的固定預測。",
    },
    "鈴貪格": {
        "display_name": "鈴貪格",
        "stars": ["鈴星", "貪狼"],
        "branches": [],
        "expanded_terms": ["鈴星", "貪狼"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統格名常指鈴星與貪狼同度或會照；須合看廟陷、四化與反證，不作固定吉凶或應期承諾。",
    },
    "殺破狼": {
        "display_name": "殺破狼",
        "stars": ["七殺", "破軍", "貪狼"],
        "branches": [],
        "expanded_terms": ["七殺", "破軍", "貪狼"],
        "suggested_kinds": ["rule", "assertion", "entry"],
        "explanation": "傳統術語指七殺、破軍、貪狼會照的變動型結構；須合看宮位、廟陷、四化與反證，不作必然動盪論。",
    },
}
PATTERN_ALIAS_KEYS_NORM = {_norm_text(k): k for k in PATTERN_ALIASES}


def _find_pattern_alias(query_text: str, terms: list[str]) -> tuple[str, dict[str, Any]] | None:
    for norm_key, key in PATTERN_ALIAS_KEYS_NORM.items():
        if query_text == norm_key or norm_key in terms:
            return key, PATTERN_ALIASES[key]
    return None

COMPACT_CARD_KEYS = {
    "entry": [
        "kind", "id", "entry_id", "work", "section_id", "section_title", "domain",
        "title", "subjects", "modality", "review_status", "status_label", "excerpt",
        "relevant_passages", "citations", "evidence_id", "matched_fields", "matched_terms",
        "matched_term_count", "condition_match",
    ],
    "claim": [
        "kind", "id", "claim_id", "entry_ids", "work", "section_id", "raw_text",
        "review_status", "citations", "evidence_id", "matched_fields", "matched_terms",
    ],
    "passage": [
        "kind", "id", "claim_id", "entry_ids", "work", "section_id", "raw_text",
        "review_status", "citations", "evidence_id", "matched_fields", "matched_terms",
    ],
    "assertion": [
        "kind", "id", "assertion_id", "entry_id", "entry_title", "work", "section_id",
        "layer_scope", "conditions", "outcome", "modality", "review_status", "status_label",
        "quote", "quote_truncated", "subjects", "citations", "source_anchor", "evidence_id",
        "matched_fields", "matched_terms", "matched_term_count", "condition_match",
    ],
    "rule": [
        "kind", "id", "rule_id", "description", "topic", "rule_kind", "layer_scope",
        "reasoning_moves", "modality", "condition", "conclusion", "source", "disambiguation",
        "review_status", "status_label", "citations", "evidence_id", "matched_fields",
        "matched_terms", "matched_term_count", "condition_match",
    ],
    "clause": [
        "kind", "id", "clause_id", "work", "section_id", "section_title", "claim_id",
        "quote", "subject", "condition_text", "outcome_text", "outcome_tags", "modality",
        "polarity", "review_status", "status_label", "citations", "source_anchor",
        "evidence_id", "matched_fields", "matched_terms", "matched_term_count",
        "condition_match",
    ],
}


def _compact_knowledge_card(card: dict[str, Any]) -> dict[str, Any]:
    keys = COMPACT_CARD_KEYS.get(str(card.get("kind") or ""), [])
    return {k: copy.deepcopy(card[k]) for k in keys if k in card}


def _project_knowledge_card(card: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    return {k: copy.deepcopy(card[k]) for k in fields if k in card}


KNOWLEDGE_SEARCH_ALLOWED = {
    "kind", "query", "q", "palace", "star", "sihua", "relation", "domain", "work",
    "section_id", "entry_id", "claim_id", "assertion_id", "rule_id", "clause_id",
    "condition_field", "fact", "layer", "layer_scope", "modality", "polarity",
    "review_status", "ambiguity", "limit", "cursor", "max_bytes", "chart", "chart_file",
    "chart_layer", "allow_partial", "min_matched_terms", "compact", "fields",
}


def _record_layer_scope(record: dict[str, Any], kind: str) -> list[str]:
    if kind == "clause":
        subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
        return [str(x) for x in (subject.get("layer_scope") or [])]
    raw = record.get("layer_scope")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def _parse_section_id_filter(raw: Any) -> str | None:
    if raw is None:
        return None
    val = _require_str({"section_id": raw}, "section_id")
    valid_sections = {
        str(node.get("section_id"))
        for work_doc in entries_mod.load_section_works().values()
        for node in (work_doc.get("nodes") or [])
        if isinstance(node, dict) and node.get("section_id")
    }
    if val not in valid_sections:
        raise ToolError("invalid_input", f"invalid section_id filter: {val!r}")
    return val


def tool_knowledge_search(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, KNOWLEDGE_SEARCH_ALLOWED)
    if "query" in req and "q" in req:
        raise ToolError("invalid_input", "provide only one of query or q")
    if "condition_field" in req and "fact" in req:
        raise ToolError("invalid_input", "provide only one of condition_field or fact")
    if "layer" in req and "layer_scope" in req:
        raise ToolError("invalid_input", "provide only one of layer or layer_scope")
    kind = _normalize_kind(req.get("kind"))
    query_text, terms = _query_terms(req.get("query", req.get("q")))
    allow_partial = req.get("allow_partial", True)
    if not isinstance(allow_partial, bool):
        raise ToolError("invalid_input", "allow_partial must be a boolean")
    min_matched_terms = req.get("min_matched_terms")
    if min_matched_terms is not None:
        if isinstance(min_matched_terms, bool) or not isinstance(min_matched_terms, int):
            raise ToolError("invalid_input", "min_matched_terms must be an integer")
        if not terms:
            raise ToolError("invalid_input", "min_matched_terms requires a non-empty query")
        if min_matched_terms < 1 or min_matched_terms > len(terms):
            raise ToolError(
                "invalid_input",
                f"min_matched_terms must be between 1 and the number of query terms ({len(terms)})",
                details={"query_term_count": len(terms), "min_matched_terms": min_matched_terms},
            )
    effective_min_terms = int(min_matched_terms) if min_matched_terms is not None else 1
    limit = _optional_int(req, "limit", SEARCH_DEFAULT_LIMIT)
    assert limit is not None
    if limit < 1 or limit > SEARCH_MAX_LIMIT:
        raise ToolError(
            "invalid_input",
            f"limit must be between 1 and {SEARCH_MAX_LIMIT}",
            details={"limit": limit, "max": SEARCH_MAX_LIMIT},
        )
    max_bytes = _parse_max_bytes(req, SEARCH_DEFAULT_BYTES)
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    fields_raw = req.get("fields")
    fields_list: list[str] | None = None
    if fields_raw is not None:
        if not isinstance(fields_raw, list) or not fields_raw:
            raise ToolError("invalid_input", "fields must be a non-empty list of field names")
        seen_fields: list[str] = []
        for item in fields_raw:
            if not isinstance(item, str) or not item.strip():
                raise ToolError("invalid_input", "fields entries must be non-empty strings")
            key = item.strip()
            if key not in seen_fields:
                seen_fields.append(key)
        if len(seen_fields) > 50:
            raise ToolError("invalid_input", "fields supports at most 50 field names")
        fields_list = seen_fields
    card_mode = "fields" if fields_list is not None else ("compact" if compact else "full")
    if req.get("palace") is not None:
        palace = _require_str(req, "palace")
        if palace not in entries_mod.CANONICAL_PALACES:
            raise ToolError("invalid_input", f"invalid palace filter: {palace!r}")
    else:
        palace = None
    if req.get("star") is not None:
        star = _require_str(req, "star")
        if star not in entries_mod.canonical_star_names():
            raise ToolError("invalid_input", f"invalid star filter: {star!r}")
    else:
        star = None
    if req.get("domain") is not None:
        domain = _require_str(req, "domain")
        if domain not in entries_mod.ALLOWED_DOMAINS:
            raise ToolError("invalid_input", f"invalid domain filter: {domain!r}")
    else:
        domain = None
    if req.get("work") is not None:
        work = _require_str(req, "work")
        if work not in entries_mod.allowed_works():
            raise ToolError("invalid_input", f"invalid work filter: {work!r}")
    else:
        work = None
    section_id = _parse_section_id_filter(req.get("section_id"))
    clause_id = _require_str(req, "clause_id") if req.get("clause_id") is not None else None
    modality = None
    if req.get("modality") is not None:
        modality = _require_str(req, "modality")
        if modality not in ALLOWED_MODALITIES:
            raise ToolError("invalid_input", f"invalid modality filter: {modality!r}")
    polarity = None
    if req.get("polarity") is not None:
        polarity = _require_str(req, "polarity")
        if polarity not in clauses_mod.ALLOWED_POLARITIES:
            raise ToolError("invalid_input", f"invalid polarity filter: {polarity!r}")
    sihua = None
    if req.get("sihua") is not None:
        raw_sihua = _require_str(req, "sihua")
        sihua = SICHUA_ALIASES.get(raw_sihua) or SICHUA_ALIASES.get(raw_sihua.lower())
        if sihua is None:
            raise ToolError("invalid_input", f"invalid sihua filter: {raw_sihua!r}")
    relation = None
    if req.get("relation") is not None:
        raw_relation = _require_str(req, "relation")
        relation = RELATION_ALIASES.get(raw_relation) or RELATION_ALIASES.get(raw_relation.lower())
        if relation is None:
            raise ToolError("invalid_input", f"invalid relation filter: {raw_relation!r}")
    condition_field = None
    raw_condition = req.get("condition_field", req.get("fact"))
    if raw_condition is not None:
        condition_field = _norm_text(_require_str(req, "condition_field" if "condition_field" in req else "fact"))
        if kind not in {"assertion", "rule", "clause"}:
            raise ToolError("invalid_input", "condition_field filter applies to kind=assertion, rule or clause")
    layer_filter = req.get("layer", req.get("layer_scope"))
    if layer_filter is not None:
        if not isinstance(layer_filter, str) or layer_filter not in ALLOWED_LAYER_SCOPES:
            raise ToolError("invalid_input", f"invalid layer filter: {layer_filter!r}")
        if kind not in {"assertion", "rule", "clause"}:
            raise ToolError("invalid_input", "layer filter applies to kind=assertion, rule or clause")
    ambiguity_filter = None
    if req.get("ambiguity") is not None:
        if not isinstance(req.get("ambiguity"), str) or req.get("ambiguity") not in AMBIGUITY_LEVELS:
            raise ToolError(
                "invalid_input",
                f"invalid ambiguity filter: {req.get('ambiguity')!r}",
                details={"allowed_ambiguity": list(AMBIGUITY_LEVELS)},
            )
        if kind != "rule":
            raise ToolError("invalid_input", "ambiguity filter applies to kind=rule")
        ambiguity_filter = str(req.get("ambiguity"))
    review_status = None
    if req.get("review_status") is not None:
        review_status = _require_str(req, "review_status")
    entry_id = _require_str(req, "entry_id") if req.get("entry_id") is not None else None
    claim_id = _require_str(req, "claim_id") if req.get("claim_id") is not None else None
    assertion_id = _require_str(req, "assertion_id") if req.get("assertion_id") is not None else None
    rule_id = _require_str(req, "rule_id") if req.get("rule_id") is not None else None
    chart_obj, chart_layer, chart_hash = _knowledge_chart_from_request(req)

    ctx = _knowledge_context()
    if kind == "entry":
        candidates = [_candidate_from_entry(e) for e in ctx["entries"]]
    elif kind in {"claim", "passage"}:
        candidates = [_candidate_from_claim(c, kind, ctx) for c in ctx["claims"]]
    elif kind == "assertion":
        candidates = [_candidate_from_assertion(a, ctx) for a in ctx["assertions"]]
    elif kind == "clause":
        candidates = [_candidate_from_clause(c, ctx) for c in ctx["clauses"]]
    else:
        candidates = [_candidate_from_rule(r, ctx) for r in ctx["rules"]]

    palace_norm = _norm_text(palace) if palace else None
    star_norm = _norm_text(star) if star else None
    sihua_norm = _norm_text(sihua) if sihua else None
    relation_terms = [_norm_text(x) for x in RELATION_TERMS[relation]] if relation else []
    layer_cmp = str(layer_filter) if layer_filter else None

    layer_filter_coverage: dict[str, Any] | None = None
    if layer_cmp is not None and kind in {"assertion", "rule", "clause"}:
        source_records = {
            "assertion": ctx["assertions"], "rule": ctx["rules"], "clause": ctx["clauses"],
        }[kind]
        matching_layer = sum(
            1 for rec in source_records
            if layer_cmp in _record_layer_scope(rec, kind)
        )
        layer_filter_coverage = {
            "layer": layer_cmp,
            "active_records_with_layer": matching_layer,
            "active_records_total": len(source_records),
            "coverage_ratio": round(matching_layer / len(source_records), 4) if source_records else 0.0,
        }
        if matching_layer == 0:
            layer_filter_coverage["note"] = (
                "No active source records declare this layer; absence is a knowledge-source "
                "coverage gap, not evidence that the layer has no effect. Derive layer facts "
                "with chart.state/chart.transform/chart.diff."
            )

    def _run_filter(
        partial: bool, active_terms: list[str] | None = None
    ) -> list[tuple[int, str, dict[str, Any], list[str], list[str]]]:
        out: list[tuple[int, str, dict[str, Any], list[str], list[str]]] = []
        match_terms = terms if active_terms is None else active_terms
        for cand in candidates:
            record = cand["record"]
            matched_fields: set[str] = set()
            if entry_id is not None:
                if kind == "entry":
                    if cand["entry_id"] != entry_id:
                        continue
                elif entry_id not in cand["entry_ids"]:
                    continue
                matched_fields.add("entry_id")
            if claim_id is not None:
                if claim_id not in cand["claim_ids"]:
                    continue
                matched_fields.add("claim_id")
            if assertion_id is not None:
                if assertion_id not in cand["assertion_ids"]:
                    continue
                matched_fields.add("assertion_id")
            if rule_id is not None:
                if rule_id not in cand["rule_ids"]:
                    continue
                matched_fields.add("rule_id")
            if clause_id is not None:
                if clause_id not in (cand.get("clause_ids") or set()):
                    continue
                matched_fields.add("clause_id")
            if domain is not None and domain not in cand["domains"]:
                continue
            if work is not None and work not in cand["works"]:
                continue
            if section_id is not None:
                cand_sections = cand.get("sections") or set()
                if section_id not in cand_sections:
                    continue
                matched_fields.add("section_id")
            if modality is not None:
                if str(record.get("modality")) != modality:
                    continue
                matched_fields.add("modality")
            if polarity is not None:
                if str(record.get("polarity")) != polarity:
                    continue
                matched_fields.add("polarity")
            if review_status is not None and str(record.get("review_status")) != review_status:
                continue
            if ambiguity_filter is not None:
                rule_dis = cand.get("disambiguation") if isinstance(cand.get("disambiguation"), dict) else get_rule_disambiguation(record)
                if str(rule_dis.get("ambiguity_level")) != ambiguity_filter:
                    continue
                matched_fields.add("ambiguity")
            if palace_norm is not None:
                placeholder_condition = False
                if kind in {"assertion", "rule", "clause"}:
                    try:
                        if kind == "assertion":
                            condition_obj = record.get("conditions")
                        elif kind == "clause":
                            condition_obj = record.get("condition_expr")
                        else:
                            condition_obj = record.get("condition")
                        placeholder_condition = "{palace}" in json.dumps(condition_obj, ensure_ascii=False)
                    except Exception:  # noqa: BLE001
                        placeholder_condition = False
                if placeholder_condition or palace_norm in cand["subject_palaces"] or palace_norm in cand["haystack"]:
                    matched_fields.add("palace")
                else:
                    continue
            if star_norm is not None:
                if kind == "clause" and cand["subject_stars"]:
                    if star_norm in cand["subject_stars"]:
                        matched_fields.add("star")
                    else:
                        continue
                elif star_norm in cand["subject_stars"]:
                    matched_fields.add("star")
                elif star_norm in cand["haystack"]:
                    matched_fields.add("star_text")
                else:
                    continue
            if sihua_norm is not None:
                if sihua_norm in cand["haystack"]:
                    matched_fields.add("sihua")
                else:
                    continue
            if relation_terms:
                if any(term in cand["haystack"] for term in relation_terms):
                    matched_fields.add("relation")
                else:
                    continue
            if condition_field is not None:
                if not any(condition_field in fact for fact in cand["fact_strings"]):
                    continue
                matched_fields.add("condition_field")
            if layer_cmp is not None:
                layer_scope = _record_layer_scope(record, kind)
                if layer_cmp not in layer_scope:
                    continue
                matched_fields.add("layer")
            ok, score, query_fields, matched_terms = _match_fields(cand, match_terms, partial=partial)
            if not ok:
                continue
            if partial and len(matched_terms) < effective_min_terms:
                continue
            matched_fields.update(query_fields)
            if match_terms:
                matched_fields.add("text")
            if chart_obj is not None and kind in {"assertion", "rule", "clause"}:
                hint = _condition_match_hint(record, kind, chart_obj, str(chart_layer), palace)
                cand["condition_match"] = hint
                if hint.get("status") == "matched":
                    if kind == "rule":
                        level = str((cand.get("disambiguation") or {}).get("ambiguity_level") or "none")
                        score += {"none": 100, "low": 80, "medium": 40, "high": 15}.get(level, 60)
                    else:
                        score += 80
                    matched_fields.add("condition_match")
                elif hint.get("status") == "requires_palace":
                    score += 15
                elif hint.get("status") == "unknown":
                    score += 5
            out.append((score, cand["id"], cand, sorted(matched_fields), matched_terms))
        return out

    match_mode = "no_query" if not terms else "all_terms"
    filtered = _run_filter(False)
    strict_total = len(filtered)
    partial_fallback_suppressed = False
    if not filtered and len(terms) > 1:
        if allow_partial:
            filtered = _run_filter(True)
            match_mode = "any_terms_fallback"
        else:
            partial_fallback_suppressed = True
    alias_match = _find_pattern_alias(query_text, terms)
    pattern_alias: dict[str, Any] | None = None
    alias_terms: list[str] = []
    alias_used_partial = False
    if alias_match is not None:
        alias_key, alias_cfg = alias_match
        alias_terms = [_canonical_query_term(t) for t in alias_cfg.get("expanded_terms") or []]
        pattern_alias = {
            "name": alias_key,
            "display_name": alias_cfg.get("display_name", alias_key),
            "stars": list(alias_cfg.get("stars") or []),
            "branches": list(alias_cfg.get("branches") or []),
            "expanded_terms": list(alias_terms),
            "suggested_kinds": list(alias_cfg.get("suggested_kinds") or []),
            "explanation": alias_cfg.get("explanation"),
            "used_for_results": False,
            "suggested_queries": [
                {"kind": k, "query": " ".join(alias_terms), "limit": 5}
                for k in (alias_cfg.get("suggested_kinds") or [])
            ],
            "note": "Conventional shorthand expansion; it is a retrieval hint, not a fixed verdict or expert definition.",
        }
        if not filtered and alias_terms:
            filtered = _run_filter(False, active_terms=alias_terms)
            if filtered:
                match_mode = "pattern_alias_expansion"
                pattern_alias["used_for_results"] = True
                alias_star_norms = {_norm_text(x) for x in (alias_cfg.get("stars") or [])}
                alias_name_norm = _norm_text(alias_key)
                boosted = []
                for score, ident, cand, matched_fields, matched_terms in filtered:
                    bonus = 0
                    if alias_star_norms and (alias_star_norms & set(cand.get("subject_stars") or set())):
                        bonus += 150
                    if alias_name_norm in cand.get("haystack", ""):
                        bonus += 500
                    boosted.append((score + bonus, ident, cand, matched_fields, matched_terms))
                filtered = boosted
    if match_mode in {"any_terms_fallback"} or alias_used_partial:
        filtered.sort(key=lambda item: (-len(item[4]), -item[0], item[1]))
    else:
        filtered.sort(key=lambda item: (-item[0], item[1]))
    total = len(filtered)
    effective_terms = alias_terms if pattern_alias and pattern_alias.get("used_for_results") else terms

    filters_echo = {
        k: v for k, v in {
            "palace": palace, "star": star, "sihua": sihua, "relation": relation,
            "domain": domain, "work": work, "section_id": section_id,
            "entry_id": entry_id, "claim_id": claim_id,
            "assertion_id": assertion_id, "rule_id": rule_id, "clause_id": clause_id,
            "modality": modality, "polarity": polarity,
            "condition_field": condition_field, "layer": layer_cmp, "review_status": review_status,
            "ambiguity": ambiguity_filter,
        }.items() if v is not None
    }
    query_key = {
        "kind": kind,
        "query": query_text if query_text else None,
        "filters": filters_echo,
    }
    if not allow_partial:
        query_key["allow_partial"] = False
    if min_matched_terms is not None and effective_min_terms != 1:
        query_key["min_matched_terms"] = effective_min_terms
    if chart_obj is not None:
        query_key["chart_hash"] = chart_hash
        query_key["chart_layer"] = chart_layer
    if card_mode != "full":
        query_key["card_mode"] = card_mode
    if fields_list is not None:
        query_key["fields"] = fields_list
    qhash = sha256_domain("knowledge-query", query_key)
    vhash = version_hash(version)
    offset = 0
    if req.get("cursor") is not None:
        offset = _decode_cursor(req["cursor"], qhash, vhash)
        if offset > 0 and offset >= total:
            raise ToolError(
                "cursor_out_of_range",
                f"cursor offset {offset} is out of range for total {total}",
                details={"offset": offset, "total": total},
            )
    page_candidates = filtered[offset:offset + limit]

    def build_result(
        items_meta: list[tuple[int, str, dict[str, Any], list[str], list[str]]],
        offset_value: int,
    ) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for _score, _ident, cand, matched_fields, matched_terms in items_meta:
            if cand["kind"] == "entry":
                card = _entry_card(cand["record"], version, matched_fields, query_terms=effective_terms)
            elif cand["kind"] in {"claim", "passage"}:
                card = _claim_card(cand["record"], cand["kind"], version, matched_fields)
            elif cand["kind"] == "assertion":
                card = _assertion_card(cand["record"], version, matched_fields)
            elif cand["kind"] == "clause":
                card = _clause_card(cand["record"], version, matched_fields)
            else:
                card = _rule_card(cand["record"], version, matched_fields)
            if cand.get("condition_match") is not None:
                card["condition_match"] = copy.deepcopy(cand["condition_match"])
            if effective_terms:
                card["matched_terms"] = list(matched_terms)
                card["matched_term_count"] = len(matched_terms)
            if fields_list is not None:
                card = _project_knowledge_card(card, fields_list)
            elif compact:
                card = _compact_knowledge_card(card)
            items.append(card)
        returned = len(items)
        next_offset = offset_value + returned
        has_more = next_offset < total
        page_info: dict[str, Any] = {
            "limit": limit,
            "returned": returned,
            "offset": offset_value,
            "total": total,
            "remaining": max(0, total - next_offset),
            "truncated": bool(has_more),
            "truncated_by_bytes": False,
            "next_cursor": _encode_cursor(next_offset, qhash, vhash) if has_more else None,
            "max_bytes": max_bytes,
            "match_mode": match_mode,
            "query_terms": list(terms),
            "effective_query_terms": list(effective_terms),
            "partial_match": match_mode == "any_terms_fallback" or alias_used_partial,
            "strict_total": strict_total,
            "allow_partial": allow_partial,
            "card_mode": card_mode,
            "compact": bool(compact),
        }
        if fields_list is not None:
            page_info["fields"] = list(fields_list)
        if pattern_alias is not None:
            page_info["pattern_alias"] = copy.deepcopy(pattern_alias)
        if terms:
            page_info["min_matched_terms"] = effective_min_terms
            page_info["ranked_by"] = (
                "matched_term_count_desc_then_score_desc_then_id"
                if (match_mode == "any_terms_fallback" or alias_used_partial)
                else "score_desc_then_id"
            )
        if partial_fallback_suppressed:
            page_info["partial_fallback_suppressed"] = True
        if match_mode == "any_terms_fallback":
            page_info["fallback_reason"] = "strict_all_terms_returned_zero"
            page_info["partial_match_notice"] = (
                "Partial matches are weaker than strict all-term matches; refine with "
                "allow_partial=false, min_matched_terms, fewer/different terms or palace/star filters."
            )
        if layer_filter_coverage is not None:
            page_info["layer_filter_coverage"] = copy.deepcopy(layer_filter_coverage)
        zero_layer_coverage = (
            layer_filter_coverage is not None
            and layer_filter_coverage["active_records_with_layer"] == 0
        )
        if total == 0 and (terms or zero_layer_coverage):
            if terms:
                hint = "No candidate matched the query; try fewer/different terms or palace/star filters."
                if effective_min_terms > 1:
                    hint = (
                        f"No candidate matched at least {effective_min_terms} query terms; "
                        "lower min_matched_terms or use fewer/different terms."
                    )
                if partial_fallback_suppressed:
                    hint = (
                        "Strict all-term match returned zero and partial fallback was suppressed; "
                        "set allow_partial=true or use fewer/different terms."
                    )
            else:
                hint = "No active source records matched the selected filters."
            if zero_layer_coverage:
                hint += " Layer filter has zero active source records (knowledge coverage gap)."
            if pattern_alias is not None:
                hint += (
                    f" Pattern alias {pattern_alias['display_name']}: "
                    f"{pattern_alias.get('explanation')}"
                )
                suggested = pattern_alias.get("suggested_queries") or []
                if suggested:
                    first = suggested[0]
                    hint += (
                        f" Try kind={first['kind']} query={first['query']!r} "
                        f"or widen filters."
                    )
            page_info["no_results_hint"] = hint
        result_payload = {
            "kind": kind,
            "query": query_key,
            "items": items,
            "status_legend": {
                "draft": "Draft/curated source premise; not reviewed evidence and not verified truth.",
                "reviewed": "Reviewed computational reference; not verified truth and not prediction.",
                "quarantined": "Excluded from search/counts by default; direct get returns quarantined error.",
                "condition_match": "Optional structural chart/state condition hint (matched/unmatched/unknown/requires_palace/out_of_layer_scope/not_evaluable); matched is structural-only, not a semantic verdict — still review rule text, star/subject, gender applicability and layer scope.",
                "clause_policy": "Clause quote is exact source text; condition_text/outcome_text/notes/caveats are draft analytical fields that require semantic review; not verified truth or prediction.",
                "broad_ambiguity": "Rule items carry disambiguation metadata (none/low/medium/high). High-ambiguity broad rules use generic section/palace context; prefer refined/assertion/METHOD rules, inspect exact quotes and record semantic_review before citing.",
            },
            "page_info": page_info,
            "evidence_ids": [item["evidence_id"] for item in items if isinstance(item.get("evidence_id"), str)],
        }
        if pattern_alias is not None:
            result_payload["pattern_alias"] = copy.deepcopy(pattern_alias)
        return result_payload

    items_slice = list(page_candidates)
    truncated_by_bytes = False
    while True:
        result = build_result(items_slice, offset)
        result["page_info"]["truncated_by_bytes"] = truncated_by_bytes
        if truncated_by_bytes:
            next_offset = offset + len(items_slice)
            has_more = next_offset < total
            result["page_info"]["next_cursor"] = _encode_cursor(next_offset, qhash, vhash) if has_more else None
            result["page_info"]["truncated"] = bool(has_more)
        env = build_envelope("knowledge.search", result, request=req, version=version)
        size = len(_dump_envelope(env).encode("utf-8")) + 1
        def raise_single_item_error() -> None:
            first_result = build_result(page_candidates[:1], offset)
            first_env = build_envelope("knowledge.search", first_result, request=req, version=version)
            first_size = len(_dump_envelope(first_env).encode("utf-8")) + 1
            raise ToolError(
                "budget_exceeded",
                (
                    f"per-response size limit (scope=per_response_max_bytes, not session budget): "
                    f"a single result item requires {first_size} bytes, exceeding max_bytes {max_bytes}"
                ),
                details=_per_response_size_details(
                    "knowledge.search", first_size, max_bytes, item=True
                ),
            )

        if size <= max_bytes:
            if not items_slice and page_candidates:
                raise_single_item_error()
            return result
        if not items_slice:
            if page_candidates:
                raise_single_item_error()
            raise ToolError(
                "budget_exceeded",
                (
                    f"per-response size limit (scope=per_response_max_bytes, not session budget): "
                    f"response requires {size} bytes, exceeding max_bytes {max_bytes}"
                ),
                details=_per_response_size_details("knowledge.search", size, max_bytes),
            )
        items_slice.pop()
        truncated_by_bytes = True


KNOWLEDGE_GET_ALLOWED = {
    "kind", "id", "entry_id", "claim_id", "assertion_id", "rule_id", "clause_id", "max_bytes",
    "compact",
}


def tool_knowledge_get(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, KNOWLEDGE_GET_ALLOWED)
    kind = _normalize_kind(req.get("kind"))
    max_bytes = _parse_max_bytes(req, GET_DEFAULT_BYTES)
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    id_fields = {
        "entry": "entry_id",
        "claim": "claim_id",
        "passage": "claim_id",
        "assertion": "assertion_id",
        "rule": "rule_id",
        "clause": "clause_id",
    }
    kind_field = id_fields[kind]
    provided = []
    if req.get("id") is not None:
        provided.append(("id", _require_str(req, "id")))
    if req.get(kind_field) is not None:
        provided.append((kind_field, _require_str(req, kind_field)))
    if not provided:
        raise ToolError("invalid_input", "knowledge.get requires id (or the kind-specific id field)")
    values = {v for _, v in provided}
    if len(values) != 1:
        raise ToolError("invalid_input", "conflicting id fields in knowledge.get")
    target_id = next(iter(values))

    ctx = _knowledge_context()
    if kind == "entry":
        if target_id in ctx["quarantined_entry_ids"]:
            raise ToolError(
                "quarantined",
                f"knowledge entry is quarantined and unavailable: {target_id}",
                details={"kind": "entry", "id": target_id, "quarantined": True},
            )
        entry = ctx["entries_by_id"].get(target_id)
        if entry is None:
            if target_id in ctx["entries_all_by_id"]:
                raise ToolError("quarantined", f"knowledge entry is quarantined and unavailable: {target_id}")
            raise ToolError("not_found", f"knowledge entry not found: {target_id}")
        item = _entry_full(entry, version)
    elif kind in {"claim", "passage"}:
        raw_claim = ctx["all_claims_by_id"].get(target_id)
        if raw_claim is None:
            raise ToolError("not_found", f"knowledge claim not found: {target_id}")
        if target_id in ctx["quarantined_claim_ids"] and not raw_claim.get("_active_entry_ids"):
            raise ToolError(
                "quarantined",
                f"knowledge claim belongs only to quarantined entries and is unavailable: {target_id}",
                details={"kind": kind, "id": target_id, "quarantined": True},
            )
        public = {k: v for k, v in raw_claim.items() if not k.startswith("_")}
        item = _claim_card(public, kind, version, [])
        item.update({"record": copy.deepcopy(public), "source_lines": copy.deepcopy(public.get("source_lines") or [])})
    elif kind == "assertion":
        if target_id in ctx["quarantined_assertion_ids"]:
            raise ToolError(
                "quarantined",
                f"knowledge assertion is quarantined and unavailable: {target_id}",
                details={"kind": "assertion", "id": target_id, "quarantined": True},
            )
        assertion = ctx["assertions_by_id"].get(target_id)
        if assertion is None:
            raise ToolError("not_found", f"knowledge assertion not found: {target_id}")
        item = _assertion_full(assertion, version)
    elif kind == "clause":
        clause = ctx["clauses_by_id"].get(target_id)
        if clause is None:
            raise ToolError("not_found", f"knowledge clause not found: {target_id}")
        item = _clause_full(clause, version)
    else:
        if target_id in ctx["quarantined_rule_ids"]:
            raise ToolError(
                "quarantined",
                f"knowledge rule is linked to quarantined material and is unavailable: {target_id}",
                details={"kind": "rule", "id": target_id, "quarantined": True},
            )
        rule = ctx["rules_by_id"].get(target_id)
        if rule is None:
            raise ToolError("not_found", f"knowledge rule not found: {target_id}")
        item = _rule_card(rule, version, [])
        item["record"] = copy.deepcopy(rule)

    section_pointers: list[dict[str, Any]] = []
    if kind == "entry":
        entry = ctx["entries_by_id"].get(target_id) or {}
        passages = [p for p in (entry.get("passages") or []) if isinstance(p, dict)]
        section_pointers = [
            {
                "claim_id": p.get("claim_id"),
                "citation": f"[{target_id}/{p.get('claim_id')}]" if p.get("claim_id") else f"[{target_id}]",
                "raw_text_preview": str(p.get("raw_text") or "")[:120],
            }
            for p in passages[:20]
        ]
    if compact:
        if kind == "entry":
            entry = ctx["entries_by_id"].get(target_id) or {}
            item = _entry_card(entry, version, [])
            passages = [p for p in (entry.get("passages") or []) if isinstance(p, dict)]
            item["passage_count"] = len(passages)
            item["passage_pointers"] = section_pointers
            item["passages_truncated"] = len(passages) > len(section_pointers)
        elif kind == "assertion":
            assertion = ctx["assertions_by_id"].get(target_id) or {}
            item = _assertion_card(assertion, version, [])
            item["passage_count"] = len(assertion.get("passages") or [])
        elif kind in {"claim", "passage"}:
            raw_claim = ctx["all_claims_by_id"].get(target_id) or {}
            public = {k: v for k, v in raw_claim.items() if not k.startswith("_")}
            item = _claim_card(public, kind, version, [])
        elif kind == "clause":
            clause = ctx["clauses_by_id"].get(target_id) or {}
            item = _clause_card(clause, version, [])
            item["passage_count"] = len(clause.get("passages") or [])
        else:
            rule = ctx["rules_by_id"].get(target_id) or {}
            item = _rule_card(rule, version, [])
        item["record_omitted"] = True
        item["truncated"] = True
        item["compact"] = True

    result = {
        "kind": kind,
        "id": target_id,
        "item": item,
        "evidence_id": item["evidence_id"],
        "citations": item.get("citations") or [],
        "status_legend": {
            "draft": "Draft/curated source premise; not reviewed evidence and not verified truth.",
            "reviewed": "Reviewed computational reference; not verified truth and not prediction.",
            "quarantined": "Quarantined material is unavailable and excluded by default.",
            "clause_policy": "Clause quote is exact source text; derived analytical fields require semantic review and are not verified truth or prediction.",
            "broad_ambiguity": "Rule item disambiguation (none/low/medium/high) is structural condition metadata; high-ambiguity broad rules require exact-quote inspection and semantic_review before citation.",
        },
        "machine_note": "Knowledge items are source/reference premises, not conclusions; preserve draft/reviewed status.",
    }
    if compact:
        result["mode"] = "compact"
        result["record_omitted"] = True
        result["truncated"] = True
        result["section_pointers"] = section_pointers[:20]
    env = build_envelope("knowledge.get", result, request=req, version=version)
    size = len(_dump_envelope(env).encode("utf-8")) + 1
    if size > max_bytes:
        details = _per_response_size_details(
            "knowledge.get", size, max_bytes, kind=kind, id=target_id
        )
        details["suggested_mode"] = "compact"
        details["section_pointers"] = section_pointers[:10]
        message = details["retry_hint"]
        if not details.get("retryable"):
            message += " Use compact=true for bounded metadata/citations and section pointers."
        raise ToolError(
            "budget_exceeded",
            (
                f"per-response size limit (scope=per_response_max_bytes, not session budget): "
                f"{message}"
            ),
            details=details,
        )
    return result


# ---------------------------------------------------------------------------
# Case practice (M3) and practice loop (M4)
# ---------------------------------------------------------------------------


def tool_case_search(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    limit = _optional_int(req, "limit", SEARCH_DEFAULT_LIMIT)
    assert limit is not None
    if limit < 1 or limit > SEARCH_MAX_LIMIT:
        raise ToolError(
            "invalid_input",
            f"limit must be between 1 and {SEARCH_MAX_LIMIT}",
            details={"limit": limit, "max": SEARCH_MAX_LIMIT},
        )
    max_bytes = _parse_max_bytes(req, SEARCH_DEFAULT_BYTES)
    search = case_practice_mod.search_cases(req, version)
    total = int(search["total"])
    all_items = list(search["items"])
    qhash = sha256_domain("case-query", search["query_key"])
    vhash = version_hash(version)
    offset = 0
    if req.get("cursor") is not None:
        offset = _decode_cursor(req["cursor"], qhash, vhash)
        if offset > 0 and offset >= total:
            raise ToolError(
                "cursor_out_of_range",
                f"cursor offset {offset} is out of range for total {total}",
                details={"offset": offset, "total": total},
            )
    page_candidates = all_items[offset:offset + limit]

    def build_result(items_slice: list[dict[str, Any]], offset_value: int, truncated_by_bytes: bool) -> dict[str, Any]:
        returned = len(items_slice)
        next_offset = offset_value + returned
        has_more = next_offset < total
        return {
            "query": search["query"],
            "items": items_slice,
            "page_info": {
                "limit": limit,
                "returned": returned,
                "offset": offset_value,
                "total": total,
                "remaining": max(0, total - next_offset),
                "truncated": bool(has_more),
                "truncated_by_bytes": truncated_by_bytes,
                "next_cursor": _encode_cursor(next_offset, qhash, vhash) if has_more else None,
                "max_bytes": max_bytes,
            },
            "evidence_ids": [item["evidence_id"] for item in items_slice],
            "scoring_policy": search["scoring_policy"],
            "analogy_note": search["analogy_note"],
            "timing_note": search["timing_note"],
        }

    items_slice = list(page_candidates)
    truncated_by_bytes = False
    while True:
        result = build_result(items_slice, offset, truncated_by_bytes)
        env = build_envelope("case.search", result, request=req, version=version)
        size = len(_dump_envelope(env).encode("utf-8")) + 1
        if size <= max_bytes:
            if not items_slice and page_candidates:
                first_result = build_result(page_candidates[:1], offset, False)
                first_env = build_envelope("case.search", first_result, request=req, version=version)
                first_size = len(_dump_envelope(first_env).encode("utf-8")) + 1
                raise ToolError(
                    "budget_exceeded",
                    f"a single case result item requires {first_size} bytes, exceeding max_bytes {max_bytes}",
                    details={"required_bytes": first_size, "max_bytes": max_bytes},
                )
            return result
        if not items_slice:
            raise ToolError(
                "budget_exceeded",
                f"response requires {size} bytes, exceeding max_bytes {max_bytes}",
                details={"required_bytes": size, "max_bytes": max_bytes},
            )
        items_slice.pop()
        truncated_by_bytes = True


def tool_case_get(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return case_practice_mod.get_case(req, version)


def tool_case_reveal(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, {"handle", "fields", "reason", "session_id", "session_dir"})
    root = _session_root(req)
    session_id = _session_id(req)
    _, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version, check_version=True
    )
    result = case_practice_mod.reveal_case(req, version)
    payload = {
        "handle": result["handle"],
        "corpus": result["corpus"],
        "fields": result["revealed_fields"],
        "reason": result["reveal_reason"],
        "reveal_evidence_id": result["evidence_id"],
    }
    event = _append_session_event(
        root, session_id, "case_reveal", actor="agent", payload=payload, version=version
    )
    result["reveal_event"] = {
        "seq": event["seq"],
        "event_hash": event["event_hash"],
        "event_type": "case_reveal",
    }
    return result


def tool_practice_rubric(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, set())
    return practice_mod.rubric_document()


def tool_practice_exercise(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return practice_mod.build_exercise(req, version)


def tool_practice_review(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    return practice_mod.review_analysis(req, version)


# ---------------------------------------------------------------------------
# Session transcript
# ---------------------------------------------------------------------------


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _session_root(req: dict[str, Any]) -> Path:
    raw = req.get("session_dir")
    if raw is None:
        env = os.environ.get("ZWDS_SESSION_DIR")
        return Path(env) if env else DEFAULT_SESSION_ROOT
    if not isinstance(raw, str) or not raw.strip():
        raise ToolError("invalid_input", "session_dir must be a non-empty path string")
    return Path(raw)


def _session_id(req: dict[str, Any], *, allow_generate: bool = False) -> str:
    raw = req.get("session_id")
    if raw is None and allow_generate:
        return "s-" + uuid.uuid4().hex[:16]
    if not isinstance(raw, str) or not SESSION_ID_RE.match(raw):
        raise ToolError(
            "invalid_input",
            "session_id must match ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$",
        )
    return raw


def _session_paths(root: Path, session_id: str) -> tuple[Path, Path, Path, Path]:
    session_dir = root / session_id
    return (
        session_dir,
        session_dir / "transcript.jsonl",
        session_dir / "session.json",
        session_dir / ".lock",
    )


def _event_hash(event: dict[str, Any]) -> str:
    body = {k: v for k, v in event.items() if k != "event_hash"}
    return sha256_domain("session-event", body)


def _read_jsonl_lines(path: Path) -> list[Any]:
    if not path.exists():
        raise ToolError("session_integrity_error", f"session transcript not found: {path}")
    records: list[Any] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except Exception as exc:  # noqa: BLE001
            raise ToolError(
                "session_integrity_error",
                f"session transcript line {lineno} is not valid JSON: {exc}",
                details={"line": lineno},
            ) from exc
    if not records:
        raise ToolError("session_integrity_error", "session transcript is empty")
    return records


def _validation_receipt_from_event(event: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(event, dict) or event.get("event_type") != "tool_call":
        return None
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    if payload.get("tool") != "evidence.validate" or payload.get("ok") is not True:
        return None
    args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
    output = args.get("output") if isinstance(args.get("output"), dict) else None
    recorded = payload.get("validation_receipt")
    if isinstance(recorded, dict):
        receipt = copy.deepcopy(recorded)
    else:
        ids = payload.get("evidence_ids") if isinstance(payload.get("evidence_ids"), list) else []
        receipt = {
            "evidence_id": ids[0] if ids else None,
            "validation_hash": None,
            "output_hash": sha256_domain("structured-output", output) if output is not None else None,
        }
    receipt.setdefault("evidence_id", None)
    receipt.setdefault("validation_hash", None)
    receipt.setdefault("output_hash", sha256_domain("structured-output", output) if output is not None else None)
    receipt["seq"] = event.get("seq")
    receipt["output"] = output
    return receipt


def _validation_receipts_from_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    receipts: list[dict[str, Any]] = []
    for event in events:
        receipt = _validation_receipt_from_event(event)
        if receipt is not None:
            receipts.append(receipt)
    return receipts


def _match_final_analysis_ref(
    payload: dict[str, Any],
    receipts: list[dict[str, Any]],
    *,
    before_seq: int | None = None,
) -> dict[str, Any] | None:
    usable = [
        r for r in receipts
        if before_seq is None or int(r.get("seq") or 0) < before_seq
    ]
    ref = payload.get("validated_output_ref")
    if isinstance(ref, str) and ref.strip():
        for receipt in usable:
            if receipt.get("evidence_id") == ref.strip():
                return receipt
        return None
    if isinstance(ref, dict):
        eid = ref.get("evidence_id") or ref.get("id")
        vh = ref.get("validation_hash")
        oh = ref.get("output_hash")
        if not eid and not vh and not oh:
            return None
        for receipt in usable:
            if eid and receipt.get("evidence_id") != eid:
                continue
            if vh and receipt.get("validation_hash") and receipt.get("validation_hash") != vh:
                continue
            if oh and receipt.get("output_hash") and receipt.get("output_hash") != oh:
                continue
            return receipt
        return None
    for key in ("output", "validated_output"):
        out = payload.get(key)
        if isinstance(out, dict):
            oh = sha256_domain("structured-output", out)
            for receipt in usable:
                if receipt.get("output_hash") == oh:
                    return receipt
    return None


def _final_analysis_audit(
    events: list[dict[str, Any]],
    version: dict[str, Any] | None = None,
) -> dict[str, Any]:
    receipts = _validation_receipts_from_events(events)
    finals = [e for e in events if isinstance(e, dict) and e.get("event_type") == "final_analysis"]
    if not finals:
        return {
            "final_analysis_present": False,
            "validated_output_ref_present": False,
            "validated_output_ref_valid": False,
            "validated_output_revalidated": False,
            "validated_output_evidence_id": None,
            "validated_output_validation_hash": None,
            "validated_output_revalidation_error": None,
            "entries": [],
        }
    entries: list[dict[str, Any]] = []
    for event in finals:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        seq = int(event.get("seq") or 0)
        ref = payload.get("validated_output_ref")
        has_ref = bool(ref) or isinstance(payload.get("output"), dict) or isinstance(payload.get("validated_output"), dict)
        receipt = _match_final_analysis_ref(payload, receipts, before_seq=seq)
        revalidated = False
        revalidation_error = None
        if receipt is not None and isinstance(receipt.get("output"), dict) and version is not None:
            try:
                result = tool_evidence_validate({"output": receipt["output"]}, version)
                revalidated = bool(
                    result.get("valid")
                    and result.get("evidence_id") == receipt.get("evidence_id")
                )
                if not revalidated:
                    revalidation_error = "revalidation_receipt_mismatch"
            except ToolError as exc:
                revalidation_error = exc.code
        entries.append({
            "seq": seq,
            "validated_output_ref_present": has_ref,
            "validated_output_ref_valid": receipt is not None,
            "validated_output_revalidated": revalidated,
            "validated_output_revalidation_error": revalidation_error,
            "matched_validation_seq": receipt.get("seq") if receipt else None,
            "evidence_id": receipt.get("evidence_id") if receipt else None,
            "validation_hash": receipt.get("validation_hash") if receipt else None,
            "output_hash": receipt.get("output_hash") if receipt else None,
            "output_retrievable": bool(receipt and isinstance(receipt.get("output"), dict)),
        })
    last = entries[-1]
    return {
        "final_analysis_present": True,
        "validated_output_ref_present": last["validated_output_ref_present"],
        "validated_output_ref_valid": last["validated_output_ref_valid"],
        "validated_output_revalidated": last["validated_output_revalidated"],
        "validated_output_evidence_id": last["evidence_id"],
        "validated_output_validation_hash": last["validation_hash"],
        "validated_output_revalidation_error": last["validated_output_revalidation_error"],
        "entries": entries,
    }


def _parse_external_tool_calls(value: Any) -> tuple[dict[str, int], list[str]]:
    errors: list[str] = []
    normalized: dict[str, int] = {}
    if isinstance(value, dict):
        items: list[Any] = [{"tool": key, "count": count} for key, count in value.items()]
    elif isinstance(value, list):
        items = value
    else:
        return {}, ["external_tool_calls must be a list of {tool,count} objects or a tool->count mapping"]
    if not items:
        return {}, ["external_tool_calls must be non-empty when provided"]
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"external_tool_calls[{idx}] must be an object with tool/count")
            continue
        tool = item.get("tool")
        count = item.get("count")
        if not isinstance(tool, str) or not tool.strip():
            errors.append(f"external_tool_calls[{idx}].tool must be a non-empty string")
            continue
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            errors.append(f"external_tool_calls[{idx}].count must be a non-negative integer")
            continue
        key = tool.strip()
        normalized[key] = normalized.get(key, 0) + count
    return normalized, errors


def _external_tool_calls_declared(events: list[dict[str, Any]]) -> dict[str, Any]:
    by_tool: dict[str, int] = {}
    note_seqs: list[int] = []
    for event in events:
        if not isinstance(event, dict) or event.get("event_type") != "note":
            continue
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if "external_tool_calls" not in payload:
            continue
        normalized, errors = _parse_external_tool_calls(payload.get("external_tool_calls"))
        if errors:
            continue
        for tool, count in normalized.items():
            by_tool[tool] = by_tool.get(tool, 0) + count
        note_seqs.append(int(event.get("seq") or 0))
    return {
        "declared": bool(note_seqs),
        "total_count": sum(by_tool.values()),
        "by_tool": {key: by_tool[key] for key in sorted(by_tool)},
        "note_seqs": note_seqs,
        "note": (
            "Self-declared out-of-session discovery calls for audit visibility only; "
            "not session.call receipts and not counted in session budgets."
        ),
    }


def _validate_transcript(
    transcript_path: Path,
    metadata_path: Path | None,
    *,
    session_id: str | None = None,
    version: dict[str, Any] | None = None,
    check_version: bool = True,
    require_final: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    events = _read_jsonl_lines(transcript_path)
    errors: list[dict[str, Any]] = []
    version_errors: list[dict[str, Any]] = []
    if session_id is None:
        first = events[0] if isinstance(events[0], dict) else {}
        session_id = str(first.get("session_id") or "")
    recognized_evidence: set[str] = set()
    seen_hypotheses: set[str] = set()
    validation_receipts: list[dict[str, Any]] = []
    has_final = False
    computed_tool_calls = 0
    computed_response_bytes = 0
    computed_exempt_response_bytes = 0
    prev_hash = f"GENESIS:{session_id}"
    for idx, event in enumerate(events, 1):
        if not isinstance(event, dict):
            errors.append({"seq": idx, "error": "event must be a JSON object"})
            continue
        required_keys = {
            "session_id", "seq", "prev_hash", "event_type", "actor",
            "timestamp_utc", "payload", "version", "event_hash",
        }
        missing = sorted(required_keys - set(event))
        if missing:
            errors.append({"seq": idx, "error": f"missing event keys: {missing}"})
            continue
        if event.get("session_id") != session_id:
            errors.append({"seq": idx, "error": "session_id mismatch"})
        if event.get("seq") != idx:
            errors.append({"seq": idx, "error": f"seq mismatch: expected {idx}, got {event.get('seq')!r}"})
        if event.get("prev_hash") != prev_hash:
            errors.append({"seq": idx, "error": "prev_hash mismatch"})
        expected_hash = _event_hash(event)
        if event.get("event_hash") != expected_hash:
            errors.append({"seq": idx, "error": "event_hash mismatch"})
        prev_hash = str(event.get("event_hash") or "")
        event_type = event.get("event_type")
        if event_type not in SESSION_EVENT_TYPES:
            errors.append({"seq": idx, "error": f"unknown event_type: {event_type!r}"})
        if check_version and version is not None:
            if event.get("version") != version:
                version_errors.append({
                    "seq": idx,
                    "error": "version context mismatch",
                    "expected": version,
                    "recorded": event.get("version"),
                })
        payload = event.get("payload")
        if not isinstance(payload, dict):
            errors.append({"seq": idx, "error": "payload must be an object"})
            payload = {}
        if event_type == "tool_call":
            if not payload.get("tool") or not payload.get("args_hash") or not payload.get("result_hash"):
                errors.append({"seq": idx, "error": "tool_call receipt missing tool/args_hash/result_hash"})
            args = payload.get("args")
            if args is not None and payload.get("args_hash") != sha256_domain("session-args", args):
                errors.append({"seq": idx, "error": "args_hash mismatch"})
            computed_tool_calls += 1
            response_bytes = payload.get("response_bytes", 0)
            if not isinstance(response_bytes, int) or isinstance(response_bytes, bool) or response_bytes < 0:
                errors.append({"seq": idx, "error": "invalid response_bytes in tool_call receipt"})
            else:
                computed_response_bytes += response_bytes
                if payload.get("budget_exempt") is True:
                    computed_exempt_response_bytes += response_bytes
            for ev_id in payload.get("evidence_ids") or []:
                if isinstance(ev_id, str) and ev_id:
                    recognized_evidence.add(ev_id)
            if payload.get("ok") is not False:
                for ev_id in payload.get("evidence_ids") or []:
                    if not isinstance(ev_id, str) or not ev_id:
                        errors.append({"seq": idx, "error": "invalid evidence_id in tool_call receipt"})
            if payload.get("tool") == "evidence.validate" and payload.get("ok") is True:
                receipt = _validation_receipt_from_event(event)
                if receipt is not None:
                    validation_receipts.append(receipt)
        elif event_type == "evidence":
            ev_id = payload.get("evidence_id")
            if not isinstance(ev_id, str) or not ev_id.startswith("evidence:"):
                errors.append({"seq": idx, "error": "evidence event missing valid evidence_id"})
            else:
                recognized_evidence.add(ev_id)
        elif event_type in {"hypothesis", "revision"}:
            hid = payload.get("hypothesis_id") or payload.get("id")
            if not isinstance(hid, str) or not hid.strip():
                errors.append({"seq": idx, "error": f"{event_type} payload missing hypothesis_id"})
            else:
                if event_type == "hypothesis":
                    if hid in seen_hypotheses:
                        errors.append({"seq": idx, "error": f"duplicate hypothesis_id: {hid}"})
                    seen_hypotheses.add(hid)
                status = payload.get("status")
                if status is not None and status not in HYPOTHESIS_STATUSES:
                    errors.append({"seq": idx, "error": f"invalid hypothesis status: {status!r}"})
            if event_type == "hypothesis" and not payload.get("status"):
                errors.append({"seq": idx, "error": "hypothesis payload missing status"})
        elif event_type == "final_analysis":
            has_final = True
            prior_receipts = [
                r for r in validation_receipts
                if int(r.get("seq") or 0) < idx
            ]
            if not prior_receipts:
                errors.append({
                    "seq": idx,
                    "error": "final_analysis recorded before a successful evidence.validate call",
                })
            elif _match_final_analysis_ref(payload, prior_receipts, before_seq=idx) is None:
                errors.append({
                    "seq": idx,
                    "error": (
                        "final_analysis requires validated_output_ref matching a prior "
                        "successful evidence.validate receipt (or full validated output)"
                    ),
                })
        elif event_type == "case_reveal":
            if not isinstance(payload.get("handle"), str) or not payload.get("handle"):
                errors.append({"seq": idx, "error": "case_reveal payload missing handle"})
            if not isinstance(payload.get("fields"), list) or not payload.get("fields"):
                errors.append({"seq": idx, "error": "case_reveal payload missing fields"})
            ev_id = payload.get("reveal_evidence_id")
            if isinstance(ev_id, str) and ev_id.startswith("evidence:"):
                recognized_evidence.add(ev_id)
        elif event_type == "note" and "external_tool_calls" in payload:
            _ext, ext_errors = _parse_external_tool_calls(payload.get("external_tool_calls"))
            for ext_error in ext_errors:
                errors.append({"seq": idx, "error": f"invalid external_tool_calls declaration: {ext_error}"})
        # Only hypothesis/revision records are transcript evidence-reference bindings.
        # Tool-call args (e.g. evidence.validate structured output) and agent-authored
        # output-internal inference IDs must not corrupt transcript integrity.
        if event_type in {"hypothesis", "revision"}:
            missing_refs = sorted(set(_collect_referenced_evidence_ids(payload)) - recognized_evidence)
            if missing_refs:
                errors.append({
                    "seq": idx,
                    "error": f"missing evidence reference(s): {missing_refs}",
                    "missing_evidence": missing_refs,
                })
    # Metadata must agree with the transcript tail to catch missing/truncated records.
    if metadata_path is not None:
        if not metadata_path.exists():
            errors.append({"seq": 0, "error": "session metadata file missing"})
        else:
            try:
                meta = json.loads(metadata_path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append({"seq": 0, "error": f"session metadata unreadable: {exc}"})
                meta = {}
            if not isinstance(meta, dict):
                errors.append({"seq": 0, "error": "session metadata must be an object"})
            else:
                if meta.get("session_id") != session_id:
                    errors.append({"seq": 0, "error": "session metadata session_id mismatch"})
                if meta.get("event_count") != len(events):
                    errors.append({
                        "seq": 0,
                        "error": "transcript record missing or truncated (event_count mismatch)",
                        "expected_event_count": meta.get("event_count"),
                        "actual_event_count": len(events),
                    })
                last_hash = events[-1].get("event_hash") if isinstance(events[-1], dict) else None
                if meta.get("head_hash") != last_hash:
                    errors.append({"seq": 0, "error": "transcript head_hash mismatch (record missing or tampered)"})
                if "tool_call_count" in meta and meta.get("tool_call_count") != computed_tool_calls:
                    errors.append({
                        "seq": 0,
                        "error": "session budget tool_call_count mismatch",
                        "expected": meta.get("tool_call_count"),
                        "actual": computed_tool_calls,
                    })
                if "total_response_bytes" in meta and meta.get("total_response_bytes") != computed_response_bytes:
                    errors.append({
                        "seq": 0,
                        "error": "session budget total_response_bytes mismatch",
                        "expected": meta.get("total_response_bytes"),
                        "actual": computed_response_bytes,
                    })
                if "budget_exempt_response_bytes" in meta and meta.get("budget_exempt_response_bytes") != computed_exempt_response_bytes:
                    errors.append({
                        "seq": 0,
                        "error": "session budget budget_exempt_response_bytes mismatch",
                        "expected": meta.get("budget_exempt_response_bytes"),
                        "actual": computed_exempt_response_bytes,
                    })
                max_bytes = meta.get("max_session_bytes")
                max_calls = meta.get("max_session_calls")
                budgeted_bytes = computed_response_bytes - computed_exempt_response_bytes
                if isinstance(max_bytes, int) and budgeted_bytes > max_bytes:
                    errors.append({
                        "seq": 0,
                        "error": "session accumulated response byte budget exceeded",
                        "used_bytes": budgeted_bytes,
                        "total_response_bytes": computed_response_bytes,
                        "budget_exempt_response_bytes": computed_exempt_response_bytes,
                        "max_session_bytes": max_bytes,
                    })
                if isinstance(max_calls, int) and computed_tool_calls > max_calls:
                    errors.append({
                        "seq": 0,
                        "error": "session tool-call budget exceeded",
                        "tool_call_count": computed_tool_calls,
                        "max_session_calls": max_calls,
                    })
    if require_final and not has_final:
        errors.append({"seq": 0, "error": "final_analysis record missing"})
    if version_errors:
        raise ToolError(
            "version_mismatch",
            "session version context does not match current tool/world version",
            details={"version_errors": version_errors[:5]},
        )
    if errors:
        raise ToolError(
            "session_integrity_error",
            f"session verification failed with {len(errors)} error(s)",
            details={"errors": errors},
        )
    meta_out = {
        "session_id": session_id,
        "event_count": len(events),
        "head_hash": events[-1].get("event_hash") if events else None,
        "tool_call_count": computed_tool_calls,
        "total_response_bytes": computed_response_bytes,
        "budget_exempt_response_bytes": computed_exempt_response_bytes,
        "budgeted_response_bytes": computed_response_bytes - computed_exempt_response_bytes,
        "max_session_bytes": meta.get("max_session_bytes") if metadata_path is not None and isinstance(meta, dict) else None,
        "max_session_calls": meta.get("max_session_calls") if metadata_path is not None and isinstance(meta, dict) else None,
    }
    return events, meta_out


def _write_metadata(path: Path, metadata: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _existing_evidence_ids(events: list[dict[str, Any]]) -> set[str]:
    out: set[str] = set()
    for event in events:
        if not isinstance(event, dict):
            continue
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if event.get("event_type") == "tool_call":
            for ev_id in payload.get("evidence_ids") or []:
                if isinstance(ev_id, str) and ev_id:
                    out.add(ev_id)
        elif event.get("event_type") == "evidence":
            ev_id = payload.get("evidence_id")
            if isinstance(ev_id, str) and ev_id:
                out.add(ev_id)
        elif event.get("event_type") == "case_reveal":
            ev_id = payload.get("reveal_evidence_id")
            if isinstance(ev_id, str) and ev_id:
                out.add(ev_id)
    return out


def _append_session_event(
    root: Path,
    session_id: str,
    event_type: str,
    *,
    actor: str,
    payload: dict[str, Any],
    version: dict[str, Any],
) -> dict[str, Any]:
    session_dir, transcript_path, metadata_path, lock_path = _session_paths(root, session_id)
    if not transcript_path.exists() or not metadata_path.exists():
        raise ToolError("invalid_input", f"session not found: {session_id}")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            events, _meta = _validate_transcript(
                transcript_path, metadata_path, session_id=session_id,
                version=version, check_version=True,
            )
            prev_hash = str(events[-1].get("event_hash") or f"GENESIS:{session_id}")
            seq = len(events) + 1
            event: dict[str, Any] = {
                "session_id": session_id,
                "seq": seq,
                "prev_hash": prev_hash,
                "event_type": event_type,
                "actor": actor,
                "timestamp_utc": _now_utc(),
                "payload": copy.deepcopy(payload),
                "version": copy.deepcopy(version),
            }
            event["event_hash"] = _event_hash(event)
            line = canonical_json(event) + "\n"
            with transcript_path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                meta = json.loads(metadata_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                meta = {"schema_version": 1, "session_id": session_id}
            all_events = events + [event]
            tool_events = [ev for ev in all_events if ev.get("event_type") == "tool_call"]
            meta["event_count"] = seq
            meta["head_hash"] = event["event_hash"]
            meta["version"] = copy.deepcopy(version)
            meta["tool_call_count"] = len(tool_events)
            meta["total_response_bytes"] = sum(
                int((ev.get("payload") or {}).get("response_bytes") or 0)
                for ev in tool_events
                if isinstance(ev.get("payload"), dict)
            )
            meta["budget_exempt_response_bytes"] = sum(
                int((ev.get("payload") or {}).get("response_bytes") or 0)
                for ev in tool_events
                if isinstance(ev.get("payload"), dict)
                and (ev.get("payload") or {}).get("budget_exempt") is True
            )
            meta["budgeted_response_bytes"] = (
                meta["total_response_bytes"] - meta["budget_exempt_response_bytes"]
            )
            meta.setdefault("max_session_bytes", DEFAULT_SESSION_MAX_BYTES)
            meta.setdefault("max_session_calls", DEFAULT_SESSION_MAX_CALLS)
            _write_metadata(metadata_path, meta)
            return event
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


SESSION_INIT_ALLOWED = {
    "session_id", "session_dir", "title", "note", "metadata",
    "max_session_bytes", "max_session_calls",
}


def tool_session_init(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    extra = sorted(set(req) - SESSION_INIT_ALLOWED)
    if extra:
        raise ToolError(
            "invalid_input",
            f"session.init has unknown field(s): {', '.join(extra)}",
            details={
                "unknown_fields": extra,
                "allowed_fields": sorted(SESSION_INIT_ALLOWED),
                "expected_fields": ["session_id", "title", "note", "metadata", "max_session_bytes", "max_session_calls"],
                "example": {
                    "session_id": "demo-1",
                    "title": "研究記錄",
                    "note": "初步觀察",
                    "metadata": {"topic": "命宮"},
                },
            },
        )
    root = _session_root(req)
    session_id = _session_id(req, allow_generate=True)
    title = req.get("title", "")
    if not isinstance(title, str):
        raise ToolError(
            "invalid_input", "title must be a string",
            details={"field": "title", "expected_fields": ["session_id", "title", "note", "metadata", "max_session_bytes", "max_session_calls"]},
        )
    note = req.get("note", "")
    if not isinstance(note, str):
        raise ToolError("invalid_input", "note must be a string")
    extra_metadata = req.get("metadata", {})
    if not isinstance(extra_metadata, dict):
        raise ToolError(
            "invalid_input", "metadata must be a JSON object",
            details={"field": "metadata", "expected_fields": ["session_id", "title", "note", "metadata"]},
        )
    max_session_bytes = _optional_int(req, "max_session_bytes", DEFAULT_SESSION_MAX_BYTES)
    max_session_calls = _optional_int(req, "max_session_calls", DEFAULT_SESSION_MAX_CALLS)
    assert max_session_bytes is not None and max_session_calls is not None
    if max_session_bytes < 1 or max_session_bytes > 10_000_000:
        raise ToolError("invalid_input", "max_session_bytes must be between 1 and 10000000")
    if max_session_calls < 1 or max_session_calls > 1000:
        raise ToolError("invalid_input", "max_session_calls must be between 1 and 1000")
    session_dir, transcript_path, metadata_path, lock_path = _session_paths(root, session_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            if transcript_path.exists() or metadata_path.exists():
                raise ToolError("invalid_input", f"session already exists: {session_id}")
            payload = {
                "title": title,
                "note": note,
                "metadata": copy.deepcopy(extra_metadata),
                "max_session_bytes": max_session_bytes,
                "max_session_calls": max_session_calls,
            }
            event: dict[str, Any] = {
                "session_id": session_id,
                "seq": 1,
                "prev_hash": f"GENESIS:{session_id}",
                "event_type": "session_init",
                "actor": "tool",
                "timestamp_utc": _now_utc(),
                "payload": payload,
                "version": copy.deepcopy(version),
            }
            event["event_hash"] = _event_hash(event)
            transcript_path.write_text(canonical_json(event) + "\n", encoding="utf-8")
            with transcript_path.open("r+b") as fh:
                fh.flush()
                os.fsync(fh.fileno())
            meta = {
                "schema_version": 1,
                "session_id": session_id,
                "title": title,
                "note": note,
                "created_at": event["timestamp_utc"],
                "event_count": 1,
                "head_hash": event["event_hash"],
                "version": copy.deepcopy(version),
                "max_session_bytes": max_session_bytes,
                "max_session_calls": max_session_calls,
                "total_response_bytes": 0,
                "budget_exempt_response_bytes": 0,
                "budgeted_response_bytes": 0,
                "tool_call_count": 0,
            }
            _write_metadata(metadata_path, meta)
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    return {
        "session_id": session_id,
        "title": title,
        "note": note,
        "transcript_path": str(transcript_path),
        "session_metadata_path": str(metadata_path),
        "event_count": 1,
        "head_hash": event["event_hash"],
        "budget": {
            "max_session_bytes": max_session_bytes,
            "max_session_calls": max_session_calls,
            "total_response_bytes": 0,
            "budget_exempt_response_bytes": 0,
            "budgeted_response_bytes": 0,
            "tool_call_count": 0,
        },
        "version": copy.deepcopy(version),
    }


SESSION_CALL_ALLOWED = {"session_id", "session_dir", "tool", "args"}


def _error_result_hash(tool: str, error: ToolError, version: dict[str, Any]) -> str:
    return sha256_domain(
        "result",
        {
            "tool": tool,
            "ok": False,
            "error": error.to_dict(),
            "version_hash": version_hash(version),
        },
    )


def _session_budget_snapshot(metadata_path: Path) -> dict[str, int]:
    try:
        meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ToolError("session_integrity_error", f"session metadata unreadable: {exc}") from exc
    if not isinstance(meta, dict):
        raise ToolError("session_integrity_error", "session metadata must be an object")
    total_bytes = int(meta.get("total_response_bytes", 0))
    exempt_bytes = int(meta.get("budget_exempt_response_bytes", 0))
    return {
        "max_session_bytes": int(meta.get("max_session_bytes", DEFAULT_SESSION_MAX_BYTES)),
        "max_session_calls": int(meta.get("max_session_calls", DEFAULT_SESSION_MAX_CALLS)),
        "total_response_bytes": total_bytes,
        "budget_exempt_response_bytes": exempt_bytes,
        "budgeted_response_bytes": total_bytes - exempt_bytes,
        "tool_call_count": int(meta.get("tool_call_count", 0)),
    }


def tool_session_call(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    extra = sorted(set(req) - SESSION_CALL_ALLOWED)
    if extra:
        raise ToolError(
            "invalid_input",
            f"session.call has unknown field(s): {', '.join(extra)}",
            details={
                "unknown_fields": extra,
                "allowed_fields": sorted(SESSION_CALL_ALLOWED),
                "expected_fields": ["session_id", "tool", "args", "session_dir"],
                "hint": "Put the target tool request object inside `args`; do not flatten it into the session.call request.",
                "example": {
                    "session_id": "demo-1",
                    "tool": "knowledge.search",
                    "args": {"kind": "clause", "query": "紫微"},
                },
            },
        )
    root = _session_root(req)
    session_id = _session_id(req)
    tool = _require_str(req, "tool")
    if tool not in REPLAYABLE_TOOLS:
        raise ToolError(
            "invalid_input",
            f"session.call only records replayable v0 tools: {sorted(REPLAYABLE_TOOLS)}",
        )
    args = req.get("args", {})
    if not isinstance(args, dict):
        raise ToolError(
            "invalid_input",
            "args must be a JSON object containing the target tool request",
            details={
                "field": "args",
                "expected_fields": ["session_id", "tool", "args", "session_dir"],
                "example": {
                    "session_id": session_id,
                    "tool": "knowledge.search",
                    "args": {"kind": "clause", "query": "紫微"},
                },
            },
        )
    args_hash = sha256_domain("session-args", args)
    # Make sure the session exists before executing the tool.
    session_dir, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    if not transcript_path.exists() or not metadata_path.exists():
        raise ToolError("invalid_input", f"session not found: {session_id}")
    # Validate chain/version before executing to avoid side effects on an invalid session.
    _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version, check_version=True
    )
    budget = _session_budget_snapshot(metadata_path)
    budget_exempt = tool == "evidence.validate"
    if budget["tool_call_count"] >= budget["max_session_calls"]:
        raise ToolError(
            "session_budget_exceeded",
            "session tool-call budget exhausted",
            details={"budget": budget, "projected_calls": 1},
        )
    sub_error: ToolError | None = None
    sub_result: dict[str, Any] | None = None
    try:
        sub_result = _dispatch(tool, args, version)
    except ToolError as err:
        sub_error = err
    if sub_error is None:
        assert sub_result is not None
        env = build_envelope(tool, sub_result, request=args, version=version)
        response_bytes = len(_dump_envelope(env).encode("utf-8")) + 1
        if not budget_exempt and budget["budgeted_response_bytes"] + response_bytes > budget["max_session_bytes"]:
            raise ToolError(
                "session_budget_exceeded",
                "session accumulated response byte budget exceeded",
                details={
                    "budget": budget,
                    "projected_response_bytes": response_bytes,
                    "projected_budgeted_bytes": budget["budgeted_response_bytes"] + response_bytes,
                    "budget_exempt": budget_exempt,
                },
            )
        evidence_ids = _collect_evidence_ids(sub_result)
        payload = {
            "tool": tool,
            "args": copy.deepcopy(args),
            "args_hash": args_hash,
            "request_hash": env["provenance"]["request_hash"],
            "ok": True,
            "result_hash": env["provenance"]["result_hash"],
            "response_bytes": response_bytes,
            "budget_exempt": budget_exempt,
            "evidence_ids": evidence_ids,
        }
        if tool == "evidence.validate":
            output_arg = args.get("output")
            payload["validation_receipt"] = {
                "evidence_id": sub_result.get("evidence_id"),
                "validation_hash": sub_result.get("validation_hash"),
                "output_hash": (
                    sha256_domain("structured-output", output_arg)
                    if isinstance(output_arg, dict) else None
                ),
            }
        event = _append_session_event(
            root, session_id, "tool_call", actor="tool", payload=payload, version=version
        )
        new_total = budget["total_response_bytes"] + response_bytes
        new_exempt = budget["budget_exempt_response_bytes"] + (response_bytes if budget_exempt else 0)
        return {
            "session_id": session_id,
            "event": {
                "seq": event["seq"],
                "event_hash": event["event_hash"],
                "event_type": "tool_call",
            },
            "budget": {
                **budget,
                "total_response_bytes": new_total,
                "budget_exempt_response_bytes": new_exempt,
                "budgeted_response_bytes": new_total - new_exempt,
                "tool_call_count": budget["tool_call_count"] + 1,
            },
            "tool_response": env,
        }
    # Record a failed subtool call as an explicit receipt too (counts toward budget).
    err = sub_error
    error_envelope = build_error_envelope(tool, err, request=args, version=version)
    response_bytes = len(_dump_envelope(error_envelope).encode("utf-8")) + 1
    if not budget_exempt and budget["budgeted_response_bytes"] + response_bytes > budget["max_session_bytes"]:
        raise ToolError(
            "session_budget_exceeded",
            "session accumulated response byte budget exceeded",
            details={
                "budget": budget,
                "projected_response_bytes": response_bytes,
                "projected_budgeted_bytes": budget["budgeted_response_bytes"] + response_bytes,
                "budget_exempt": budget_exempt,
            },
        ) from err
    payload = {
        "tool": tool,
        "args": copy.deepcopy(args),
        "args_hash": args_hash,
        "ok": False,
        "error_code": err.code,
        "error_message": err.message,
        "result_hash": _error_result_hash(tool, err, version),
        "response_bytes": response_bytes,
        "budget_exempt": budget_exempt,
        "evidence_ids": [],
    }
    if tool == "evidence.validate" and err.code == "validation_failed" and isinstance(err.details, dict):
        raw_errors = err.details.get("errors")
        raw_hints = err.details.get("schema_hints")
        error_samples = [
            str(item) for item in raw_errors[:3]
        ] if isinstance(raw_errors, list) else []
        schema_hints = [
            str(item) for item in raw_hints[:5]
        ] if isinstance(raw_hints, list) else []
        payload["error_summary"] = {
            "error_count": len(raw_errors) if isinstance(raw_errors, list) else 0,
            "error_samples": error_samples,
            "schema_hint_count": len(raw_hints) if isinstance(raw_hints, list) else 0,
            "schema_hints": schema_hints,
        }
    event = _append_session_event(
        root, session_id, "tool_call", actor="tool", payload=payload, version=version
    )
    details = err.details if isinstance(err.details, dict) else {"cause": err.details}
    details = dict(details)
    details["session_event"] = {"seq": event["seq"], "event_hash": event["event_hash"]}
    raise ToolError(err.code, err.message, details=details, exit_code=err.exit_code) from err


SESSION_RECORD_ALLOWED = {"session_id", "session_dir", "event_type", "payload", "actor"}


def tool_session_record(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    extra = sorted(set(req) - SESSION_RECORD_ALLOWED)
    if extra:
        raise ToolError(
            "invalid_input",
            f"session.record has unknown field(s): {', '.join(extra)}",
            details={
                "unknown_fields": extra,
                "allowed_fields": sorted(SESSION_RECORD_ALLOWED),
                "expected_fields": ["session_id", "event_type", "payload", "actor"],
                "hint": "Put the recorded event fields (summary, hypothesis_id, validated_output_ref, etc.) inside `payload`.",
                "example": {
                    "session_id": "demo-1",
                    "event_type": "note",
                    "payload": {"summary": "external tool call disclosure", "external_tool_calls": {"knowledge.search": 1}},
                },
            },
        )
    root = _session_root(req)
    session_id = _session_id(req)
    event_type = _require_str(req, "event_type").strip().lower()
    if event_type not in SESSION_RECORD_TYPES:
        raise ToolError(
            "invalid_input",
            f"event_type must be one of {sorted(SESSION_RECORD_TYPES)}",
        )
    payload = req.get("payload")
    if not isinstance(payload, dict):
        raise ToolError(
            "invalid_input",
            "payload must be a JSON object",
            details={
                "field": "payload",
                "expected_fields": ["session_id", "event_type", "payload", "actor"],
                "example": {
                    "session_id": session_id,
                    "event_type": "note",
                    "payload": {"summary": "external tool call disclosure", "external_tool_calls": {"knowledge.search": 1}},
                },
            },
        )
    actor = req.get("actor", "agent")
    if actor not in {"agent", "owner"}:
        raise ToolError("invalid_input", "actor must be agent or owner")
    if event_type in {"hypothesis", "revision"}:
        hid = payload.get("hypothesis_id") or payload.get("id")
        if not isinstance(hid, str) or not hid.strip():
            raise ToolError("invalid_input", f"{event_type} payload requires non-empty hypothesis_id")
        if event_type == "hypothesis":
            status = payload.get("status")
            if status not in HYPOTHESIS_STATUSES:
                raise ToolError(
                    "invalid_input",
                    f"hypothesis status must be one of {sorted(HYPOTHESIS_STATUSES)}",
                )
        elif payload.get("status") is not None and payload.get("status") not in HYPOTHESIS_STATUSES:
            raise ToolError(
                "invalid_input",
                f"revision status must be one of {sorted(HYPOTHESIS_STATUSES)}",
            )
    if event_type == "evidence":
        ev_id = payload.get("evidence_id")
        if not isinstance(ev_id, str) or not ev_id.startswith("evidence:"):
            raise ToolError("invalid_input", "evidence payload requires an evidence_id starting with 'evidence:'")
    if event_type == "note" and "external_tool_calls" in payload:
        _normalized_external, external_errors = _parse_external_tool_calls(payload.get("external_tool_calls"))
        if external_errors:
            raise ToolError(
                "invalid_input",
                "invalid external_tool_calls declaration: " + "; ".join(external_errors),
                details={"errors": external_errors},
            )
    session_dir, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    if not transcript_path.exists() or not metadata_path.exists():
        raise ToolError("invalid_input", f"session not found: {session_id}")
    events, _meta = _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version, check_version=True
    )
    known = _existing_evidence_ids(events)
    if event_type == "evidence":
        known.add(str(payload["evidence_id"]))
    if event_type in {"hypothesis", "revision"}:
        referenced = set(_collect_referenced_evidence_ids(payload))
        missing = sorted(referenced - known)
        if missing:
            raise ToolError(
                "missing_evidence",
                f"record references unknown evidence ID(s): {missing}",
                details={"missing_evidence": missing, "event_type": event_type},
            )
    if event_type == "final_analysis":
        receipts = _validation_receipts_from_events(events)
        if not receipts:
            raise ToolError(
                "validation_ordering",
                "final_analysis requires a prior successful evidence.validate call",
                details={"event_type": "final_analysis", "session_id": session_id},
            )
        if _match_final_analysis_ref(payload, receipts) is None:
            raise ToolError(
                "invalid_input",
                "final_analysis requires validated_output_ref matching a prior evidence.validate receipt (or full validated output)",
                details={
                    "event_type": "final_analysis",
                    "expected_fields": ["validated_output_ref", "output|validated_output"],
                    "receipt_evidence_ids": [
                        r.get("evidence_id") for r in receipts if r.get("evidence_id")
                    ],
                },
            )
    event = _append_session_event(
        root, session_id, event_type, actor=str(actor), payload=payload, version=version
    )
    return {
        "session_id": session_id,
        "event": {
            "seq": event["seq"],
            "event_hash": event["event_hash"],
            "event_type": event_type,
        },
    }


SESSION_READ_ALLOWED = {"session_id", "session_dir", "event_type", "seq_from", "seq_to"}


def tool_session_get(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, SESSION_READ_ALLOWED)
    root = _session_root(req)
    session_id = _session_id(req)
    session_dir, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    events, _meta = _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version, check_version=False
    )
    event_type = req.get("event_type")
    if event_type is not None:
        if not isinstance(event_type, str) or event_type not in SESSION_EVENT_TYPES:
            raise ToolError("invalid_input", f"invalid event_type filter: {event_type!r}")
    seq_from = _optional_int(req, "seq_from")
    seq_to = _optional_int(req, "seq_to")
    filtered = [
        copy.deepcopy(e) for e in events
        if (event_type is None or e.get("event_type") == event_type)
        and (seq_from is None or int(e.get("seq", 0)) >= seq_from)
        and (seq_to is None or int(e.get("seq", 0)) <= seq_to)
    ]
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return {
        "session_id": session_id,
        "transcript_path": str(transcript_path),
        "metadata": metadata,
        "budget": {
            "max_session_bytes": metadata.get("max_session_bytes", DEFAULT_SESSION_MAX_BYTES),
            "max_session_calls": metadata.get("max_session_calls", DEFAULT_SESSION_MAX_CALLS),
            "total_response_bytes": metadata.get("total_response_bytes", 0),
            "budget_exempt_response_bytes": metadata.get("budget_exempt_response_bytes", 0),
            "budgeted_response_bytes": metadata.get(
                "budgeted_response_bytes",
                metadata.get("total_response_bytes", 0) - metadata.get("budget_exempt_response_bytes", 0),
            ),
            "tool_call_count": metadata.get("tool_call_count", 0),
        },
        "event_count": len(events),
        "returned_count": len(filtered),
        "head_hash": events[-1].get("event_hash"),
        "events": filtered,
    }


SESSION_VERIFY_ALLOWED = {"session_id", "session_dir", "require_final"}


def tool_session_verify(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, SESSION_VERIFY_ALLOWED)
    root = _session_root(req)
    session_id = _session_id(req)
    require_final = req.get("require_final", False)
    if not isinstance(require_final, bool):
        raise ToolError("invalid_input", "require_final must be a boolean")
    session_dir, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    events, meta = _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version,
        check_version=True, require_final=require_final,
    )
    counts: dict[str, int] = {}
    for event in events:
        et = str(event.get("event_type"))
        counts[et] = counts.get(et, 0) + 1
    return {
        "valid": True,
        "session_id": session_id,
        "transcript_path": str(transcript_path),
        "event_count": len(events),
        "head_hash": meta["head_hash"],
        "event_type_counts": {k: counts[k] for k in sorted(counts)},
        "evidence_id_count": len(_existing_evidence_ids(events)),
        "final_analysis_present": bool(counts.get("final_analysis")),
        "validated_output_refs": _final_analysis_audit(events)["entries"],
        "validated_output_ref_present": _final_analysis_audit(events)["validated_output_ref_present"],
        "validated_output_ref_valid": _final_analysis_audit(events)["validated_output_ref_valid"],
        "external_tool_calls_declared": _external_tool_calls_declared(events),
        "budget": {
            "max_session_bytes": meta.get("max_session_bytes"),
            "max_session_calls": meta.get("max_session_calls"),
            "total_response_bytes": meta.get("total_response_bytes"),
            "budget_exempt_response_bytes": meta.get("budget_exempt_response_bytes"),
            "budgeted_response_bytes": meta.get("budgeted_response_bytes"),
            "tool_call_count": meta.get("tool_call_count"),
        },
        "version_hash": version_hash(version),
    }


SESSION_REPLAY_ALLOWED = {"session_id", "session_dir"}


def tool_session_replay(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, SESSION_REPLAY_ALLOWED)
    root = _session_root(req)
    session_id = _session_id(req)
    session_dir, transcript_path, metadata_path, _lock = _session_paths(root, session_id)
    events, _meta = _validate_transcript(
        transcript_path, metadata_path, session_id=session_id, version=version, check_version=True
    )
    results: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    for event in events:
        if event.get("event_type") != "tool_call":
            continue
        seq = int(event["seq"])
        payload = event.get("payload") or {}
        tool = str(payload.get("tool") or "")
        args = payload.get("args")
        recorded_hash = payload.get("result_hash")
        recorded_ok = payload.get("ok", True)
        recorded_evidence = list(payload.get("evidence_ids") or [])
        if not isinstance(args, dict):
            mismatches.append({"seq": seq, "tool": tool, "error": "recorded args missing or not an object"})
            continue
        try:
            result = _dispatch(tool, args, version)
            env = build_envelope(tool, result, request=args, version=version)
            actual_ok = True
            actual_hash = env["provenance"]["result_hash"]
            actual_evidence = _collect_evidence_ids(result)
            actual_error = None
        except ToolError as err:
            actual_ok = False
            actual_hash = _error_result_hash(tool, err, version)
            actual_evidence = []
            actual_error = err.code
        matched = (
            bool(recorded_ok) == actual_ok
            and recorded_hash == actual_hash
            and recorded_evidence == actual_evidence
        )
        entry = {
            "seq": seq,
            "tool": tool,
            "matched": matched,
            "expected_result_hash": recorded_hash,
            "actual_result_hash": actual_hash,
            "expected_evidence_ids": recorded_evidence,
            "actual_evidence_ids": actual_evidence,
        }
        if actual_error is not None:
            entry["actual_error_code"] = actual_error
        results.append(entry)
        if not matched:
            mismatches.append(entry)
    replay_hash = sha256_domain(
        "session-replay",
        {
            "session_id": session_id,
            "results": [
                {
                    "seq": r["seq"],
                    "tool": r["tool"],
                    "matched": r["matched"],
                    "actual_result_hash": r["actual_result_hash"],
                }
                for r in results
            ],
        },
    )
    if mismatches:
        raise ToolError(
            "replay_mismatch",
            f"session replay mismatch in {len(mismatches)} tool call(s)",
            details={"session_id": session_id, "mismatches": mismatches, "results": results},
        )
    return {
        "verified": True,
        "session_id": session_id,
        "event_count": len(events),
        "replayed_call_count": len(results),
        "results": results,
        "replay_hash": replay_hash,
    }


# ---------------------------------------------------------------------------
# evidence.validate
# ---------------------------------------------------------------------------


def _citation_items(value: Any) -> list[str]:
    if isinstance(value, str):
        text = value
    elif isinstance(value, list):
        out: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ToolError("invalid_input", "citation entries must be strings")
            out.extend(_citation_items(item))
        return out
    else:
        raise ToolError("invalid_input", "citation must be a string or list of strings")
    bracketed = re.findall(r"\[([^\[\]]+)\]", text)
    chunks = bracketed if bracketed else [text]
    out: list[str] = []
    for chunk in chunks:
        for part in chunk.split(";"):
            item = part.strip()
            if item:
                out.append(item)
    return out


def _validate_citation(
    item: str,
    ctx: dict[str, Any],
) -> str | None:
    if "/" in item:
        pieces = [p.strip() for p in item.split("/")]
        if len(pieces) != 2 or not pieces[0] or not pieces[1]:
            return f"invalid citation format [{item}]"
        eid, cid = pieces
        if eid in ctx["quarantined_entry_ids"]:
            return f"citation references quarantined entry {eid}"
        entry = ctx["entries_by_id"].get(eid)
        if entry is None:
            return f"unknown entry_id in citation: {eid}"
        valid_claims = {
            str(p.get("claim_id")) for p in (entry.get("passages") or [])
            if isinstance(p, dict) and p.get("claim_id")
        }
        if cid not in valid_claims:
            return f"claim_id {cid} does not belong to entry {eid}"
        return None
    if item in ctx["quarantined_assertion_ids"] or item in ctx["quarantined_entry_ids"]:
        return f"citation references quarantined id {item}"
    if item in ctx["rules_by_id"]:
        return None
    if item in ctx["assertion_ids"]:
        return None
    if item in ctx["claims_by_id"]:
        return None
    if item in ctx["quarantined_rule_ids"]:
        return f"citation references quarantined rule {item}"
    if item in ctx["clause_ids"]:
        return None
    return f"unknown citation id: {item}"


def _extract_evidence_ref(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("evidence_id", "id"):
            if isinstance(value.get(key), str):
                return value[key]
    return None


def _validation_schema_hints(errors: list[str]) -> list[str]:
    """Deterministic shape-fix hints derived from validation error messages."""
    joined = [str(err).lower() for err in errors]
    rules: list[tuple[Any, str]] = [
        (
            lambda e: "provenance object" in e or "missing provenance" in e,
            "provenance: every chart_facts/source_premises item requires a non-empty "
            "JSON object, e.g. {\"chart_hash\":\"sha256:chart:...\"} or "
            "{\"work\":\"SZ\",\"entry_id\":\"...\"}; a plain string is rejected.",
        ),
        (
            lambda e: "unknowns[" in e and ("unknown object" in e or "unknown must" in e or "empty unknown" in e),
            "unknowns: each entry must be a non-empty string or an object with at least "
            "one non-empty `id`/`description`/`text`/`unknown` field, e.g. "
            "{\"description\":\"birth-time precision unknown\"}.",
        ),
        (
            lambda e: "insufficient status requires non-empty missing_evidence" in e,
            "hypotheses: a hypothesis with status=\"insufficient\" requires a non-empty "
            "`missing_evidence` list, e.g. \"missing_evidence\":[\"evidence or date still missing\"].",
        ),
        (
            lambda e: any(token in e for token in (
                "premise_ids", "evidence_ids", "references", "supporting_evidence",
                "counter_evidence", "unknown evidence id", "invalid reference entry",
            )),
            "evidence references: inferences need a non-empty `premise_ids` (or "
            "`evidence_ids`/`references`) list, and hypotheses need `supporting_evidence`/"
            "`counter_evidence` lists; each entry is a declared evidence ID string or "
            "{\"evidence_id\":\"evidence:...\",\"sub_feature\":\"...\"} object.",
        ),
        (
            lambda e: any(token in e for token in (
                "citation", "claim_id", "unknown entry_id",
            )),
            "citations: source_premises require canonical citations as a string or list of "
            "strings: [entry_id/claim_id] (claim must belong to the entry, non-quarantined) "
            "or [rule_id] for an existing non-quarantined rule.",
        ),
        (
            lambda e: any(token in e for token in (
                "missing falsifiers", "next_evidence_queries", "competing_hypotheses",
            )),
            "hypotheses: each hypothesis requires non-empty `falsifiers` and "
            "`next_evidence_queries` lists plus a `competing_hypotheses` list.",
        ),
        (
            lambda e: any(token in e for token in (
                "missing review_status", "missing premise/statement/quotation",
            )),
            "source_premises: each premise requires non-empty `review_status` and premise text "
            "(`premise`/`statement`/`summary`/`quotation`/`quote_or_summary`/`excerpt`/`text`/"
            "`content` or a semantic caveat/use note).",
        ),
        (
            lambda e: "timing_windows" in e,
            "timing_windows: provide a non-empty list; each window needs `window_id`/`id`, "
            "`window`/`label`/`timeframe`, non-empty `layers`, declared `evidence_ids`, "
            "`conditions`, `counter_examples`, `falsifiers`, allowed `status`; monthly "
            "windows need `solar_date_range` basis lunar_month; daily windows need "
            "`solar_date_range` basis lunar_day (start=end, day_count=1, lunar_day, leap); "
            "hourly windows need both lunar_day `solar_date_range` and `time_range` "
            "{start,end: HH:MM}; non-hourly windows omit/null `time_range`.",
        ),
        (
            lambda e: any(token in e for token in (
                "background-only", "broad_rule_acknowledgement", "acknowledges_broad_ambiguity",
                "high-ambiguity broad rule",
            )),
            "broad-rule guardrail: high-ambiguity/background_only broad rule citations require "
            "recorded semantic_review plus broad_rule_acknowledgement text or "
            "semantic_review.acknowledges_broad_ambiguity=true; a premise citing only "
            "background-only broad rule(s) cannot be an inference premise or hypothesis "
            "supporting_evidence without a specific rule/entry/clause/assertion citation.",
        ),
        (
            lambda e: "duplicate evidence id" in e,
            "duplicate evidence_id: each chart_facts/source_premises/inferences item needs "
            "its own unique `evidence_id`; provenance.state_hash/chart_hash may repeat. Use "
            "distinct derived IDs such as evidence:chartfact:natal-palace-01-ming for each "
            "palace fact instead of reusing the state evidence_id.",
        ),
        (
            lambda e: any(token in e for token in (
                "missing evidence_id/id", "duplicate evidence id", "item must be an object",
                "layer ", "missing required layer",
            )),
            "layers/IDs: provide chart_facts/source_premises/inferences/hypotheses/"
            "timing_windows/unknowns lists; each evidence-layer item is an object with a "
            "unique non-empty `evidence_id` (chart_facts/source_premises/inferences) or "
            "`hypothesis_id`/`window_id`.",
        ),
        (
            lambda e: any(token in e for token in (
                "at least two", "distinct directions", "status must be one of",
                "hypothesis_id", "insufficient_hypotheses",
            )),
            "hypotheses: supply at least two distinguishable hypotheses with unique "
            "`hypothesis_id`, `direction`, valid `status` (conditional/contested/weakened/"
            "insufficient), and status-appropriate `supporting_evidence`.",
        ),
        (
            lambda e: any(token in e for token in (
                "forbidden fixed-prediction field", "forbidden fixed-prediction",
            )),
            "output: remove fixed-prediction fields (`verdict`, `destiny`, "
            "`exact_prediction`, `prediction_accuracy`, `accuracy`); use conditional "
            "directions, conditions, falsifiers and unknowns instead.",
        ),
        (
            lambda e: any(token in e for token in (
                "semantic_review", "source_premises",
            )) and any(token in e for token in (
                "semantic_review", "semantic review",
            )),
            "semantic_review: record a per-premise semantic review on source_premises, "
            "e.g. {\"status\":\"accepted|rejected|needs_review\",\"note\":\"reason\","
            "\"review_mode\":\"self|independent_agent|owner|human_expert\"}; "
            "or keep non-empty condition_match_review/application_note text. Required when a "
            "source premise has a structural condition_match=matched; rejected premises cannot "
            "be cited in hypothesis supporting_evidence or inference references.",
        ),
        (
            lambda e: any(token in e for token in (
                "chart_scenarios", "event_use_policy", "scenario_id", "scenario",
            )),
            "birth-time guardrail: when birth time is uncertain, add optional `chart_scenarios` "
            "(non-empty list; each has unique scenario_id/id, birth_time/birth_input/time/label "
            "text, status candidate|excluded|confirmed|needs_confirmation, optional evidence_ids) "
            "plus non-empty `event_use_policy` text; never use retrospective events to select or "
            "prove a chart.",
        ),
    ]
    hints: list[str] = []
    for predicate, hint in rules:
        if any(predicate(e) for e in joined) and hint not in hints:
            hints.append(hint)
    return hints


SEMANTIC_REVIEW_STATUSES = {"accepted", "rejected", "needs_review"}
SEMANTIC_REVIEW_MODES = {"self", "independent_agent", "owner", "human_expert", "unspecified"}
SCENARIO_STATUSES = {"candidate", "excluded", "confirmed", "needs_confirmation"}
SEMANTIC_REVIEW_TEXT_KEYS = (
    "note", "reason", "rationale", "notes", "statement", "text", "rejection_reason",
)
SEMANTIC_REVIEW_NOTE_KEYS = (
    "condition_match_review", "application_note", "semantic_caveat_handling",
    "semantic_caveat", "use",
)
BIRTH_TIME_UNCERTAINTY_TOKENS = (
    "出生時辰精度", "時辰精度", "出生時辰未", "時辰不明", "時辰未定",
    "時辰不確定", "出生時間不確定", "出生時間未定", "出生時間精度",
    "時辰交界", "時辰邊界", "日光節約", "夏令時間", "branch-only",
    "branch only", "birth-time uncertainty", "birth time uncertain",
    "birth time unknown", "time-of-birth uncertain", "near a shichen boundary",
    "near shichen boundary", "dst-sensitive", "ambiguous birth time",
)
_BIRTH_TIME_TOKEN_NEGATION_PATTERNS = (
    re.compile(
        r"(?:並非|并非|而非|不是|沒有|没有|無|未|非|不)\s*"
        r"(?:鄰近|邻近|位於|位于|屬於|属于|属於|在|是|為|为)?\s*$"
    ),
    re.compile(
        r"(?:isn't|aren't|is not|are not|not|no|never|non|without)\s*"
        r"(?:(?:near|at|on|a|an|the|in|is|are|be|considered|marked|treated|as)\s*)*$",
        re.IGNORECASE,
    ),
)


def _birth_time_token_negated(text: str, index: int) -> bool:
    """True when a matched uncertainty token is preceded by a negating phrase."""
    prefix = text[max(0, index - 24):index]
    return any(pattern.search(prefix) for pattern in _BIRTH_TIME_TOKEN_NEGATION_PATTERNS)


def _has_unnegated_birth_token(text: str, token: str) -> bool:
    needle = token.lower()
    start = 0
    while True:
        idx = text.find(needle, start)
        if idx < 0:
            return False
        if not _birth_time_token_negated(text, idx):
            return True
        start = idx + max(1, len(needle))


def _find_condition_match(value: Any) -> dict[str, Any] | None:
    """Find a condition_match dict at top level or nested source-premise metadata."""
    if isinstance(value, dict):
        cm = value.get("condition_match")
        if isinstance(cm, dict):
            return cm
        for key in ("provenance", "metadata", "source", "meta"):
            if key in value:
                found = _find_condition_match(value[key])
                if found is not None:
                    return found
        for key, nested in value.items():
            if key in {"semantic_review", "condition_match"}:
                continue
            if isinstance(nested, (dict, list)):
                found = _find_condition_match(nested)
                if found is not None:
                    return found
    elif isinstance(value, list):
        for item in value:
            found = _find_condition_match(item)
            if found is not None:
                return found
    return None


def _condition_match_is_matched(cm: Any) -> bool:
    return isinstance(cm, dict) and (
        cm.get("status") == "matched" or cm.get("matched") is True
    )


def _has_review_provenance(obj: dict[str, Any]) -> bool:
    prov = obj.get("review_provenance")
    if isinstance(prov, str):
        return bool(prov.strip())
    if isinstance(prov, dict):
        return bool(prov)
    reviewer = obj.get("reviewer")
    return isinstance(reviewer, str) and bool(reviewer.strip())


def _semantic_review_fields(item: dict[str, Any]) -> tuple[str | None, bool, bool, str]:
    """Return (status, recorded_note, explicitly_rejected, review_mode) from a semantic review."""
    sr = item.get("semantic_review")
    status: str | None = None
    recorded = False
    rejected = False
    mode = "unspecified"
    if isinstance(sr, str):
        recorded = bool(sr.strip())
        low = sr.strip().lower()
        rejected = "reject" in low
    elif isinstance(sr, dict):
        raw_status = sr.get("status")
        if isinstance(raw_status, str) and raw_status.strip():
            status = raw_status.strip()
            low = status.lower()
            rejected = "reject" in low or "not_supported" in low or "not supported" in low
        rejected = rejected or sr.get("rejected_condition_match") is True
        raw_mode = sr.get("review_mode")
        if isinstance(raw_mode, str) and raw_mode.strip():
            mode = raw_mode.strip().lower()
        recorded = any(
            isinstance(sr.get(key), str) and sr.get(key).strip()
            for key in SEMANTIC_REVIEW_TEXT_KEYS
        )
    if not recorded:
        recorded = any(
            isinstance(item.get(key), str) and item.get(key).strip()
            for key in SEMANTIC_REVIEW_NOTE_KEYS
        )
    if mode == "unspecified" and isinstance(item.get("review_mode"), str) and item.get("review_mode").strip():
        mode = str(item["review_mode"]).strip().lower()
    return status, recorded, rejected, mode


def _semantic_review_summary(output: dict[str, Any]) -> dict[str, Any]:
    premises = output.get("source_premises") if isinstance(output.get("source_premises"), list) else []
    structural_match_ids: list[str] = []
    recorded_review_ids: list[str] = []
    reviewed_structural_match_ids: list[str] = []
    unreviewed_ids: list[str] = []
    rejected_ids: list[str] = []
    needs_review_ids: list[str] = []
    status_counts: dict[str, int] = {}
    mode_counts: dict[str, int] = {}
    unspecified_mode_ids: list[str] = []
    for idx, premise in enumerate(premises):
        if not isinstance(premise, dict):
            continue
        eid = str(
            premise.get("evidence_id") or premise.get("id") or f"source_premises[{idx}]"
        )
        status, recorded, explicitly_rejected, mode = _semantic_review_fields(premise)
        if recorded:
            recorded_review_ids.append(eid)
            mode_counts[mode] = mode_counts.get(mode, 0) + 1
            if mode == "unspecified":
                unspecified_mode_ids.append(eid)
        if status:
            status_key = status.lower()
            status_counts[status_key] = status_counts.get(status_key, 0) + 1
        if explicitly_rejected:
            rejected_ids.append(eid)
        if status and "need" in status.lower() and "reject" not in status.lower():
            needs_review_ids.append(eid)
        structural_match = _condition_match_is_matched(_find_condition_match(premise))
        if structural_match:
            structural_match_ids.append(eid)
            if recorded:
                reviewed_structural_match_ids.append(eid)
            else:
                unreviewed_ids.append(eid)
    warnings: list[str] = []
    if unreviewed_ids:
        warnings.append(
            f"{len(unreviewed_ids)} structurally matched source premise(s) lack a recorded "
            "semantic review note; structural condition_match=matched is not semantic support."
        )
    if rejected_ids:
        warnings.append(
            f"{len(rejected_ids)} source premise(s) record semantic_review=rejected; "
            "do not cite them as supporting premises or inference evidence."
        )
    if unspecified_mode_ids:
        warnings.append(
            f"{len(unspecified_mode_ids)} recorded semantic review(s) lack review_mode and "
            "are labelled 'unspecified' (not human-expert review)."
        )
    return {
        "status": "human_review_required",
        "requires_human_review": True,
        "machine_verified": False,
        "source_premises_total": len(premises),
        "recorded_review_count": len(recorded_review_ids),
        "reviewed_structural_match_count": len(reviewed_structural_match_ids),
        "semantic_review_status_counts": {
            k: status_counts[k] for k in sorted(status_counts)
        },
        "semantic_review_mode_counts": {
            k: mode_counts[k] for k in sorted(mode_counts)
        },
        "unspecified_review_mode_ids": unspecified_mode_ids,
        "structural_match_count": len(structural_match_ids),
        "unreviewed_structural_match_ids": unreviewed_ids,
        "rejected_semantic_review_ids": rejected_ids,
        "needs_review_ids": needs_review_ids,
        "warnings": warnings,
        "note": (
            "Machine validation cannot verify semantic entailment; record per-premise "
            "semantic_review status/note/review_mode (or condition_match_review text) and keep "
            "human ownership of semantic support decisions. recorded_review_count counts all "
            "source premises with recorded review text; reviewed_structural_match_count counts "
            "structurally matched premises with recorded review. Legacy reviews without "
            "review_mode are labelled 'unspecified', never human_expert."
        ),
    }


def _event_use_policy_text(policy: Any) -> str | None:
    if isinstance(policy, str) and policy.strip():
        return policy.strip()
    if isinstance(policy, dict):
        for key in ("policy", "text", "statement", "rule", "description"):
            if isinstance(policy.get(key), str) and policy[key].strip():
                return policy[key].strip()
    return None


def _birth_time_uncertainty_detected(output: dict[str, Any]) -> tuple[bool, list[str]]:
    markers: list[str] = []
    context = output.get("context") if isinstance(output.get("context"), dict) else {}
    for key in ("birth_time_confidence", "birth_time_basis", "time_basis"):
        val = context.get(key)
        if isinstance(val, str) and val.strip():
            low = val.lower()
            if any(
                _has_unnegated_birth_token(low, token)
                for token in (
                    "unknown", "date_only", "approx", "estimated", "branch",
                    "uncertain", "不詳", "未知", "不確定",
                )
            ):
                markers.append(f"context.{key}={val}")
    text = json.dumps(output, ensure_ascii=False).lower()
    for token in BIRTH_TIME_UNCERTAINTY_TOKENS:
        if _has_unnegated_birth_token(text, token):
            markers.append(token)
    unique = sorted(set(markers))
    return bool(unique), unique


def _birth_time_guardrail(output: dict[str, Any]) -> dict[str, Any]:
    uncertain, markers = _birth_time_uncertainty_detected(output)
    raw_scenarios = output.get("chart_scenarios")
    scenarios_present = isinstance(raw_scenarios, list) and bool(raw_scenarios)
    statuses: dict[str, int] = {}
    if isinstance(raw_scenarios, list):
        for scenario in raw_scenarios:
            if isinstance(scenario, dict):
                key = str(scenario.get("status") or "unknown")
                statuses[key] = statuses.get(key, 0) + 1
    policy_present = _event_use_policy_text(output.get("event_use_policy")) is not None
    warnings: list[str] = []
    if uncertain and not scenarios_present:
        warnings.append(
            "Birth-time uncertainty detected but no structured `chart_scenarios` layer was "
            "provided; list alternative chart scenarios explicitly and require birth-record "
            "confirmation."
        )
    if uncertain and not policy_present:
        warnings.append(
            "Birth-time uncertainty detected but no `event_use_policy` was provided; state "
            "that retrospective life events are illustrative/falsifier prompts only, never "
            "chart-selection proof or accuracy labels."
        )
    if scenarios_present and not policy_present:
        warnings.append(
            "`chart_scenarios` is present without a non-empty `event_use_policy`."
        )
    return {
        "status": "warning" if warnings else ("structured" if scenarios_present and policy_present else "not_required"),
        "uncertainty_detected": uncertain,
        "uncertainty_markers": markers[:10],
        "scenario_layer_present": scenarios_present,
        "scenario_count": len(raw_scenarios) if isinstance(raw_scenarios, list) else 0,
        "scenario_statuses": {k: statuses[k] for k in sorted(statuses)},
        "event_use_policy_present": policy_present,
        "requires_structured_scenarios": uncertain,
        "requires_event_use_policy": uncertain or scenarios_present,
        "warnings": warnings,
        "note": (
            "Guardrail visibility only; never select or prove a chart from retrospective "
            "event fit. Human confirmation of birth record remains required."
        ),
    }


EVIDENCE_VALIDATE_ALLOWED = {"output"}
TIME_RANGE_RE = re.compile(r"^(?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)$")


def _has_broad_rule_acknowledgement(item: dict[str, Any]) -> bool:
    if item.get("acknowledges_broad_ambiguity") is True:
        return True
    for key in ("broad_rule_acknowledgement", "ambiguity_acknowledgement"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return True
    sr = item.get("semantic_review")
    if isinstance(sr, dict):
        if sr.get("acknowledges_broad_ambiguity") is True:
            return True
        for key in ("broad_rule_acknowledgement", "ambiguity_acknowledgement"):
            value = sr.get(key)
            if isinstance(value, str) and value.strip():
                return True
    return False


def _validate_daily_solar_range(solar: Any, label: str, errors: list[str]) -> None:
    if not isinstance(solar, dict):
        errors.append(f"{label}: daily window requires solar_date_range object with basis lunar_day")
        return
    if not all(isinstance(solar.get(k), str) and solar.get(k).strip() for k in ("start", "end")):
        errors.append(f"{label}: daily solar_date_range requires start/end strings")
    elif solar.get("start") != solar.get("end"):
        errors.append(f"{label}: daily solar_date_range requires start == end (one lunar day)")
    if not isinstance(solar.get("day_count"), int) or isinstance(solar.get("day_count"), bool) or solar.get("day_count") != 1:
        errors.append(f"{label}: daily solar_date_range requires integer day_count == 1")
    if not isinstance(solar.get("lunar_month"), int) or isinstance(solar.get("lunar_month"), bool):
        errors.append(f"{label}: daily solar_date_range requires integer lunar_month")
    if not isinstance(solar.get("lunar_day"), int) or isinstance(solar.get("lunar_day"), bool):
        errors.append(f"{label}: daily solar_date_range requires integer lunar_day")
    if not isinstance(solar.get("leap"), bool):
        errors.append(f"{label}: daily solar_date_range requires boolean leap")
    if solar.get("basis") != "lunar_day":
        errors.append(f"{label}: daily solar_date_range basis must be 'lunar_day'")


def _validate_time_range(time_range: Any, label: str, errors: list[str]) -> None:
    if not isinstance(time_range, dict):
        errors.append(f"{label}: hourly window requires time_range object with start/end HH:MM")
        return
    start, end = time_range.get("start"), time_range.get("end")
    ok_start = isinstance(start, str) and bool(TIME_RANGE_RE.fullmatch(start))
    ok_end = isinstance(end, str) and bool(TIME_RANGE_RE.fullmatch(end))
    if not ok_start or not ok_end:
        errors.append(f"{label}: time_range requires start/end strings in HH:MM (or 24:00)")
    elif start >= end:
        errors.append(f"{label}: time_range requires start earlier than end")
    if "branch" in time_range and time_range.get("branch") not in BRANCHES:
        errors.append(f"{label}: time_range branch must be one of {BRANCHES}")
    if "basis" in time_range and time_range.get("basis") not in {"shichen_table", "explicit"}:
        errors.append(f"{label}: time_range basis must be 'shichen_table' or 'explicit'")


def tool_evidence_validate(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, EVIDENCE_VALIDATE_ALLOWED)
    output = req.get("output")
    if not isinstance(output, dict):
        raise ToolError("invalid_input", "output must be a JSON object")
    errors: list[str] = []
    machine_note = {
        "scope": "existence_format_provenance_only",
        "semantic_entailment": "not_verified_by_machine",
        "human_review_required": True,
        "note": (
            "Machine validation verifies layer structure, evidence ID presence, "
            "citation identity/provenance and required hypothesis fields only; "
            "it does not verify semantic entailment or correctness of reasoning."
        ),
    }
    for key in FORBIDDEN_QUANTIFIER_KEYS:
        if key in output:
            errors.append(f"output uses forbidden fixed-prediction field: {key}")
    required_layers = (
        "chart_facts", "source_premises", "inferences", "hypotheses",
        "timing_windows", "unknowns",
    )
    for layer in required_layers:
        if layer not in output:
            errors.append(f"output missing required layer: {layer}")
        elif not isinstance(output[layer], list):
            errors.append(f"output layer {layer} must be a list")
    if errors:
        raise ToolError(
            "validation_failed",
            f"structured evidence validation failed with {len(errors)} error(s)",
            details={
                "errors": errors,
                "machine_validation": machine_note,
                "schema_hints": _validation_schema_hints(errors),
            },
        )
    ctx = _knowledge_context()
    declared_ids: dict[str, str] = {}
    evidence_layer_ids: set[str] = set()
    inferred_refs: list[tuple[str, list[str]]] = []

    def _register(item: Any, layer: str, idx: int) -> str | None:
        if not isinstance(item, dict):
            errors.append(f"{layer}[{idx}]: item must be an object")
            return None
        item_id = item.get("evidence_id") or item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            errors.append(f"{layer}[{idx}]: missing evidence_id/id")
            return None
        if item_id in declared_ids:
            errors.append(f"{layer}[{idx}]: duplicate evidence id {item_id}")
        declared_ids[item_id] = layer
        if layer in {"chart_facts", "source_premises", "inferences"}:
            evidence_layer_ids.add(item_id)
        return item_id

    # chart_facts
    for idx, item in enumerate(output["chart_facts"]):
        _register(item, "chart_facts", idx)
        if isinstance(item, dict):
            prov = item.get("provenance")
            if not isinstance(prov, dict) or not prov:
                errors.append(f"chart_facts[{idx}]: missing provenance object")
            if not any(isinstance(item.get(k), str) and item.get(k).strip() for k in ("fact", "statement", "summary", "label", "text", "description")):
                errors.append(f"chart_facts[{idx}]: missing fact/statement/text")
    # source_premises
    citation_count = 0
    rejected_source_ids: set[str] = set()
    cited_broad_rule_ids: set[str] = set()
    cited_by_ambiguity: dict[str, set[str]] = {"low": set(), "medium": set(), "high": set()}
    source_premises_with_broad_rule_citations: set[str] = set()
    background_only_rule_ids: set[str] = set()
    acknowledged_background_only_rule_ids: set[str] = set()
    unacknowledged_background_only_rule_ids: set[str] = set()
    background_only_only_premise_ids: set[str] = set()
    for idx, item in enumerate(output["source_premises"]):
        premise_id = _register(item, "source_premises", idx)
        if not isinstance(item, dict):
            continue
        prov = item.get("provenance")
        if not isinstance(prov, dict) or not prov:
            errors.append(f"source_premises[{idx}]: missing provenance object")
        review_status = item.get("review_status")
        if not isinstance(review_status, str) or not review_status.strip():
            if isinstance(prov, dict):
                review_status = prov.get("review_status")
        if not isinstance(review_status, str) or not review_status.strip():
            errors.append(f"source_premises[{idx}]: missing review_status")
        if not any(
            isinstance(item.get(k), str) and item.get(k).strip()
            for k in (
                "premise", "statement", "summary", "quotation", "quote_or_summary",
                "excerpt", "text", "content", "semantic_caveat",
                "semantic_caveat_handling", "use",
            )
        ):
            errors.append(f"source_premises[{idx}]: missing premise/statement/quotation/text")
        sr = item.get("semantic_review")
        if sr is not None:
            if isinstance(sr, str):
                if not sr.strip():
                    errors.append(f"source_premises[{idx}]: semantic_review note must be non-empty")
            elif isinstance(sr, dict):
                sr_status = sr.get("status")
                if not isinstance(sr_status, str) or not sr_status.strip():
                    errors.append(
                        f"source_premises[{idx}]: semantic_review.status must be non-empty "
                        f"(recommended: {sorted(SEMANTIC_REVIEW_STATUSES)})"
                    )
                if "rejected_condition_match" in sr and not isinstance(sr.get("rejected_condition_match"), bool):
                    errors.append(
                        f"source_premises[{idx}]: semantic_review.rejected_condition_match must be boolean"
                    )
                if "review_mode" in sr:
                    mode = sr.get("review_mode")
                    if not isinstance(mode, str) or mode not in SEMANTIC_REVIEW_MODES:
                        errors.append(
                            f"source_premises[{idx}]: semantic_review.review_mode must be one of "
                            f"{sorted(SEMANTIC_REVIEW_MODES)}"
                        )
                    elif mode == "human_expert" and not _has_review_provenance(sr):
                        errors.append(
                            f"source_premises[{idx}]: semantic_review review_mode=human_expert requires explicit review_provenance/reviewer"
                        )
                if not any(
                    isinstance(sr.get(k), str) and sr.get(k).strip()
                    for k in SEMANTIC_REVIEW_TEXT_KEYS
                ):
                    errors.append(
                        f"source_premises[{idx}]: semantic_review requires non-empty note/reason/rejection_reason"
                    )
            else:
                errors.append(
                    f"source_premises[{idx}]: semantic_review must be a string or object"
                )
        _, recorded_review, explicitly_rejected, _ = _semantic_review_fields(item)
        if explicitly_rejected:
            premise_id = item.get("evidence_id") or item.get("id")
            if isinstance(premise_id, str) and premise_id:
                rejected_source_ids.add(premise_id)
        if _condition_match_is_matched(_find_condition_match(item)) and not recorded_review:
            errors.append(
                f"source_premises[{idx}]: structural condition_match=matched requires recorded "
                "semantic_review status/note or condition_match_review/application_note text"
            )
        raw_citations = item.get("citations", item.get("citation"))
        if raw_citations is None:
            errors.append(f"source_premises[{idx}]: missing citation")
            continue
        try:
            cites = _citation_items(raw_citations)
        except ToolError as exc:
            errors.append(f"source_premises[{idx}]: {exc.message}")
            continue
        if not cites:
            errors.append(f"source_premises[{idx}]: empty citation")
            continue
        non_background_citation = False
        premise_background_only_ids: list[str] = []
        for cit in cites:
            err = _validate_citation(cit, ctx)
            if err:
                errors.append(f"source_premises[{idx}]: {err}")
                continue
            citation_count += 1
            if cit in ctx["rules_by_id"]:
                rule = ctx["rules_by_id"][cit]
                dis = get_rule_disambiguation(rule)
                level = str(dis.get("ambiguity_level") or "none")
                if level in {"low", "medium", "high"}:
                    cited_broad_rule_ids.add(cit)
                    cited_by_ambiguity[level].add(cit)
                    if premise_id:
                        source_premises_with_broad_rule_citations.add(premise_id)
                if dis.get("background_only") or level == "high":
                    background_only_rule_ids.add(cit)
                    premise_background_only_ids.append(cit)
                else:
                    non_background_citation = True
            else:
                non_background_citation = True
        if premise_background_only_ids:
            if recorded_review and _has_broad_rule_acknowledgement(item):
                acknowledged_background_only_rule_ids.update(premise_background_only_ids)
            else:
                unacknowledged_background_only_rule_ids.update(premise_background_only_ids)
                errors.append(
                    f"source_premises[{idx}]: high-ambiguity broad rule citation(s) "
                    f"{sorted(set(premise_background_only_ids))} require recorded semantic_review "
                    "with broad_rule_acknowledgement text or acknowledges_broad_ambiguity=true "
                    "(background-only clue, not sole support)"
                )
            if premise_id and not non_background_citation:
                background_only_only_premise_ids.add(premise_id)
    # inferences
    for idx, item in enumerate(output["inferences"]):
        _register(item, "inferences", idx)
        if not isinstance(item, dict):
            continue
        if not any(isinstance(item.get(k), str) and item.get(k).strip() for k in ("statement", "claim", "summary", "label", "text", "description")):
            errors.append(f"inferences[{idx}]: missing statement/claim/text")
        refs_raw = item.get("premise_ids", item.get("evidence_ids", item.get("references")))
        if not isinstance(refs_raw, list) or not refs_raw:
            errors.append(f"inferences[{idx}]: requires non-empty premise_ids/evidence_ids/references")
        else:
            refs: list[str] = []
            for ref in refs_raw:
                ref_id = _extract_evidence_ref(ref)
                if ref_id is None:
                    errors.append(f"inferences[{idx}]: invalid reference entry {ref!r}")
                else:
                    refs.append(ref_id)
            inferred_refs.append((f"inferences[{idx}]", refs))

    # hypotheses
    hypotheses = output["hypotheses"]
    if len(hypotheses) < 2:
        errors.append("hypotheses: at least two distinguishable hypotheses/directions are required")
    hypothesis_ids: set[str] = set()
    hypothesis_signatures: set[str] = set()
    for idx, hyp in enumerate(hypotheses):
        if not isinstance(hyp, dict):
            errors.append(f"hypotheses[{idx}]: hypothesis must be an object")
            continue
        for key in FORBIDDEN_QUANTIFIER_KEYS:
            if key in hyp:
                errors.append(f"hypotheses[{idx}]: forbidden fixed-prediction field {key}")
        hid = hyp.get("hypothesis_id") or hyp.get("id")
        if not isinstance(hid, str) or not hid.strip():
            errors.append(f"hypotheses[{idx}]: missing hypothesis_id/id")
            hid = f"#{idx}"
        elif hid in hypothesis_ids:
            errors.append(f"hypotheses[{idx}]: duplicate hypothesis_id {hid}")
        hypothesis_ids.add(str(hid))
        direction = hyp.get("direction") or hyp.get("label") or hyp.get("claim") or hyp.get("statement")
        if not isinstance(direction, str) or not direction.strip():
            errors.append(f"hypotheses[{idx}] ({hid}): missing direction/label/claim")
        else:
            hypothesis_signatures.add(_norm_text(direction.strip()))
        status = hyp.get("status")
        if status not in HYPOTHESIS_STATUSES:
            errors.append(
                f"hypotheses[{idx}] ({hid}): status must be one of {sorted(HYPOTHESIS_STATUSES)}"
            )
        supporting = hyp.get("supporting_evidence")
        counter = hyp.get("counter_evidence")
        falsifiers = hyp.get("falsifiers")
        if not isinstance(supporting, list):
            errors.append(f"hypotheses[{idx}] ({hid}): missing supporting_evidence list")
            supporting = []
        if not isinstance(counter, list):
            errors.append(f"hypotheses[{idx}] ({hid}): missing counter_evidence list")
            counter = []
        if not isinstance(falsifiers, list) or not falsifiers or any(not isinstance(f, str) or not f.strip() for f in falsifiers):
            errors.append(f"hypotheses[{idx}] ({hid}): requires non-empty falsifiers list")
        if not isinstance(hyp.get("competing_hypotheses"), list):
            errors.append(f"hypotheses[{idx}] ({hid}): missing competing_hypotheses list")
        if not isinstance(hyp.get("next_evidence_queries"), list) or not hyp.get("next_evidence_queries"):
            errors.append(f"hypotheses[{idx}] ({hid}): requires non-empty next_evidence_queries list")
        if status == "insufficient":
            missing_ev = hyp.get("missing_evidence")
            if not isinstance(missing_ev, list) or not missing_ev:
                errors.append(f"hypotheses[{idx}] ({hid}): insufficient status requires non-empty missing_evidence")
        elif status in HYPOTHESIS_STATUSES and not supporting:
            errors.append(f"hypotheses[{idx}] ({hid}): {status} hypothesis requires supporting_evidence")
        for field_name, refs_list in (("supporting_evidence", supporting), ("counter_evidence", counter)):
            for ref in refs_list:
                ref_id = _extract_evidence_ref(ref)
                if ref_id is None:
                    errors.append(f"hypotheses[{idx}] ({hid}): invalid {field_name} reference {ref!r}")
                    continue
                if ref_id not in evidence_layer_ids:
                    errors.append(
                        f"hypotheses[{idx}] ({hid}): {field_name} references unknown evidence id {ref_id}"
                    )
    if len(hypotheses) >= 2 and len(hypothesis_signatures) < 2:
        errors.append("hypotheses: hypotheses must describe distinct directions/possible changes")

    # inference references now that all evidence layers are known
    for label, refs in inferred_refs:
        for ref_id in refs:
            if ref_id not in evidence_layer_ids:
                errors.append(f"{label}: references unknown evidence id {ref_id}")
            elif ref_id in rejected_source_ids:
                errors.append(
                    f"{label}: references semantically rejected premise {ref_id}"
                )
            elif ref_id in background_only_only_premise_ids:
                errors.append(
                    f"{label}: references background-only broad-rule premise {ref_id} "
                    "without a specific citation; add a specific rule/entry/clause/assertion "
                    "citation or keep it as background only"
                )
    # rejected premise and background-only broad-rule premises must not be supporting evidence
    if rejected_source_ids or background_only_only_premise_ids:
        for idx, hyp in enumerate(output["hypotheses"]):
            if not isinstance(hyp, dict):
                continue
            hid = hyp.get("hypothesis_id") or hyp.get("id") or f"#{idx}"
            for ref in hyp.get("supporting_evidence") or []:
                ref_id = _extract_evidence_ref(ref)
                if ref_id in rejected_source_ids:
                    errors.append(
                        f"hypotheses[{idx}] ({hid}): supporting_evidence cites semantically rejected premise {ref_id}"
                    )
                if ref_id in background_only_only_premise_ids:
                    errors.append(
                        f"hypotheses[{idx}] ({hid}): supporting_evidence cites background-only "
                        f"broad-rule premise {ref_id}; add a specific rule/entry/clause/assertion "
                        "citation or mark as background/unknown"
                    )

    # timing_windows
    timing_windows = output["timing_windows"]
    if not timing_windows:
        errors.append("timing_windows: at least one conditional timing window is required")
    timing_window_ids: set[str] = set()
    for idx, tw in enumerate(timing_windows):
        if not isinstance(tw, dict):
            errors.append(f"timing_windows[{idx}]: timing window must be an object")
            continue
        wid = tw.get("window_id") or tw.get("id")
        if not isinstance(wid, str) or not wid.strip():
            errors.append(f"timing_windows[{idx}]: missing window_id/id")
            wid = f"#{idx}"
        elif wid in timing_window_ids:
            errors.append(f"timing_windows[{idx}]: duplicate window_id {wid}")
        timing_window_ids.add(str(wid))
        window_text = tw.get("window") or tw.get("label") or tw.get("timeframe") or tw.get("description")
        if not isinstance(window_text, str) or not window_text.strip():
            errors.append(f"timing_windows[{idx}] ({wid}): missing window/label/timeframe text")
        layers = tw.get("layers")
        if not isinstance(layers, list) or not layers or any(
            not isinstance(layer, str) or layer not in ALLOWED_LAYERS for layer in layers
        ):
            errors.append(
                f"timing_windows[{idx}] ({wid}): layers must be a non-empty list of {sorted(ALLOWED_LAYERS)}"
            )
            layers = []
        ev_ids = tw.get("evidence_ids")
        if not isinstance(ev_ids, list) or not ev_ids:
            errors.append(f"timing_windows[{idx}] ({wid}): requires non-empty evidence_ids list")
        else:
            for ref in ev_ids:
                ref_id = _extract_evidence_ref(ref)
                if ref_id is None:
                    errors.append(f"timing_windows[{idx}] ({wid}): invalid evidence reference {ref!r}")
                elif ref_id not in evidence_layer_ids:
                    errors.append(
                        f"timing_windows[{idx}] ({wid}): evidence_ids references unknown evidence id {ref_id}"
                    )
        for field_name in ("conditions", "counter_examples", "falsifiers"):
            value = tw.get(field_name)
            if isinstance(value, str):
                ok_value = bool(value.strip())
            elif isinstance(value, list):
                ok_value = bool(value) and all(isinstance(x, str) and x.strip() for x in value)
            else:
                ok_value = False
            if not ok_value:
                errors.append(
                    f"timing_windows[{idx}] ({wid}): requires non-empty {field_name} list/text"
                )
        status = tw.get("status")
        if status not in HYPOTHESIS_STATUSES:
            errors.append(
                f"timing_windows[{idx}] ({wid}): status must be one of {sorted(HYPOTHESIS_STATUSES)}"
            )
        solar = tw.get("solar_date_range")
        time_range = tw.get("time_range")
        label = f"timing_windows[{idx}] ({wid})"
        if "hourly" in layers:
            _validate_daily_solar_range(solar, label, errors)
            _validate_time_range(time_range, label, errors)
        elif "daily" in layers:
            _validate_daily_solar_range(solar, label, errors)
            if time_range is not None:
                errors.append(f"{label}: non-hourly window must use time_range null/omitted")
        elif "monthly" in layers:
            if not isinstance(solar, dict):
                errors.append(
                    f"{label}: monthly window requires solar_date_range object"
                )
            else:
                if not all(isinstance(solar.get(k), str) and solar.get(k).strip() for k in ("start", "end")):
                    errors.append(
                        f"{label}: solar_date_range requires start/end strings"
                    )
                if not isinstance(solar.get("day_count"), int) or isinstance(solar.get("day_count"), bool):
                    errors.append(
                        f"{label}: solar_date_range requires integer day_count"
                    )
                if not isinstance(solar.get("lunar_month"), int) or isinstance(solar.get("lunar_month"), bool):
                    errors.append(
                        f"{label}: solar_date_range requires integer lunar_month"
                    )
                if not isinstance(solar.get("leap"), bool):
                    errors.append(
                        f"{label}: solar_date_range requires boolean leap"
                    )
                if solar.get("basis") != "lunar_month":
                    errors.append(
                        f"{label}: solar_date_range basis must be 'lunar_month'"
                    )
            if time_range is not None:
                errors.append(f"{label}: non-hourly window must use time_range null/omitted")
        else:
            if solar is not None:
                errors.append(
                    f"{label}: non-monthly/daily/hourly window must use solar_date_range null/omitted"
                )
            if time_range is not None:
                errors.append(
                    f"{label}: non-hourly window must use time_range null/omitted"
                )

    # optional birth-time scenario layer and event-use policy
    raw_scenarios = output.get("chart_scenarios")
    if raw_scenarios is not None:
        if not isinstance(raw_scenarios, list) or not raw_scenarios:
            errors.append("chart_scenarios: must be a non-empty list when provided")
        else:
            scenario_ids: set[str] = set()
            for idx, scenario in enumerate(raw_scenarios):
                if not isinstance(scenario, dict):
                    errors.append(f"chart_scenarios[{idx}]: scenario must be an object")
                    continue
                sid = scenario.get("scenario_id") or scenario.get("id")
                if not isinstance(sid, str) or not sid.strip():
                    errors.append(f"chart_scenarios[{idx}]: missing scenario_id/id")
                    sid = f"#{idx}"
                elif sid in scenario_ids:
                    errors.append(f"chart_scenarios[{idx}]: duplicate scenario_id {sid}")
                scenario_ids.add(str(sid))
                if not any(
                    isinstance(scenario.get(k), str) and scenario.get(k).strip()
                    for k in ("birth_time", "birth_input", "time", "label", "description")
                ):
                    errors.append(
                        f"chart_scenarios[{idx}] ({sid}): missing birth_time/birth_input/time/label text"
                    )
                scenario_status = scenario.get("status")
                if scenario_status not in SCENARIO_STATUSES:
                    errors.append(
                        f"chart_scenarios[{idx}] ({sid}): status must be one of "
                        f"{sorted(SCENARIO_STATUSES)}"
                    )
                scenario_refs = scenario.get("evidence_ids")
                if scenario_refs is not None:
                    if not isinstance(scenario_refs, list):
                        errors.append(f"chart_scenarios[{idx}] ({sid}): evidence_ids must be a list")
                    else:
                        for ref in scenario_refs:
                            ref_id = _extract_evidence_ref(ref)
                            if ref_id is None:
                                errors.append(
                                    f"chart_scenarios[{idx}] ({sid}): invalid evidence reference {ref!r}"
                                )
                            elif ref_id not in evidence_layer_ids:
                                errors.append(
                                    f"chart_scenarios[{idx}] ({sid}): evidence_ids references unknown evidence id {ref_id}"
                                )
        if _event_use_policy_text(output.get("event_use_policy")) is None:
            errors.append(
                "event_use_policy: chart_scenarios requires non-empty event_use_policy text"
            )
    elif output.get("event_use_policy") is not None:
        if _event_use_policy_text(output.get("event_use_policy")) is None:
            errors.append(
                "event_use_policy: must be non-empty text or an object with policy/text/statement"
            )

    # unknowns
    for idx, item in enumerate(output["unknowns"]):
        if isinstance(item, str):
            if not item.strip():
                errors.append(f"unknowns[{idx}]: empty unknown")
        elif isinstance(item, dict):
            if not any(isinstance(item.get(k), str) and item.get(k).strip() for k in ("id", "description", "text", "unknown")):
                errors.append(f"unknowns[{idx}]: unknown object requires id/description/text/unknown")
        else:
            errors.append(f"unknowns[{idx}]: unknown must be string or object")

    semantic_review_summary = _semantic_review_summary(output)
    birth_time_guardrail = _birth_time_guardrail(output)
    broad_rule_guardrail = {
        "status": (
            "background_only_cited"
            if background_only_rule_ids
            else ("broad_rules_cited" if cited_broad_rule_ids else "no_broad_rules")
        ),
        "source_premises_with_broad_rule_citations": len(source_premises_with_broad_rule_citations),
        "cited_broad_rule_ids": sorted(cited_broad_rule_ids),
        "cited_by_ambiguity": {
            level: len(ids) for level, ids in sorted(cited_by_ambiguity.items())
        },
        "background_only_rule_ids": sorted(background_only_rule_ids),
        "acknowledged_background_only_rule_ids": sorted(acknowledged_background_only_rule_ids),
        "unacknowledged_background_only_rule_ids": sorted(unacknowledged_background_only_rule_ids),
        "background_only_only_premise_ids": sorted(background_only_only_premise_ids),
        "background_only_only_premise_count": len(background_only_only_premise_ids),
        "note": (
            "High-ambiguity broad rules are background_only: cited premises require recorded "
            "semantic_review plus explicit broad_rule_acknowledgement text or "
            "acknowledges_broad_ambiguity=true; premises with only background-only citations "
            "cannot be inference premises or hypothesis supporting evidence. Structural "
            "guardrail only, not semantic/expert review."
        ),
    }
    output_hash = sha256_domain("structured-output", output)
    validation_hash = sha256_domain(
        "validation",
        {
            "output_hash": output_hash,
            "valid": not errors,
            "machine_validation_scope": machine_note["scope"],
        },
    )
    validation_evidence_id = make_evidence_id(
        "validation",
        {"validation_hash": validation_hash},
        version,
    )
    if errors:
        raise ToolError(
            "validation_failed",
            f"structured evidence validation failed with {len(errors)} error(s)",
            details={
                "errors": errors,
                "machine_validation": machine_note,
                "schema_hints": _validation_schema_hints(errors),
                "broad_rule_guardrail": broad_rule_guardrail,
                "validation_hash": validation_hash,
                "evidence_id": validation_evidence_id,
            },
        )
    return {
        "valid": True,
        "machine_validation": machine_note,
        "layer_counts": {
            "chart_facts": len(output["chart_facts"]),
            "source_premises": len(output["source_premises"]),
            "inferences": len(output["inferences"]),
            "hypotheses": len(output["hypotheses"]),
            "timing_windows": len(output["timing_windows"]),
            "unknowns": len(output["unknowns"]),
        },
        "evidence_id_count": len(evidence_layer_ids),
        "citation_count": citation_count,
        "hypothesis_count": len(output["hypotheses"]),
        "timing_window_count": len(output["timing_windows"]),
        "semantic_review_summary": semantic_review_summary,
        "birth_time_guardrail": birth_time_guardrail,
        "broad_rule_guardrail": broad_rule_guardrail,
        "validation_hash": validation_hash,
        "evidence_id": validation_evidence_id,
    }


# ---------------------------------------------------------------------------
# validate / benchmark
# ---------------------------------------------------------------------------


def _layer_scope_coverage(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_layer: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_layer_status: dict[str, dict[str, int]] = {}
    for rec in records:
        raw_layers = rec.get("layer_scope")
        if isinstance(raw_layers, str):
            layers = [raw_layers]
        elif isinstance(raw_layers, list) and raw_layers:
            layers = [str(x) for x in raw_layers]
        else:
            layers = ["unspecified"]
        status = str(rec.get("review_status") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
        for layer in layers:
            by_layer[layer] = by_layer.get(layer, 0) + 1
            bucket = by_layer_status.setdefault(layer, {})
            bucket[status] = bucket.get(status, 0) + 1
    return {
        "total": len(records),
        "by_layer_scope": {k: by_layer[k] for k in sorted(by_layer)},
        "by_review_status": {k: by_status[k] for k in sorted(by_status)},
        "by_layer_scope_and_review_status": {
            layer: {k: by_layer_status[layer][k] for k in sorted(by_layer_status[layer])}
            for layer in sorted(by_layer_status)
        },
    }


def _layer_scope_list(record: dict[str, Any]) -> list[str]:
    raw = record.get("layer_scope")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def _temporal_layer_coverage(
    assertions: list[dict[str, Any]], rules: list[dict[str, Any]]
) -> dict[str, Any]:
    def _specific_condition(record: dict[str, Any]) -> bool:
        for pred in collect_predicates(record.get("condition")):
            fact = str(pred.get("fact") or "")
            op = str(pred.get("op") or "")
            if fact in {"context.layer", "pan.type"}:
                continue
            if op == "not_empty" and (fact.endswith(".stars") or fact.endswith(".main_stars")):
                continue
            return True
        return False

    per_layer: dict[str, dict[str, int]] = {}
    for layer in sorted(ALLOWED_LAYER_SCOPES):
        per_layer[layer] = {
            "assertions": sum(1 for rec in assertions if layer in _layer_scope_list(rec)),
            "rules": sum(1 for rec in rules if layer in _layer_scope_list(rec)),
            "rules_with_specific_condition": sum(
                1 for rec in rules
                if layer in _layer_scope_list(rec) and _specific_condition(rec)
            ),
        }
    layers_without_assertions = sorted(
        layer for layer, counts in per_layer.items() if counts["assertions"] == 0
    )
    layers_without_rules = sorted(
        layer for layer, counts in per_layer.items() if counts["rules"] == 0
    )
    warnings: list[str] = []
    if layers_without_assertions:
        warnings.append(
            "No active assertions declare layer_scope: "
            + ", ".join(layers_without_assertions)
        )
    if layers_without_rules:
        warnings.append(
            "No active rules declare layer_scope: "
            + ", ".join(layers_without_rules)
        )
    return {
        "per_layer": per_layer,
        "layers_without_assertions": layers_without_assertions,
        "layers_without_rules": layers_without_rules,
        "warnings": warnings,
        "note": (
            "Coverage visibility only; a missing layer in the curated KB is a source gap, "
            "not evidence that the layer has no effect, and does not imply semantic verification. "
            "Derive temporal layer facts from chart.state/chart.transform/chart.diff."
        ),
    }


def _clause_coverage(ctx: dict[str, Any]) -> dict[str, Any]:
    clauses = ctx.get("clauses") or []
    all_claims = ctx.get("all_claims_by_id") or {}
    works_doc = entries_mod.load_section_works()
    work_sections: dict[str, list[str]] = {}
    section_titles: dict[str, str] = {}
    for wid, wd in works_doc.items():
        nodes = wd.get("nodes") if isinstance(wd, dict) else []
        work_sections[str(wid)] = [
            str(node.get("section_id")) for node in (nodes or [])
            if isinstance(node, dict) and node.get("section_id")
        ]
        for node in (nodes or []):
            if isinstance(node, dict) and node.get("section_id"):
                section_titles[str(node["section_id"])] = str(node.get("title") or "")
    claims_by_work: Counter[str] = Counter()
    claims_by_section: Counter[str] = Counter()
    for claim in all_claims.values():
        if not isinstance(claim, dict):
            continue
        claims_by_work[str(claim.get("work") or "")] += 1
        claims_by_section[str(claim.get("section_id") or "")] += 1
    clauses_by_work: Counter[str] = Counter()
    clauses_by_section: Counter[str] = Counter()
    status_by_work: dict[str, Counter[str]] = {}
    status_by_section: dict[str, Counter[str]] = {}
    semantic_status: Counter[str] = Counter()
    linked_assertions_by_work: dict[str, set[str]] = {}
    linked_rules_by_work: dict[str, set[str]] = {}
    linked_assertions_by_section: dict[str, set[str]] = {}
    linked_rules_by_section: dict[str, set[str]] = {}
    orphan_links: list[dict[str, str]] = []
    condition_expr_count = 0
    linked_clause_count = 0
    for clause in clauses:
        if not isinstance(clause, dict):
            continue
        wid = str(clause.get("work") or "")
        sid = str(clause.get("section_id") or "")
        cid = str(clause.get("clause_id") or "")
        status = str(clause.get("review_status") or "draft")
        clauses_by_work[wid] += 1
        clauses_by_section[sid] += 1
        status_by_work.setdefault(wid, Counter())[status] += 1
        status_by_section.setdefault(sid, Counter())[status] += 1
        sr = clause.get("semantic_review") if isinstance(clause.get("semantic_review"), dict) else {}
        semantic_status[str(sr.get("status") or "unknown")] += 1
        if clause.get("condition_expr") is not None:
            condition_expr_count += 1
        a_ids = [str(x) for x in (clause.get("assertion_ids") or [])]
        r_ids = [str(x) for x in (clause.get("rule_ids") or [])]
        if a_ids or r_ids:
            linked_clause_count += 1
        if str(clause.get("claim_id") or "") not in all_claims:
            orphan_links.append({"clause_id": cid, "kind": "claim", "id": str(clause.get("claim_id") or "")})
        for aid in a_ids:
            linked_assertions_by_work.setdefault(wid, set()).add(aid)
            linked_assertions_by_section.setdefault(sid, set()).add(aid)
            if aid not in ctx.get("assertions_by_id", {}):
                orphan_links.append({"clause_id": cid, "kind": "assertion", "id": aid})
        for rid in r_ids:
            linked_rules_by_work.setdefault(wid, set()).add(rid)
            linked_rules_by_section.setdefault(sid, set()).add(rid)
            if rid not in ctx.get("rules_by_id", {}):
                orphan_links.append({"clause_id": cid, "kind": "rule", "id": rid})
    cli_coverage = clauses_mod.build_coverage(clauses=clauses)
    by_work: dict[str, Any] = {}
    for wid in sorted(set(work_sections) | set(claims_by_work) | set(clauses_by_work) | set(cli_coverage.get("by_work", {}))):
        sec_ids = work_sections.get(wid, [])
        cli_work = (cli_coverage.get("by_work") or {}).get(wid) or {}
        by_work[wid] = {
            "claims_total": int(claims_by_work.get(wid, 0)),
            "clauses": int(clauses_by_work.get(wid, 0)),
            "sections_total": len(sec_ids),
            "sections_covered": sum(1 for sid in sec_ids if clauses_by_section.get(sid, 0) > 0),
            "sections_covered_ratio": cli_work.get("sections_covered_ratio", 0.0),
            "uncovered_sections": list(cli_work.get("uncovered_sections") or []),
            "condition_expr_count": int(cli_work.get("condition_expr_count", 0)),
            "linked_clause_count": int(cli_work.get("linked_clause_count", 0)),
            "unlinked_clause_count": int(cli_work.get("unlinked_clause_count", 0)),
            "orphan_link_count": int(cli_work.get("orphan_link_count", 0)),
            "by_review_status": {k: int(v) for k, v in sorted(status_by_work.get(wid, Counter()).items())},
            "linked_assertion_count": len(linked_assertions_by_work.get(wid, set())),
            "linked_rule_count": len(linked_rules_by_work.get(wid, set())),
        }
    sections_covered: list[dict[str, Any]] = []
    for sid in sorted(sid for sid, count in clauses_by_section.items() if count > 0):
        sections_covered.append({
            "section_id": sid,
            "section_title": section_titles.get(sid),
            "work": next(
                (wid for wid, sec_ids in work_sections.items() if sid in sec_ids),
                next((str(c.get("work")) for c in clauses if str(c.get("section_id")) == sid), ""),
            ),
            "claims_total": int(claims_by_section.get(sid, 0)),
            "clauses": int(clauses_by_section.get(sid, 0)),
            "by_review_status": {k: int(v) for k, v in sorted(status_by_section.get(sid, Counter()).items())},
            "linked_assertion_ids": sorted(linked_assertions_by_section.get(sid, set())),
            "linked_rule_ids": sorted(linked_rules_by_section.get(sid, set())),
        })
    covered_sections = {item["section_id"] for item in sections_covered}
    all_sections = {sid for sec_ids in work_sections.values() for sid in sec_ids}
    return {
        "total": len(clauses),
        "by_review_status": {
            k: int(v) for k, v in sorted(Counter(
                str(c.get("review_status") or "draft") for c in clauses if isinstance(c, dict)
            ).items())
        },
        "by_semantic_review_status": {k: int(v) for k, v in sorted(semantic_status.items())},
        "by_work": by_work,
        "sections_covered": sections_covered,
        "uncovered_section_count": int(cli_coverage.get("uncovered_section_count", 0)),
        "section_coverage_ratio": cli_coverage.get("section_coverage_ratio", 0.0),
        "sections_without_clauses": list(cli_coverage.get("sections_without_clauses") or []),
        "condition_expr_count": condition_expr_count,
        "linked_clause_count": linked_clause_count,
        "unlinked_clause_count": len(clauses) - linked_clause_count,
        "orphan_links": sorted(orphan_links, key=lambda x: (x["clause_id"], x["kind"], x["id"])),
        "coverage_note": (
            "Coverage visibility only; draft clauses are not reviewed evidence or expert truth, "
            "and uncovered sections are source gaps rather than absence of classical relevance."
        ),
    }


def tool_validate(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, set())
    ctx = _knowledge_context()
    if not version.get("index_hash"):
        raise ToolError("index_unavailable", "knowledge index content_hash missing from summary.json")
    if not version.get("source_commit") or not version.get("source_content_hash"):
        raise ToolError("internal_error", "source commit/content provenance missing from version metadata")
    return {
        "valid": True,
        "version_hash": version_hash(version),
        "counts": {
            "entries_active": len(ctx["entries"]),
            "entries_quarantined": len(ctx["quarantined_entry_ids"]),
            "claims_searchable": len(ctx["claims"]),
            "claims_quarantined": len(ctx["quarantined_claim_ids"]),
            "assertions_active": len(ctx["assertions"]),
            "assertions_quarantined": len(ctx["quarantined_assertion_ids"]),
            "rules_active": len(ctx["rules"]),
            "rules_quarantined": len(ctx["quarantined_rule_ids"]),
            "clauses_active": len(ctx["clauses"]),
            "clauses_total": len(ctx["clauses"]),
        },
        "knowledge_layer_scope_coverage": {
            "assertions": _layer_scope_coverage(ctx["assertions"]),
            "rules": _layer_scope_coverage(ctx["rules"]),
            "temporal_layers": _temporal_layer_coverage(ctx["assertions"], ctx["rules"]),
        },
        "clause_coverage": _clause_coverage(ctx),
        "broad_rule_ambiguity": ambiguity_summary(ctx["rules"]),
        "rule_audit": rule_audit_mod.build_audit_summary(ctx["rules"]),
        "checks": [
            "canonical provenance helpers loaded",
            "source commit/content provenance present",
            "knowledge index ready and quarantined exclusion active",
            "M1 follow-ups available (session budgets, chart.render, source provenance)",
            "M2 change analysis tools available (chart.transform, chart.diff)",
            "M3 case practice tools available (case.search, case.get, case.reveal)",
            "M4 practice rubric and review available (practice.rubric/exercise/review)",
            "classical clause layer available (exact quotes anchored to claims; draft status explicit)",
            "v0 agent tool contract available",
        ],
    }


BENCHMARK_ALLOWED = {"iterations", "warmup"}


def tool_benchmark(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    _check_keys(req, BENCHMARK_ALLOWED)
    iterations = _optional_int(req, "iterations", 3)
    warmup = _optional_int(req, "warmup", 1)
    assert iterations is not None and warmup is not None
    if iterations < 1 or iterations > 100 or warmup < 0 or warmup > 20:
        raise ToolError("invalid_input", "iterations must be 1..100 and warmup 0..20")
    birth = {
        "calendar": "lunar", "date": "1906-01-13", "time": "12:00",
        "gender": "male", "location": "洛陽",
    }
    query = {"year": 1981, "month": 3, "day": 10, "hour": "12:00", "day_ganzhi": "甲子"}
    cast_result = _dispatch("chart.cast", {"birth": birth, "pan_type": "heaven", "query": query}, version)
    chart = cast_result["chart"]
    cases = [
        ("chart.cast", {"birth": birth, "pan_type": "heaven", "query": query}),
        ("chart.state", {"chart": chart, "layer": "natal"}),
        ("chart.state", {"chart": chart, "layer": "annual"}),
        ("chart.render", {"chart": chart}),
        ("chart.transform", {"chart": chart, "layer": "annual"}),
        ("chart.diff", {"chart": chart, "from_layer": "natal", "to_layer": "annual"}),
        ("knowledge.search", {"kind": "entry", "query": "紫微", "limit": 5}),
        ("knowledge.search", {"kind": "rule", "query": "化祿", "limit": 5}),
        ("knowledge.get", {"kind": "entry", "id": "KN-DEMO-001"}),
        ("case.search", {"birth": birth, "corpus": "biography", "limit": 5}),
    ]
    out_cases: list[dict[str, Any]] = []
    for tool, args in cases:
        for _ in range(warmup):
            _dispatch(tool, args, version)
        latencies: list[float] = []
        last_hash = None
        last_bytes = 0
        for _ in range(iterations):
            started = time.perf_counter()
            result = _dispatch(tool, args, version)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            latencies.append(elapsed_ms)
            env = build_envelope(tool, result, request=args, version=version)
            last_hash = env["provenance"]["result_hash"]
            last_bytes = len(_dump_envelope(env).encode("utf-8")) + 1
        sorted_lat = sorted(latencies)
        p95_idx = min(len(sorted_lat) - 1, max(0, int(round((len(sorted_lat) - 1) * 0.95))))
        out_cases.append({
            "tool": tool,
            "iterations": iterations,
            "latency_ms": {
                "min": round(min(latencies), 3),
                "p50": round(sorted_lat[len(sorted_lat) // 2], 3),
                "p95": round(sorted_lat[p95_idx], 3),
                "max": round(max(latencies), 3),
            },
            "result_bytes": last_bytes,
            "result_hash": last_hash,
        })
    summary = index_mod.load_summary() if hasattr(index_mod, "load_summary") else {}
    if not summary:
        try:
            summary = json.loads(index_mod.SUMMARY_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            summary = {}
    return {
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "index_db_bytes": summary.get("db_bytes"),
        },
        "cases": out_cases,
    }


# ---------------------------------------------------------------------------
# Dispatch + CLI
# ---------------------------------------------------------------------------


def _dispatch(tool: str, req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(req, dict):
        raise ToolError("invalid_input", "request JSON must be an object")
    handlers = {
        "chart.cast": tool_chart_cast,
        "chart.state": tool_chart_state,
        "chart.render": tool_chart_render,
        "chart.render_html": tool_chart_render_html,
        "chart.transform": tool_chart_transform,
        "chart.diff": tool_chart_diff,
        "chart.timeline": tool_chart_timeline,
        "chart.check_boundary": tool_chart_check_boundary,
        "knowledge.search": tool_knowledge_search,
        "knowledge.get": tool_knowledge_get,
        "case.search": tool_case_search,
        "case.get": tool_case_get,
        "case.reveal": tool_case_reveal,
        "practice.rubric": tool_practice_rubric,
        "practice.exercise": tool_practice_exercise,
        "practice.review": tool_practice_review,
        "session.init": tool_session_init,
        "session.call": tool_session_call,
        "session.record": tool_session_record,
        "session.get": tool_session_get,
        "session.verify": tool_session_verify,
        "session.replay": tool_session_replay,
        "evidence.validate": tool_evidence_validate,
        "validate": tool_validate,
        "benchmark": tool_benchmark,
    }
    if tool not in handlers:
        raise ToolError("invalid_input", f"unknown tool: {tool!r}")
    return handlers[tool](req, version)


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        err = ToolError("invalid_input", message)
        envelope = {
            "schema_version": TOOL_SCHEMA_VERSION,
            "tool": "cli",
            "tool_version": "unknown",
            "ok": False,
            "error": err.to_dict(),
        }
        print(json.dumps(envelope, ensure_ascii=False, sort_keys=True, indent=2), file=sys.stderr)
        raise SystemExit(EXIT_CODES["invalid_input"])


def _stdin_has_data(timeout: float = 0.05) -> bool:
    """Return True when stdin has bytes ready or is at EOF, without blocking.

    A TTY is treated as no piped request.  For pipes that remain open without
    data (common in non-interactive agent harnesses) select() returns empty so
    optional commands can proceed instead of hanging on sys.stdin.read().
    """
    try:
        if sys.stdin.isatty():
            return False
        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        return bool(ready)
    except Exception:  # noqa: BLE001
        return False


def _read_request(args: argparse.Namespace, *, optional: bool) -> dict[str, Any]:
    if args.input_json is not None and args.input_file is not None:
        raise ToolError("invalid_input", "provide only one of --input-json or --input-file")
    if getattr(args, "no_stdin", False) and args.input_json is None and args.input_file is None:
        if optional:
            return {}
        raise ToolError(
            "invalid_input",
            "request JSON required via --input-file or --input-json (--no-stdin disables stdin)",
        )
    if args.input_json is not None:
        raw = args.input_json
    elif args.input_file is not None:
        if args.input_file == "-":
            if not _stdin_has_data():
                raise ToolError("invalid_input", "--input-file - requires piped stdin JSON")
            raw = sys.stdin.read()
        else:
            path = Path(args.input_file)
            if not path.exists():
                raise ToolError("invalid_input", f"input file not found: {args.input_file}")
            raw = path.read_text(encoding="utf-8")
    else:
        if not _stdin_has_data():
            if optional:
                return {}
            raise ToolError(
                "invalid_input",
                "request JSON required via --input-file, --input-json or stdin "
                "(no stdin data available; use --input-json '{}' for an empty request)",
            )
        raw = sys.stdin.read()
        if optional and not raw.strip():
            return {}
    if not raw.strip():
        if optional:
            return {}
        raise ToolError("invalid_input", "request JSON is empty")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ToolError("invalid_json", f"invalid JSON request: {exc}") from exc
    if not isinstance(payload, dict):
        raise ToolError("invalid_input", "request JSON must be an object")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = JsonArgumentParser(description="紫微斗數推理工作台 Agent tool contract (CLI JSON)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in sorted(ALL_COMMANDS):
        p = sub.add_parser(name)
        p.add_argument("--input-file", default=None, help="Path to JSON request file, or - for stdin")
        p.add_argument("--input-json", default=None, help="Inline JSON request object")
        p.add_argument("--no-stdin", action="store_true", help="Do not read stdin; use for non-interactive commands")
    args = parser.parse_args(argv)
    tool = args.command
    version = version_metadata()
    parsed_request: Any = None
    try:
        optional = tool in {"validate", "benchmark"}
        parsed_request = _read_request(args, optional=optional)
        result = _dispatch(tool, parsed_request, version)
        envelope = build_envelope(tool, result, request=parsed_request, version=version)
        print(_dump_envelope(envelope))
        return 0
    except ToolError as err:
        envelope = build_error_envelope(tool, err, request=parsed_request, version=version)
        print(_dump_envelope(envelope), file=sys.stderr)
        return err.exit_code
    except Exception as exc:  # noqa: BLE001
        err = ToolError("internal_error", f"{type(exc).__name__}: {exc}")
        envelope = build_error_envelope(tool, err, request=parsed_request, version=version)
        print(_dump_envelope(envelope), file=sys.stderr)
        return err.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
