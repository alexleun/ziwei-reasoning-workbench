"""Biography alignment corpus validation and deterministic report runner."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.engine import evaluate_rules
from scripts.inference.facts import resolve_fact
from scripts.inference.ruleset import InferenceRuleset, validate_ruleset
from scripts.kb import index as index_mod
from scripts.kb.assertions import validation_chart  # noqa: F401
from scripts.kb.common import ROOT, normalize_text
from scripts.kb.entries import CANONICAL_PALACES, canonical_star_names
from zwds.chart import build_chart
from zwds.rules import load_ruleset as load_anshing_rules

BIO_DIR = ROOT / "docs/kb/cases/biography"
MANIFEST_PATH = BIO_DIR / "manifest.yaml"
CASES_DIR = BIO_DIR / "cases"
ALIGNMENTS_DIR = BIO_DIR / "alignments"
REPORT_PATH = BIO_DIR / "reports/alignment.jsonl"
SUMMARY_PATH = BIO_DIR / "reports/summary.json"

NON_ASTROLOGY_SOURCE_KINDS = {
    "biography",
    "chronology",
    "archival_record",
    "autobiography",
    "reference_work",
    "news_archive",
    "official_record",
}
BIRTH_CONFIDENCES = {
    "documented_time",
    "approximate_time",
    "date_only",
    "unknown",
}
ELIGIBLE_CONFIDENCES = {"documented_time", "approximate_time"}
EVENT_TYPES = {
    "education",
    "career",
    "military",
    "marriage",
    "family",
    "children",
    "migration",
    "health",
    "death",
    "other",
}
CERTAINTIES = {"documented", "probable", "disputed"}
ALIGNMENT_OUTCOMES = {"supported", "contradicted", "inconclusive", "not_applicable"}
CHECK_LAYER_SCOPES = {"natal", "big_limit", "annual"}
CASE_REQUIRED_KEYS = {
    "schema_version",
    "case_id",
    "name",
    "era",
    "public_figure",
    "deceased",
    "birth_data",
    "birth_time_confidence",
    "birth_sources",
    "birth_data_conflicts",
    "biography_events",
    "pre_registered_checks",
    "birth_location",
    "birth_time_basis",
}
CASE_OPTIONAL_KEYS = {"notes"}
BIRTH_DATA_KEYS = {
    "calendar",
    "date",
    "time",
    "gender",
    "location",
    "leap",
    "dst",
    "year_ganzhi",
}


class BiographyError(RuntimeError):
    """Raised for malformed biography corpus or report failures."""


def _check_source(item: Any) -> list[str]:
    errs: list[str] = []
    if not isinstance(item, dict):
        return ["source must be a mapping"]
    allowed = {"source_kind", "citation", "locator", "notes"}
    extra = sorted(set(item) - allowed)
    if extra:
        errs.append(f"unknown keys {extra}")
    if item.get("source_kind") not in NON_ASTROLOGY_SOURCE_KINDS:
        errs.append(
            f"invalid or forbidden source_kind {item.get('source_kind')!r}; "
            f"allowed non-astrology kinds: {sorted(NON_ASTROLOGY_SOURCE_KINDS)}"
        )
    if not isinstance(item.get("citation"), str) or not item.get("citation", "").strip():
        errs.append("citation must be non-empty string")
    for key in ("locator", "notes"):
        if key in item and not isinstance(item[key], str):
            errs.append(f"{key} must be string")
    return errs


@lru_cache(maxsize=1)
def _cached_entries_catalog() -> list[dict[str, Any]]:
    return list(index_mod.load_entries_catalog())


@lru_cache(maxsize=1)
def _cached_validated_ruleset() -> InferenceRuleset:
    ruleset = index_mod.load_ruleset_from_index()
    errors = validate_ruleset(ruleset)
    if errors:
        raise BiographyError("ruleset validation failed: " + "; ".join(errors[:3]))
    return ruleset


@lru_cache(maxsize=1)
def _cached_anshing_rules():
    return load_anshing_rules()


@lru_cache(maxsize=1)
def _supported_cities() -> set[str]:
    ruleset = _cached_anshing_rules()
    return {str(row.get("city")) for row in ruleset.table("time.city_offsets").get("rows", []) if row.get("city")}


@lru_cache(maxsize=1)
def _load_entries_ids_and_rules() -> tuple[set[str], set[str]]:
    entry_ids = {str(e["entry_id"]) for e in _cached_entries_catalog()}
    rule_ids = {str(r["rule_id"]) for r in _cached_validated_ruleset().rules if isinstance(r, dict)}
    return entry_ids, rule_ids


def validate_case_shape(
    case: Any,
    *,
    entry_ids: set[str] | None = None,
    rule_ids: set[str] | None = None,
    build_charts: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(case, dict):
        return ["case must be a mapping"]
    cid = str(case.get("case_id") or "<case>")
    extra = sorted(set(case) - (CASE_REQUIRED_KEYS | CASE_OPTIONAL_KEYS))
    if extra:
        errors.append(f"{cid}: unknown keys {extra}")
    for key in sorted(CASE_REQUIRED_KEYS):
        if key not in case:
            errors.append(f"{cid}: missing required field {key}")
    if case.get("schema_version") != 1:
        errors.append(f"{cid}: schema_version must be 1")
    if not isinstance(case.get("case_id"), str) or not case.get("case_id", "").strip():
        errors.append(f"{cid}: case_id must be non-empty string")
    if not isinstance(case.get("name"), str) or not case.get("name", "").strip():
        errors.append(f"{cid}: name must be non-empty string")
    if not isinstance(case.get("era"), str) or not case.get("era", "").strip():
        errors.append(f"{cid}: era must be non-empty string")
    if case.get("public_figure") is not True:
        errors.append(f"{cid}: public_figure must be true")
    if case.get("deceased") is not True:
        errors.append(f"{cid}: deceased must be true")
    confidence = case.get("birth_time_confidence")
    if confidence not in BIRTH_CONFIDENCES:
        errors.append(f"{cid}: invalid birth_time_confidence {confidence!r}")
    eligible = confidence in ELIGIBLE_CONFIDENCES
    birth = case.get("birth_data")
    if not isinstance(birth, dict):
        errors.append(f"{cid}: birth_data must be mapping")
        birth = {}
    else:
        extra_birth = sorted(set(birth) - BIRTH_DATA_KEYS)
        if extra_birth:
            errors.append(f"{cid}: birth_data unknown keys {extra_birth}")
        for key in ("calendar", "date", "gender", "location"):
            if birth.get(key) in (None, ""):
                errors.append(f"{cid}: birth_data missing {key}")
        if birth.get("calendar") not in (None, "solar", "lunar"):
            errors.append(f"{cid}: birth_data calendar invalid {birth.get('calendar')!r}")
        if eligible:
            if not isinstance(birth.get("time"), str) or not birth.get("time", "").strip():
                errors.append(f"{cid}: eligible birth_time_confidence requires birth_data.time")
        else:
            if birth.get("time") not in (None, ""):
                errors.append(f"{cid}: {confidence} case must not provide guessed birth time")
    if confidence in {"date_only", "unknown"} and eligible:
        errors.append(f"{cid}: ineligible time confidence marked eligible")
    birth_location = case.get("birth_location")
    if not isinstance(birth_location, dict):
        errors.append(f"{cid}: birth_location must be a mapping")
        birth_location = {}
    else:
        extra_bl = sorted(set(birth_location) - {"documented_birthplace", "chart_location", "basis", "offset_note"})
        if extra_bl:
            errors.append(f"{cid}: birth_location unknown keys {extra_bl}")
        for key in ("documented_birthplace", "chart_location", "basis"):
            if not isinstance(birth_location.get(key), str) or not birth_location.get(key, "").strip():
                errors.append(f"{cid}: birth_location missing or invalid {key}")
        basis = birth_location.get("basis")
        if basis not in {"documented_city", "proxy"}:
            errors.append(f"{cid}: birth_location basis invalid {basis!r}")
        chart_loc = birth_location.get("chart_location")
        if isinstance(chart_loc, str) and chart_loc not in _supported_cities():
            errors.append(f"{cid}: birth_location chart_location not in supported city table: {chart_loc!r}")
        if isinstance(birth, dict) and chart_loc and birth.get("location") != chart_loc:
            errors.append(f"{cid}: birth_data.location {birth.get('location')!r} != birth_location.chart_location {chart_loc!r}")
        if basis == "proxy":
            if not isinstance(birth_location.get("offset_note"), str) or not birth_location.get("offset_note", "").strip():
                errors.append(f"{cid}: proxy birth_location requires non-empty offset_note")
        elif basis == "documented_city":
            documented_birth = birth_location.get("documented_birthplace")
            if not isinstance(documented_birth, str) or (
                documented_birth != chart_loc and chart_loc not in documented_birth
            ):
                errors.append(
                    f"{cid}: documented_city requires documented_birthplace to match chart_location"
                )
        if "offset_note" in birth_location and not isinstance(birth_location.get("offset_note"), str):
            errors.append(f"{cid}: birth_location offset_note must be string")
    birth_time_basis = case.get("birth_time_basis")
    if not isinstance(birth_time_basis, str) or not birth_time_basis.strip():
        errors.append(f"{cid}: birth_time_basis must be non-empty string")
    birth_sources = case.get("birth_sources")
    if not isinstance(birth_sources, list) or not birth_sources:
        errors.append(f"{cid}: birth_sources must be non-empty list")
    else:
        for idx, src in enumerate(birth_sources):
            for err in _check_source(src):
                errors.append(f"{cid}: birth_sources[{idx}]: {err}")
        if eligible and not any(isinstance(s, dict) and isinstance(s.get("locator"), str) and s.get("locator", "").strip() for s in birth_sources):
            errors.append(f"{cid}: eligible cases require birth_sources with non-empty locator for birth time basis")
    conflicts = case.get("birth_data_conflicts")
    if not isinstance(conflicts, list):
        errors.append(f"{cid}: birth_data_conflicts must be a list")
    else:
        for idx, c in enumerate(conflicts):
            if not isinstance(c, dict):
                errors.append(f"{cid}: birth_data_conflicts[{idx}] must be mapping")
                continue
            if set(c) - {"field", "description", "resolution"}:
                errors.append(f"{cid}: birth_data_conflicts[{idx}] unknown keys")
            if not isinstance(c.get("field"), str) or not c.get("field", "").strip():
                errors.append(f"{cid}: birth_data_conflicts[{idx}] missing field")
            if not isinstance(c.get("description"), str) or not c.get("description", "").strip():
                errors.append(f"{cid}: birth_data_conflicts[{idx}] missing description")
    events = case.get("biography_events")
    event_ids: set[str] = set()
    if not isinstance(events, list) or not events:
        errors.append(f"{cid}: biography_events must be non-empty list")
        events = []
    for idx, event in enumerate(events):
        label = f"{cid}: biography_events[{idx}]"
        if not isinstance(event, dict):
            errors.append(f"{label}: must be mapping")
            continue
        extra = sorted(set(event) - {"event_id", "event_type", "year", "age", "date_text", "summary", "source_kind", "citation", "certainty"})
        if extra:
            errors.append(f"{label}: unknown keys {extra}")
        eid = event.get("event_id")
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"{label}: event_id must be non-empty")
        elif eid in event_ids:
            errors.append(f"{cid}: duplicate event_id {eid}")
        else:
            event_ids.add(eid)
        if event.get("event_type") not in EVENT_TYPES:
            errors.append(f"{label}: invalid event_type {event.get('event_type')!r}")
        year = event.get("year")
        age = event.get("age")
        if year is None and age is None:
            errors.append(f"{label}: requires year or age")
        if year is not None and (not isinstance(year, int) or isinstance(year, bool)):
            errors.append(f"{label}: year must be integer")
        if age is not None and (not isinstance(age, int) or isinstance(age, bool)):
            errors.append(f"{label}: age must be integer")
        if not isinstance(event.get("summary"), str) or not event.get("summary", "").strip():
            errors.append(f"{label}: summary must be non-empty")
        if event.get("source_kind") not in NON_ASTROLOGY_SOURCE_KINDS:
            errors.append(f"{label}: invalid or forbidden source_kind {event.get('source_kind')!r}")
        if not isinstance(event.get("citation"), str) or not event.get("citation", "").strip():
            errors.append(f"{label}: citation must be non-empty")
        if event.get("certainty") not in CERTAINTIES:
            errors.append(f"{label}: invalid certainty {event.get('certainty')!r}")
        if "date_text" in event and not isinstance(event.get("date_text"), str):
            errors.append(f"{label}: date_text must be string")
    checks = case.get("pre_registered_checks")
    check_ids: set[str] = set()
    if not isinstance(checks, list):
        errors.append(f"{cid}: pre_registered_checks must be a list")
        checks = []
    if confidence in {"date_only", "unknown"} and checks:
        errors.append(f"{cid}: date_only/unknown cases must have empty pre_registered_checks")
    if eligible and len(checks) < 2:
        errors.append(f"{cid}: eligible cases require at least two pre_registered_checks")
    if entry_ids is None or rule_ids is None:
        entry_ids_loaded, rule_ids_loaded = _load_entries_ids_and_rules()
        entry_ids = entry_ids if entry_ids is not None else entry_ids_loaded
        rule_ids = rule_ids if rule_ids is not None else rule_ids_loaded
    for idx, check in enumerate(checks):
        label = f"{cid}: pre_registered_checks[{idx}]"
        if not isinstance(check, dict):
            errors.append(f"{label}: must be mapping")
            continue
        allowed = {"check_id", "event_ids", "topic", "palace", "layer_scope", "entry_ids", "rule_ids", "question"}
        required = {"check_id", "event_ids", "topic", "palace", "layer_scope", "entry_ids", "question"}
        extra = sorted(set(check) - allowed)
        missing = sorted(required - set(check))
        if extra:
            errors.append(f"{label}: unknown keys {extra}")
        if missing:
            errors.append(f"{label}: missing keys {missing}")
        cid_check = check.get("check_id")
        if not isinstance(cid_check, str) or not cid_check.strip():
            errors.append(f"{label}: check_id must be non-empty")
        elif cid_check in check_ids:
            errors.append(f"{cid}: duplicate check_id {cid_check}")
        else:
            check_ids.add(cid_check)
        ev_ids = check.get("event_ids")
        if not isinstance(ev_ids, list) or not ev_ids or any(not isinstance(x, str) for x in ev_ids):
            errors.append(f"{label}: event_ids must be non-empty list of strings")
        else:
            missing_events = sorted(x for x in ev_ids if x not in event_ids)
            if missing_events:
                errors.append(f"{label}: unknown event_ids {missing_events}")
        if not isinstance(check.get("topic"), str) or not check.get("topic", "").strip():
            errors.append(f"{label}: topic must be non-empty")
        if check.get("palace") not in CANONICAL_PALACES:
            errors.append(f"{label}: invalid palace {check.get('palace')!r}")
        if check.get("layer_scope") not in CHECK_LAYER_SCOPES:
            errors.append(f"{label}: invalid layer_scope {check.get('layer_scope')!r}")
        eids = check.get("entry_ids")
        if not isinstance(eids, list) or not eids or any(not isinstance(x, str) for x in eids):
            errors.append(f"{label}: entry_ids must be non-empty list of strings")
        else:
            bad = sorted(x for x in eids if x not in entry_ids)
            if bad:
                errors.append(f"{label}: unknown entry_ids {bad}")
        rids = check.get("rule_ids")
        if rids is not None:
            if not isinstance(rids, list) or any(not isinstance(x, str) for x in rids):
                errors.append(f"{label}: rule_ids must be list of strings")
            else:
                bad_rules = sorted(x for x in rids if x not in rule_ids)
                if bad_rules:
                    errors.append(f"{label}: unknown rule_ids {bad_rules}")
        if not isinstance(check.get("question"), str) or not check.get("question", "").strip():
            errors.append(f"{label}: question must be non-empty")
    if build_charts and eligible and not errors:
        try:
            build_chart(birth, ruleset=_cached_anshing_rules())
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{cid}: eligible birth_data cannot build chart: {exc}")
    return errors


def validate_alignments_shape(
    alignment_doc: Any,
    case: dict[str, Any] | None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(alignment_doc, dict):
        return ["alignment document must be a mapping"]
    extra = sorted(set(alignment_doc) - {"schema_version", "case_id", "alignments"})
    if extra:
        errors.append(f"alignment document: unknown keys {extra}")
    cid = str(alignment_doc.get("case_id") or (case or {}).get("case_id") or "<case>")
    if alignment_doc.get("schema_version") != 1:
        errors.append(f"{cid}: alignment schema_version must be 1")
    if case is not None and alignment_doc.get("case_id") != case.get("case_id"):
        errors.append(f"{cid}: alignment case_id does not match case")
    alignments = alignment_doc.get("alignments")
    if not isinstance(alignments, list):
        return errors + [f"{cid}: alignments must be a list"]
    checks = case.get("pre_registered_checks") if isinstance(case, dict) else []
    check_ids = {
        str(c.get("check_id")) for c in (checks or []) if isinstance(c, dict) and c.get("check_id")
    }
    confidence = case.get("birth_time_confidence") if isinstance(case, dict) else None
    if confidence in {"date_only", "unknown"} and alignments:
        errors.append(f"{cid}: date_only/unknown case must have no alignment records")
    seen: set[str] = set()
    for idx, item in enumerate(alignments):
        label = f"{cid}: alignments[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: must be mapping")
            continue
        extra_item = sorted(set(item) - {"check_id", "outcome", "rationale", "notes"})
        if extra_item:
            errors.append(f"{label}: unknown keys {extra_item}")
        check_id = item.get("check_id")
        if not isinstance(check_id, str) or not check_id.strip():
            errors.append(f"{label}: check_id must be non-empty")
            continue
        if check_id in seen:
            errors.append(f"{cid}: duplicate alignment for check_id {check_id}")
        seen.add(check_id)
        if check_id not in check_ids:
            errors.append(f"{label}: unknown or unregistered check_id {check_id}")
        if item.get("outcome") not in ALIGNMENT_OUTCOMES:
            errors.append(f"{label}: invalid outcome {item.get('outcome')!r}")
        rationale = item.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"{label}: rationale must be non-empty")
        else:
            chk = next((c for c in (checks or []) if isinstance(c, dict) and c.get("check_id") == check_id), None)
            if chk:
                ev_ids = [str(x) for x in (chk.get("event_ids") or [])]
                ref_ids = [str(x) for x in (chk.get("entry_ids") or [])] + [str(x) for x in (chk.get("rule_ids") or [])]
                if not any(x and x in rationale for x in ev_ids):
                    errors.append(f"{label}: rationale must cite its event_id")
                if not any(x and x in rationale for x in ref_ids):
                    errors.append(f"{label}: rationale must cite an entry_id or rule_id")
        if "notes" in item and not isinstance(item.get("notes"), str):
            errors.append(f"{label}: notes must be string")
    if case is not None:
        missing = sorted(x for x in check_ids if x not in seen)
        if missing:
            errors.append(f"{cid}: missing alignments for pre-registered checks {missing}")
    return errors


def load_curated(directory: Path | str | None = None) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    root = Path(directory) if directory is not None else BIO_DIR
    manifest_path = root / "manifest.yaml"
    if not manifest_path.exists():
        raise BiographyError(f"Biography manifest not found: {manifest_path}")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    if not isinstance(manifest, dict):
        raise BiographyError("biography manifest must be a mapping")
    case_files = manifest.get("cases")
    alignment_files = manifest.get("alignments")
    if not isinstance(case_files, list) or not isinstance(alignment_files, list):
        raise BiographyError("manifest cases/alignments must be lists")
    cases: dict[str, dict[str, Any]] = {}
    for rel in case_files:
        path = root / str(rel)
        if not path.exists():
            raise BiographyError(f"Case file not found: {path}")
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        cid = str(doc.get("case_id")) if isinstance(doc, dict) else None
        if not cid:
            raise BiographyError(f"{rel}: missing case_id")
        if cid in cases:
            raise BiographyError(f"duplicate case_id: {cid}")
        cases[cid] = doc
    alignments: dict[str, dict[str, Any]] = {}
    for rel in alignment_files:
        path = root / str(rel)
        if not path.exists():
            raise BiographyError(f"Alignment file not found: {path}")
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        cid = str(doc.get("case_id")) if isinstance(doc, dict) else None
        if not cid:
            raise BiographyError(f"{rel}: alignment missing case_id")
        if cid in alignments:
            raise BiographyError(f"duplicate alignment case_id: {cid}")
        alignments[cid] = doc
    return manifest, cases, alignments


def validate_biography_data(
    cases: dict[str, dict[str, Any]],
    alignments: dict[str, dict[str, Any]],
    *,
    require_batch: bool = True,
    build_charts: bool = False,
) -> list[str]:
    errors: list[str] = []
    if set(cases) != set(alignments):
        missing = sorted(set(cases) - set(alignments))
        extra = sorted(set(alignments) - set(cases))
        if missing:
            errors.append(f"biography: missing alignment files for cases {missing}")
        if extra:
            errors.append(f"biography: alignment files for unknown cases {extra}")
    if require_batch:
        if not (8 <= len(cases) <= 12):
            errors.append(f"biography batch: case_count {len(cases)} outside 8-12")
    entry_ids: set[str] | None = None
    rule_ids: set[str] | None = None
    if cases:
        entry_ids, rule_ids = _load_entries_ids_and_rules()
    for cid, case in sorted(cases.items()):
        errors.extend(
            validate_case_shape(
                case,
                entry_ids=entry_ids,
                rule_ids=rule_ids,
                build_charts=build_charts,
            )
        )
        if cid in alignments:
            errors.extend(validate_alignments_shape(alignments[cid], case))
    all_rationales: list[str] = []
    all_outcomes: list[str] = []
    for doc in alignments.values():
        if isinstance(doc, dict):
            for item in doc.get("alignments") or []:
                if isinstance(item, dict):
                    if isinstance(item.get("rationale"), str) and item.get("rationale", "").strip():
                        all_rationales.append(item["rationale"].strip())
                    if isinstance(item.get("outcome"), str):
                        all_outcomes.append(item["outcome"])
    if len(all_rationales) != len(set(all_rationales)):
        errors.append("biography alignment: duplicate rationale boilerplate detected")
    if require_batch:
        if len(set(all_outcomes)) < 2:
            errors.append("biography batch: alignment outcomes must not all be identical")
        eligible = [
            c for c in cases.values()
            if isinstance(c, dict)
            and c.get("birth_time_confidence") in ELIGIBLE_CONFIDENCES
        ]
        ineligible = [
            c for c in cases.values()
            if isinstance(c, dict)
            and c.get("birth_time_confidence") in {"date_only", "unknown"}
        ]
        if len(eligible) < 6:
            errors.append(f"biography batch: eligible cases {len(eligible)} < 6")
        if len(ineligible) < 2:
            errors.append(f"biography batch: limitation cases {len(ineligible)} < 2")
        outcomes: list[str] = []
        for doc in alignments.values():
            if isinstance(doc, dict):
                for item in doc.get("alignments") or []:
                    if isinstance(item, dict) and isinstance(item.get("outcome"), str):
                        outcomes.append(item["outcome"])
        if not any(o in {"contradicted", "inconclusive"} for o in outcomes):
            errors.append(
                "biography batch: requires at least one contradicted or inconclusive alignment"
            )
        locations = {
            str((c.get("birth_location") or {}).get("chart_location"))
            for c in cases.values()
            if isinstance(c, dict) and isinstance(c.get("birth_location"), dict)
        }
        if len(locations) < 2 or locations == {"洛陽"}:
            errors.append("biography batch: birth locations must not all default to 洛陽 / identical")
    return errors


def validate_biography(
    directory: Path | str | None = None,
    *,
    require_batch: bool = True,
    check_generated: bool = True,
) -> list[str]:
    try:
        manifest, cases, alignments = load_curated(directory)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    errors = validate_biography_data(
        cases, alignments, require_batch=require_batch, build_charts=False
    )
    if errors:
        return errors
    if check_generated:
        root = Path(directory) if directory is not None else BIO_DIR
        report_path = root / str(manifest.get("report") or "reports/alignment.jsonl")
        summary_path = root / str(manifest.get("summary") or "reports/summary.json")
        if not report_path.exists():
            errors.append(f"biography report missing: {report_path}")
        if not summary_path.exists():
            errors.append(f"biography summary missing: {summary_path}")
    return errors


def _canonical_hash(obj: Any) -> str:
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _event_year(event: dict[str, Any], birth: dict[str, Any]) -> int:
    if isinstance(event.get("year"), int):
        return int(event["year"])
    if isinstance(event.get("age"), int):
        date_str = str(birth.get("date", ""))
        try:
            return int(date_str.split("-")[0]) + int(event["age"])
        except Exception:  # noqa: BLE001
            pass
    raise BiographyError(f"event {event.get('event_id')} has no usable year/age")


def _evaluate_entry_on_layer(
    entry: dict[str, Any],
    chart: dict[str, Any],
    layer: str,
    palace: str,
) -> dict[str, Any]:
    evidence: list[dict[str, Any]] = []
    statuses: list[str] = []
    for hint in entry.get("chart_facts") or []:
        if not isinstance(hint, dict):
            continue
        template = str(hint.get("fact"))
        fact = template.replace("{palace}", palace) if "{palace}" in template else template
        op = str(hint.get("op"))
        expected = hint.get("value")
        try:
            result = resolve_fact(chart, fact, layer)
        except Exception as exc:  # noqa: BLE001
            statuses.append("unknown")
            evidence.append({
                "fact": fact,
                "op": op,
                "expected": expected,
                "actual": None,
                "status": "unknown",
                "borrowed_from": [],
                "reason": str(exc),
            })
            continue
        if not result.found:
            reason = result.reason or f"missing_fact: {fact}"
            status = "not_applicable" if str(reason).startswith("layer_not_available") else "unknown"
            statuses.append(status)
            evidence.append({
                "fact": fact,
                "op": op,
                "expected": expected,
                "actual": None,
                "status": status,
                "borrowed_from": list(result.borrowed_from),
                "reason": reason,
            })
            continue
        from scripts.inference.engine import _apply_op

        outcome = _apply_op(op, result.value, expected)
        status = "matched" if outcome is True else "unmatched" if outcome is False else "unknown"
        statuses.append(status)
        evidence.append({
            "fact": fact,
            "op": op,
            "expected": expected,
            "actual": result.value,
            "status": status,
            "borrowed_from": list(result.borrowed_from),
            "reason": None if outcome is not None else "unknown_op_result",
        })
    if "unmatched" in statuses:
        agg = "unmatched"
    elif "unknown" in statuses:
        agg = "unknown"
    elif "not_applicable" in statuses:
        agg = "not_applicable"
    else:
        agg = "matched"
    return {
        "entry_id": entry.get("entry_id"),
        "title": entry.get("title"),
        "section_id": entry.get("section_id"),
        "domain": entry.get("domain"),
        "review_status": entry.get("review_status"),
        "status": agg,
        "evidence": evidence,
    }


def _build_reports_data(
    cases: dict[str, dict[str, Any]],
    alignments: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entries_catalog = _cached_entries_catalog()
    entries_by_id = {str(e["entry_id"]): e for e in entries_catalog}
    ruleset = _cached_validated_ruleset()
    linked_rules: dict[str, list[str]] = {}
    for rule in ruleset.rules:
        if not isinstance(rule, dict):
            continue
        for ref in rule.get("knowledge_refs") or []:
            if isinstance(ref, dict) and ref.get("entry_id"):
                linked_rules.setdefault(str(ref["entry_id"]), []).append(str(rule["rule_id"]))
    ansing = _cached_anshing_rules()
    report_records: list[dict[str, Any]] = []
    limitation_records: list[dict[str, Any]] = []
    source_kinds: Counter[str] = Counter()
    location_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    rule_status_counts: Counter[str] = Counter()
    eligible_case_count = 0
    checks_with_matched_rule = 0
    total_matched_rule_results = 0
    total_eligible_checks = 0
    for cid in sorted(cases):
        case = cases[cid]
        confidence = case.get("birth_time_confidence")
        eligible = confidence in ELIGIBLE_CONFIDENCES
        if isinstance(case.get("birth_location"), dict):
            location_counts[str(case["birth_location"].get("chart_location") or "<missing>")] += 1
        for src in case.get("birth_sources") or []:
            if isinstance(src, dict) and src.get("source_kind"):
                source_kinds[str(src["source_kind"])] += 1
        for event in case.get("biography_events") or []:
            if isinstance(event, dict) and event.get("source_kind"):
                source_kinds[str(event["source_kind"])] += 1
        if not eligible:
            limitation_records.append({
                "case_id": cid,
                "name": case.get("name"),
                "birth_time_confidence": confidence,
                "reason": "birth time insufficient; limitation case only, excluded from rule-hit statistics",
            })
            continue
        eligible_case_count += 1
        alignment_doc = alignments.get(cid) or {}
        alignment_by_check = {
            str(a.get("check_id")): a
            for a in alignment_doc.get("alignments") or []
            if isinstance(a, dict)
        }
        events_by_id = {
            str(e.get("event_id")): e
            for e in case.get("biography_events") or []
            if isinstance(e, dict)
        }
        for check in sorted(case.get("pre_registered_checks") or [], key=lambda c: str(c.get("check_id"))):
            if not isinstance(check, dict) or not eligible:
                continue
            total_eligible_checks += 1
            layer = str(check.get("layer_scope"))
            event_ids = [str(x) for x in check.get("event_ids") or []]
            event_years = sorted(
                {_event_year(events_by_id[eid], case["birth_data"]) for eid in event_ids if eid in events_by_id}
            )
            query = None
            if layer != "natal":
                if not event_years:
                    raise BiographyError(f"{cid}/{check.get('check_id')}: layer {layer} needs event year")
                query = {"year": event_years[0], "month": 1, "day": 1, "hour": "12:00"}
            chart = build_chart(case["birth_data"], ruleset=ansing, query=query)
            chart_hash = _canonical_hash(chart)
            entry_ids = [str(x) for x in check.get("entry_ids") or []]
            selected_entry_ids = set(entry_ids)
            requested_rule_ids = (
                {str(x) for x in check.get("rule_ids")} if check.get("rule_ids") else None
            )
            entry_results: list[dict[str, Any]] = []
            for eid in entry_ids:
                entry = entries_by_id.get(eid)
                if entry is None:
                    raise BiographyError(f"{cid}/{check.get('check_id')}: unknown entry {eid}")
                entry_results.append(
                    _evaluate_entry_on_layer(entry, chart, layer, str(check.get("palace")))
                )
            selected_rule_ids = requested_rule_ids
            if selected_rule_ids is None:
                selected_rule_ids = {
                    rid for eid in selected_entry_ids for rid in linked_rules.get(eid, [])
                }
            subset_rules = [
                r for r in ruleset.rules
                if isinstance(r, dict) and r.get("rule_id") in selected_rule_ids
            ]
            subset_ruleset = InferenceRuleset(
                ruleset.directory,
                ruleset.manifest,
                ruleset.sources,
                ruleset.document,
                subset_rules,
                ruleset.rule_documents,
            )
            evaluation = evaluate_rules(chart, subset_ruleset, include_draft=True)
            rule_results = [
                r for r in evaluation.get("results", [])
                if r.get("rule_id") in selected_rule_ids and r.get("scope") == layer
            ]
            rule_results.sort(key=lambda r: (str(r.get("rule_id")), str(r.get("scope"))))
            matched_rules = [r for r in rule_results if r.get("status") == "matched"]
            if matched_rules:
                checks_with_matched_rule += 1
            total_matched_rule_results += len(matched_rules)
            for r in rule_results:
                rule_status_counts[str(r.get("status"))] += 1
            alignment = alignment_by_check.get(str(check.get("check_id"))) or {}
            outcome = str(alignment.get("outcome"))
            outcome_counts[outcome] += 1
            report_records.append({
                "case_id": cid,
                "case_name": case.get("name"),
                "check_id": check.get("check_id"),
                "eligible": True,
                "birth_time_confidence": confidence,
                "topic": check.get("topic"),
                "palace": check.get("palace"),
                "layer_scope": layer,
                "event_ids": event_ids,
                "event_years": event_years,
                "chart_query": query,
                "chart_hash": chart_hash,
                "entry_results": entry_results,
                "rule_results": rule_results,
                "alignment": {
                    "outcome": outcome,
                    "rationale": alignment.get("rationale"),
                },
            })
    report_records.sort(key=lambda r: (str(r["case_id"]), str(r["check_id"])))
    limitation_records.sort(key=lambda r: str(r["case_id"]))
    summary = {
        "schema_version": 1,
        "case_count": len(cases),
        "eligible_case_count": eligible_case_count,
        "ineligible_case_count": len(cases) - eligible_case_count,
        "birth_time_confidence_counts": {
            k: int(v)
            for k, v in sorted(Counter(str(c.get("birth_time_confidence")) for c in cases.values()).items())
        },
        "source_kind_counts": {k: int(source_kinds[k]) for k in sorted(source_kinds)},
        "birth_location_counts": {k: int(location_counts[k]) for k in sorted(location_counts)},
        "alignment_outcome_counts": {k: int(outcome_counts[k]) for k in sorted(outcome_counts)},
        "rationale_unique_count": len({
            str(item.get("rationale"))
            for doc in alignments.values() if isinstance(doc, dict)
            for item in (doc.get("alignments") or [])
            if isinstance(item, dict) and isinstance(item.get("rationale"), str)
        }),
        "eligible_check_count": total_eligible_checks,
        "checks_with_matched_rule": checks_with_matched_rule,
        "total_matched_rule_results": total_matched_rule_results,
        "rule_result_status_counts": {k: int(rule_status_counts[k]) for k in sorted(rule_status_counts)},
        "contradicted_or_inconclusive_count": int(
            sum(outcome_counts[k] for k in ("contradicted", "inconclusive"))
        ),
        "limitation_case_ids": [r["case_id"] for r in limitation_records],
        "limitation_cases": limitation_records,
        "batch_thresholds": {
            "case_count_8_12": 8 <= len(cases) <= 12,
            "eligible_at_least_6": eligible_case_count >= 6,
            "limitation_at_least_2": len(cases) - eligible_case_count >= 2,
            "non_all_supported_calibration": any(
                outcome_counts[k] > 0 for k in ("contradicted", "inconclusive")
            ),
        },
    }
    return report_records, summary


def serialize_report(records: list[dict[str, Any]]) -> str:
    return "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records
    )


def serialize_summary(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def validate_alignment_power(
    cases: dict[str, dict[str, Any]],
    alignments: dict[str, dict[str, Any]],
) -> list[str]:
    records, summary = _build_reports_data(cases, alignments)
    errors: list[str] = []
    if len(records) < 12:
        errors.append(f"biography checks: requires at least 12 eligible checks, got {len(records)}")
    matched_checks = sum(
        1 for r in records if any(rr.get("status") == "matched" for rr in r.get("rule_results", []))
    )
    if matched_checks < 4:
        errors.append(f"biography checks: requires at least 4 checks with matched draft rule evidence, got {matched_checks}")
    outcomes = [r["alignment"]["outcome"] for r in records]
    if len(set(outcomes)) < 2:
        errors.append("biography checks: alignment outcomes must not all be identical")
    if not any(o in {"contradicted", "inconclusive"} for o in outcomes):
        errors.append("biography checks: requires at least one contradicted or inconclusive outcome")
    if summary.get("contradicted_or_inconclusive_count", 0) < 1:
        errors.append("biography checks: contradicted_or_inconclusive_count must be >=1")
    rationales = [str(r["alignment"].get("rationale")) for r in records]
    if len(rationales) != len(set(rationales)):
        errors.append("biography checks: duplicate rationale boilerplate detected")
    return errors


def build_reports(
    directory: Path | str | None = None,
    *,
    write: bool = True,
    require_batch: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest, cases, alignments = load_curated(directory)
    errors = validate_biography_data(
        cases, alignments, require_batch=require_batch, build_charts=True
    )
    if not errors and require_batch:
        errors.extend(validate_alignment_power(cases, alignments))
    if errors:
        raise BiographyError(
            f"biography validation failed ({len(errors)} error(s)): " + "; ".join(errors[:5])
        )
    records, summary = _build_reports_data(cases, alignments)
    if write:
        root = Path(directory) if directory is not None else BIO_DIR
        report_path = root / str(manifest.get("report") or "reports/alignment.jsonl")
        summary_path = root / str(manifest.get("summary") or "reports/summary.json")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(serialize_report(records), encoding="utf-8")
        summary_path.write_text(serialize_summary(summary), encoding="utf-8")
    return records, summary


def validate_biography_full(
    directory: Path | str | None = None,
    *,
    require_batch: bool = True,
    check_generated: bool = True,
) -> list[str]:
    manifest, cases, alignments = load_curated(directory)
    errors = validate_biography_data(
        cases, alignments, require_batch=require_batch, build_charts=False
    )
    if errors:
        return errors
    if require_batch:
        errors.extend(validate_alignment_power(cases, alignments))
        if errors:
            return errors
    records, summary = _build_reports_data(cases, alignments)
    if check_generated:
        root = Path(directory) if directory is not None else BIO_DIR
        report_path = root / str(manifest.get("report") or "reports/alignment.jsonl")
        summary_path = root / str(manifest.get("summary") or "reports/summary.json")
        if not report_path.exists():
            errors.append(f"biography report missing: {report_path}")
        elif report_path.read_text(encoding="utf-8") != serialize_report(records):
            errors.append("biography alignment.jsonl is out of date; run scripts.kb.biography build")
        if not summary_path.exists():
            errors.append(f"biography summary missing: {summary_path}")
        elif summary_path.read_text(encoding="utf-8") != serialize_summary(summary):
            errors.append("biography summary.json is out of date; run scripts.kb.biography build")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and report biography alignment corpus")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "validate", "summary", "report"):
        p = sub.add_parser(name)
        p.add_argument("--biography-dir", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            errors = validate_biography_full(args.biography_dir)
            if errors:
                print(f"biography invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("biography valid")
            return 0
        if args.command == "summary":
            errors = validate_biography_full(args.biography_dir)
            if errors:
                raise BiographyError("; ".join(errors[:5]))
            _records, summary = build_reports(args.biography_dir, write=False)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command in {"build", "report"}:
            records, summary = build_reports(args.biography_dir, write=True)
            print(
                "biography report built: "
                + json.dumps(
                    {"record_count": len(records), **summary}, ensure_ascii=False, sort_keys=True
                )
            )
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
