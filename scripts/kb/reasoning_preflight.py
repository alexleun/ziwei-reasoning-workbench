"""Deterministic reasoning preflight and chart-claim guard.

Provides compact, deterministic checks used before/while reasoning:
- question frame / time scope
- source-stated hour branch vs engine time correction (DST/offset/date shift)
- nominal (虛歲) vs actual (實歲) age conversion
- required temporal layer coverage
- star / 四化 / palace / layer claim verification

No LLM calls, no session mutation, no public KB changes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.kb import agent_tools as at
from scripts.kb import provenance as prov

VALID_TIME_SCOPES = {
    "natal", "current", "recent", "timing", "decision", "event",
    "historical", "life_review", "big_limit", "annual", "monthly",
}
TIME_SCOPE_ALIASES = {
    "whole_life": "life_review",
    "wholelife": "life_review",
    "lifereview": "life_review",
    "life_story": "life_review",
    "history": "historical",
    "present": "current",
    "now": "current",
    "near_term": "recent",
}
TIME_SCOPES_REQUIRING_TIMING = {
    "current", "recent", "timing", "decision", "event",
}
AGE_BASES = {"nominal", "actual"}


class PreflightError(ValueError):
    """Raised for invalid preflight input."""


def _extract_chart(chart: dict[str, Any]) -> dict[str, Any]:
    if isinstance(chart, dict) and isinstance(chart.get("result"), dict):
        chart = chart["result"].get("chart", chart)
    if isinstance(chart, dict) and isinstance(chart.get("chart"), dict):
        chart = chart["chart"]
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list):
        raise PreflightError("chart JSON must contain a palaces list or chart envelope")
    return chart


def _normalize_time_scope(time_scope: Any) -> str:
    raw = str(time_scope or "natal").strip().lower().replace("-", "_").replace(" ", "_")
    value = TIME_SCOPE_ALIASES.get(raw, raw)
    if value not in VALID_TIME_SCOPES:
        raise PreflightError(
            f"invalid time_scope {time_scope!r}; expected one of {sorted(VALID_TIME_SCOPES)} "
            "(aliases: whole-life -> life_review, history -> historical)"
        )
    return value


def _normalize_subject_type(subject_type: Any) -> str:
    value = str(subject_type or "human").strip().lower().replace("-", "_")
    if value in {"human", "person", "individual"}:
        return "human"
    if value in {"entity", "ai", "product", "organization", "org", "non_human"}:
        return "entity"
    raise PreflightError("subject_type must be human or entity")


def _birth_year(chart: dict[str, Any]) -> int | None:
    birth = chart.get("birth") if isinstance(chart.get("birth"), dict) else {}
    lunar = birth.get("lunar") if isinstance(birth.get("lunar"), dict) else {}
    if lunar.get("year") is not None:
        return int(lunar["year"])
    inp = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    day_ganzhi = inp.get("day_ganzhi")
    # fall back to normalized lunar year when present in input
    if inp.get("lunar") and isinstance(inp.get("lunar"), dict) and inp["lunar"].get("year"):
        return int(inp["lunar"]["year"])
    if day_ganzhi:
        return None
    return None


def convert_age(age: Any, age_basis: Any, birth_year: Any) -> dict[str, Any]:
    """Convert an age to an estimated Gregorian year under a stated convention."""
    if isinstance(age, bool) or not isinstance(age, int):
        raise PreflightError("age must be an integer")
    basis = str(age_basis or "").strip().lower()
    if basis not in AGE_BASES:
        raise PreflightError("age_basis must be 'nominal' or 'actual'")
    if isinstance(birth_year, bool) or not isinstance(birth_year, int):
        raise PreflightError("birth_year must be an integer")
    if basis == "nominal":
        year = birth_year + age - 1
        return {
            "age": age,
            "age_basis": basis,
            "birth_year": birth_year,
            "derived_year": year,
            "year_range": [year, year],
            "approximate": False,
            "note": "nominal 虛歲: year = birth_year + age - 1",
        }
    start = birth_year + age
    end = start + 1
    return {
        "age": age,
        "age_basis": basis,
        "birth_year": birth_year,
        "derived_year": None,
        "year_range": [start, end],
        "approximate": True,
        "note": "actual 實歲: birthday timing unknown; possible years = birth_year+age .. +1",
    }


def _layer_star_locations(chart: dict[str, Any], layer_name: str) -> dict[str, list[dict[str, Any]]]:
    if layer_name == "natal":
        palaces = chart.get("palaces") or []
    else:
        layer = (chart.get("layers") or {}).get(layer_name) if isinstance(chart.get("layers"), dict) else None
        if not isinstance(layer, dict):
            return {}
        palaces = layer.get("palaces") or []
    out: dict[str, list[dict[str, Any]]] = {}
    for palace in palaces:
        if not isinstance(palace, dict):
            continue
        for star in palace.get("stars") or []:
            name = star.get("name") if isinstance(star, dict) else star
            if not isinstance(name, str):
                continue
            out.setdefault(name, []).append({
                "palace": palace.get("palace"),
                "branch": palace.get("branch"),
                "natal_palace": palace.get("natal_palace"),
            })
    return out


def _layer_sihua(chart: dict[str, Any], layer_name: str) -> dict[str, str]:
    if layer_name == "natal":
        sihua = chart.get("sihua")
        return {str(k): str(v) for k, v in sihua.items()} if isinstance(sihua, dict) else {}
    layer = (chart.get("layers") or {}).get(layer_name) if isinstance(chart.get("layers"), dict) else None
    if not isinstance(layer, dict):
        return {}
    sihua = layer.get("sihua")
    return {str(k): str(v) for k, v in sihua.items()} if isinstance(sihua, dict) else {}


def verify_claim(chart: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    """Verify a structured star/palace/layer/sihua claim against chart facts."""
    chart = _extract_chart(chart)
    if not isinstance(claim, dict):
        raise PreflightError("claim must be an object")
    claim_id = str(claim.get("claim_id") or claim.get("id") or "")
    star = str(claim.get("star") or "").strip()
    if not star:
        raise PreflightError("claim requires star")
    layer_name = str(claim.get("layer") or "natal").strip().lower()
    if layer_name == "natal":
        available = True
    else:
        available = isinstance((chart.get("layers") or {}).get(layer_name), dict)
    result: dict[str, Any] = {
        "claim_id": claim_id,
        "star": star,
        "layer": layer_name,
        "verified": False,
        "available": available,
        "actual_locations": [],
        "actual_sihua": {},
        "issues": [],
    }
    if not available:
        result["issues"].append(f"layer {layer_name!r} is not cast/available")
        return result
    locations = _layer_star_locations(chart, layer_name).get(star, [])
    result["actual_locations"] = locations
    if not locations:
        result["issues"].append(f"star {star!r} not found in {layer_name} layer")
    expected_palace = claim.get("palace")
    expected_branch = claim.get("branch")
    expected_natal = claim.get("natal_palace")
    if expected_palace is not None:
        values = {str(expected_palace)}
        matched = any(
            str(loc.get("palace")) in values
            or str(loc.get("natal_palace")) in values
            or str(loc.get("branch")) in values
            for loc in locations
        )
        if locations and not matched:
            actual = [
                f"{loc.get('palace')}({loc.get('branch')}; natal={loc.get('natal_palace')})"
                for loc in locations
            ]
            result["issues"].append(
                f"palace/branch mismatch: claim palace={expected_palace!r}, actual={actual}"
            )
    if expected_natal is not None:
        if locations and not any(str(loc.get("natal_palace")) == str(expected_natal) for loc in locations):
            actual = [
                f"{loc.get('palace')}({loc.get('branch')}; natal={loc.get('natal_palace')})"
                for loc in locations
            ]
            result["issues"].append(
                f"natal_palace mismatch: claim natal_palace={expected_natal!r}, actual={actual}"
            )
    if expected_branch is not None:
        if locations and not any(str(loc.get("branch")) == str(expected_branch) for loc in locations):
            result["issues"].append(f"branch mismatch: claim branch={expected_branch!r}")
    sihua = _layer_sihua(chart, layer_name)
    result["actual_sihua"] = sihua
    expected_type = claim.get("sihua_type")
    if expected_type is not None:
        expected_type_s = str(expected_type)
        expected_star = sihua.get(expected_type_s)
        if expected_star != star:
            result["issues"].append(
                f"sihua mismatch: {layer_name} {expected_type_s} is {expected_star!r}, not {star!r}"
            )
    result["verified"] = not result["issues"] and bool(locations)
    return result


def verify_claims(chart: dict[str, Any], claims: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(claims, list):
        raise PreflightError("claims must be a list")
    results = [verify_claim(chart, claim) for claim in claims]
    return {
        "ok": all(item["verified"] for item in results),
        "claims": results,
    }


def preflight(
    chart: dict[str, Any],
    *,
    question: str | None = None,
    time_scope: Any = "natal",
    subject_type: Any = "human",
    source_time_branch: str | None = None,
    age: int | None = None,
    age_basis: str | None = None,
    required_layers: list[str] | None = None,
    claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return deterministic preflight facts, warnings and optional claim checks."""
    chart = _extract_chart(chart)
    scope = _normalize_time_scope(time_scope)
    subject = _normalize_subject_type(subject_type)
    issues: list[dict[str, str]] = []
    raw_input = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    corrected = raw_input.get("corrected") if isinstance(raw_input.get("corrected"), dict) else {}
    time_correction = {
        "corrected_date": corrected.get("corrected_date"),
        "corrected_time": corrected.get("corrected_time"),
        "hour_branch": corrected.get("hour_branch"),
        "city_offset_minutes": corrected.get("city_offset_minutes"),
        "date_shift": corrected.get("date_shift"),
        "dst_applied": corrected.get("dst_applied"),
    }
    branch = corrected.get("hour_branch")
    if source_time_branch:
        if not isinstance(source_time_branch, str) or not source_time_branch.strip():
            raise PreflightError("source_time_branch must be a non-empty string")
        source_branch = source_time_branch.strip()
        if branch and source_branch != branch:
            issues.append({
                "code": "source_branch_conflict",
                "severity": "high",
                "message": (
                    f"source-stated hour branch {source_branch!r} differs from corrected "
                    f"engine branch {branch!r}; resolve time-basis/scenario before using hour-dependent claims"
                ),
            })
    if corrected.get("dst_applied"):
        issue_code = "dst_applied_source_branch_conflict" if source_time_branch else "dst_applied_check_source_branch"
        issues.append({
            "code": issue_code,
            "severity": "high" if source_time_branch and branch and source_time_branch.strip() != branch else "medium",
            "message": "DST was applied by time correction; verify whether the source hour branch already includes/excludes DST",
        })
    offset = corrected.get("city_offset_minutes")
    date_shift = corrected.get("date_shift")
    if (isinstance(offset, (int, float)) and abs(offset) >= 120) or (
        isinstance(date_shift, int) and date_shift != 0
    ):
        issues.append({
            "code": "large_time_correction",
            "severity": "medium",
            "message": "large city offset/date shift applied; confirm time-basis and date/branch scenario",
        })
    age_conversion = None
    if age is not None or age_basis is not None:
        if age is None or age_basis is None:
            issues.append({
                "code": "age_basis_incomplete",
                "severity": "medium",
                "message": "provide both age and age_basis (nominal/actual) for age-based timing",
            })
        else:
            birth_year = _birth_year(chart)
            if birth_year is None:
                issues.append({
                    "code": "birth_year_unavailable",
                    "severity": "medium",
                    "message": "birth lunar year unavailable from chart input",
                })
            else:
                age_conversion = convert_age(age, age_basis, birth_year)
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    required = list(required_layers) if required_layers is not None else []
    if not required:
        if scope in TIME_SCOPES_REQUIRING_TIMING:
            required = ["big_limit", "annual"]
        elif scope == "big_limit":
            required = ["big_limit"]
        elif scope == "annual":
            required = ["annual"]
        elif scope == "monthly":
            required = ["monthly"]
    missing = [layer for layer in required if not isinstance(layers.get(layer), dict)]
    for layer in missing:
        issues.append({
            "code": "missing_temporal_layer",
            "severity": "high" if layer in {"big_limit", "annual"} else "medium",
            "message": f"required temporal layer {layer!r} is not cast/present; cast/query it before timing reasoning",
        })
    claim_result = verify_claims(chart, claims) if claims else None
    return {
        "ok": True,
        "frame": {
            "question": question,
            "time_scope": scope,
            "subject_type": subject,
            "requires_timing_layers": bool(required),
        },
        "time_correction": time_correction,
        "age_conversion": age_conversion,
        "temporal_layers": {
            "available": ["natal"] + sorted(str(k) for k in layers),
            "natal_available": True,
            "required": required,
            "missing": missing,
        },
        "issues": issues,
        "claim_checks": claim_result,
        "notes": [
            "Deterministic preflight only; it does not judge interpretation quality.",
            "Resolve high-severity time-basis/age/layer issues before presenting timing conclusions.",
        ],
    }


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic reasoning preflight/claim guard")
    parser.add_argument("--chart-file", default=None)
    parser.add_argument("--birth-json", default=None, help="Cast a chart from a birth JSON object")
    parser.add_argument("--question", default=None)
    parser.add_argument(
        "--time-scope", default="natal",
        help="natal|current|recent|timing|decision|event|historical|life_review|big_limit|annual|monthly (aliases: whole-life, history)",
    )
    parser.add_argument("--subject-type", default="human")
    parser.add_argument("--source-time-branch", default=None)
    parser.add_argument("--age", type=int, default=None)
    parser.add_argument("--age-basis", default=None)
    parser.add_argument("--required-layer", action="append", default=None)
    parser.add_argument("--claims-file", default=None)
    args = parser.parse_args(argv)
    try:
        if args.chart_file:
            raw = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
        elif args.birth_json:
            birth = json.loads(args.birth_json)
            raw = at._dispatch("chart.cast", {"birth": birth}, prov.version_metadata())
        else:
            raise PreflightError("provide --chart-file or --birth-json")
        claims = None
        if args.claims_file:
            claims = json.loads(Path(args.claims_file).read_text(encoding="utf-8"))
            if isinstance(claims, dict) and "claims" in claims:
                claims = claims["claims"]
        result = preflight(
            raw,
            question=args.question,
            time_scope=args.time_scope,
            subject_type=args.subject_type,
            source_time_branch=args.source_time_branch,
            age=args.age,
            age_basis=args.age_basis,
            required_layers=args.required_layer,
            claims=claims,
        )
    except (PreflightError, json.JSONDecodeError, OSError) as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    _print_json(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
