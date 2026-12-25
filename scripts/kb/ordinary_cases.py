"""Validation and deterministic reports for the modern ordinary-person case corpus."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.engine import evaluate_rules
from scripts.inference.ruleset import load_ruleset as load_inference_ruleset, validate_ruleset
from scripts.kb import index as index_mod
from scripts.kb.consult import build_consultation_packet
from scripts.kb.common import ROOT
from zwds.chart import build_chart
from zwds.rules import load_ruleset as load_anshing_rules

ORDINARY_DIR = ROOT / "docs/kb/cases/ordinary"
CASES_PATH = ORDINARY_DIR / "cases.yaml"
REPORT_PATH = ORDINARY_DIR / "reports/charts.jsonl"
SUMMARY_PATH = ORDINARY_DIR / "reports/summary.json"

ALLOWED_SOURCE_KINDS = {
    "public_case_study", "public_forum_post", "public_blog_post", "public_web_case",
}
ALLOWED_SOURCE_LANGUAGES = {"zh-Hant", "zh-Hans", "en", "ja", "ko", "mixed", "other"}
ALLOWED_SOURCE_PLATFORMS = {"ptt", "reddit", "dcard", "forum", "blog", "website", "social", "other"}
ALLOWED_SOURCE_SCHOOLS = {
    "ziwei", "bazi", "western_astrology", "other_chinese_astrology",
    "mixed", "other", "unspecified",
}
NON_ZIWEI_SCHOOLS = {"bazi", "western_astrology", "other_chinese_astrology", "mixed", "other"}
ALLOWED_CALENDARS = {"solar", "lunar"}
ALLOWED_GENDERS = {"male", "female"}
ALLOWED_CONFIDENCES = {"branch_only", "approximate_time", "documented_time"}
ALLOWED_TIME_BASES = {"branch_midpoint", "reported_time", "approximate"}
ALLOWED_TOPICS = {
    "chart_example", "birth_selection", "work_career", "relationship_marriage",
    "family_children", "health", "finance", "education", "migration", "other",
}
REQUIRED_CASE_KEYS = {
    "case_id", "source", "birth_data", "birth_time_confidence", "time_basis",
    "presenting_topics", "life_facts", "notes",
}
OPTIONAL_CASE_KEYS = {
    "source_chart_claims", "reported_birth_place", "reported_time_source",
    "source_article_id", "corpus_tier", "collection_batch", "curation_notes",
}
ALLOWED_CORPUS_TIERS = {"calibration", "holdout", "collection"}
EVAL_CONFIG_FILENAME = "evaluation_config.yaml"
DEFAULT_EVAL_CONFIG = {
    "schema_version": 1,
    "active_tiers": ["calibration", "holdout"],
    "sample_size": None,
    "sample_seed": "ordinary-eval-v1",
}
REQUIRED_SOURCE_KEYS = {
    "source_kind", "source_url", "source_title", "retrieved_at", "anonymized",
}
OPTIONAL_SOURCE_KEYS = {
    "source_language", "source_platform", "source_school",
    "interpretation_not_ground_truth", "translation_note",
}
REQUIRED_BIRTH_KEYS = {
    "calendar", "date", "time", "time_branch", "gender", "location", "location_assumption",
}
FORBIDDEN_PII_KEYS = {
    "name", "real_name", "username", "user", "author", "email", "e-mail", "phone",
    "mobile", "ip", "address", "contact", "account", "facebook", "line_id",
}
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
PII_PATTERN = re.compile(r"(?:https?://|www\.|[\w.+-]+@[\w.-]+\.\w+|\b09\d{2}[- ]?\d{3}[- ]?\d{3}\b|\b\d{1,3}(?:\.\d{1,3}){3}\b)")


class OrdinaryCaseError(RuntimeError):
    """Raised for malformed ordinary-case corpus or report failures."""


@lru_cache(maxsize=1)
def _ansing_rules():
    return load_anshing_rules()


@lru_cache(maxsize=1)
def _supported_cities() -> set[str]:
    rows = _ansing_rules().table("time.city_offsets").get("rows", [])
    return {str(row.get("city")) for row in rows if row.get("city")}


def load_case_document(directory: Path | str | None = None) -> dict[str, Any]:
    root = Path(directory) if directory is not None else ORDINARY_DIR
    path = root / "cases.yaml"
    if not path.exists():
        raise OrdinaryCaseError(f"Ordinary cases file not found: {path}")
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise OrdinaryCaseError(f"Invalid ordinary cases YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise OrdinaryCaseError("ordinary cases YAML must be a mapping")
    return doc


def load_cases(directory: Path | str | None = None) -> list[dict[str, Any]]:
    root = Path(directory) if directory is not None else ORDINARY_DIR
    doc = load_case_document(root)
    cases = doc.get("cases")
    if not isinstance(cases, list):
        raise OrdinaryCaseError("ordinary cases YAML must contain a cases list")
    out = [case for case in cases if isinstance(case, dict)]
    shards_dir = root / "cases.d"
    if shards_dir.exists():
        for shard in sorted(shards_dir.glob("*.yaml")):
            try:
                sdoc = yaml.safe_load(shard.read_text(encoding="utf-8")) or {}
            except Exception as exc:  # noqa: BLE001
                raise OrdinaryCaseError(f"Invalid ordinary cases shard {shard}: {exc}") from exc
            if not isinstance(sdoc, dict) or not isinstance(sdoc.get("cases"), list):
                raise OrdinaryCaseError(f"ordinary cases shard must contain a cases list: {shard}")
            out.extend(case for case in sdoc["cases"] if isinstance(case, dict))
    return out


def load_eval_config(directory: Path | str | None = None) -> dict[str, Any]:
    root = Path(directory) if directory is not None else ORDINARY_DIR
    path = root / EVAL_CONFIG_FILENAME
    if not path.exists():
        return dict(DEFAULT_EVAL_CONFIG)
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise OrdinaryCaseError(f"Invalid evaluation config YAML: {exc}") from exc
    if not isinstance(cfg, dict):
        raise OrdinaryCaseError("evaluation config must be a mapping")
    errors = validate_eval_config(cfg)
    if errors:
        raise OrdinaryCaseError("; ".join(errors[:5]))
    return cfg


def validate_eval_config(cfg: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(cfg, dict):
        return ["evaluation config must be a mapping"]
    extra = sorted(set(cfg) - {"schema_version", "active_tiers", "sample_size", "sample_seed"})
    if extra:
        errors.append(f"evaluation config unknown keys {extra}")
    if cfg.get("schema_version", 1) != 1:
        errors.append("evaluation config schema_version must be 1")
    tiers = cfg.get("active_tiers")
    if not isinstance(tiers, list) or not tiers or any(t not in ALLOWED_CORPUS_TIERS for t in tiers):
        errors.append("evaluation config active_tiers must be non-empty list of allowed tiers")
    size = cfg.get("sample_size")
    if size is not None and (not isinstance(size, int) or isinstance(size, bool) or size < 1):
        errors.append("evaluation config sample_size must be null or positive integer")
    seed = cfg.get("sample_seed")
    if not isinstance(seed, str) or not seed.strip():
        errors.append("evaluation config sample_seed must be non-empty string")
    return errors


def select_eval_cases(
    cases: list[dict[str, Any]],
    directory: Path | str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], int]:
    cfg = load_eval_config(directory)
    tiers = set(cfg.get("active_tiers") or ["calibration", "holdout"])
    pool = [
        c for c in cases
        if str(c.get("corpus_tier") or "calibration") in tiers
    ]
    sample_size = cfg.get("sample_size")
    if sample_size is not None and sample_size < len(pool):
        seed = str(cfg.get("sample_seed") or "ordinary-eval-v1")
        pool = sorted(
            pool,
            key=lambda c: hashlib.sha256(f"{seed}:{c.get('case_id')}".encode("utf-8")).hexdigest(),
        )[:sample_size]
    selected = sorted(pool, key=lambda c: str(c.get("case_id") or ""))
    return selected, cfg, len(cases)


def _time_branch_matches(time_str: str, branch: str) -> bool:
    if branch not in BRANCHES:
        return False
    hour = int(time_str.split(":", 1)[0])
    if branch == "子":
        return hour in (0, 23)
    idx = BRANCHES.index(branch)
    return hour in (idx * 2 - 1, idx * 2)


def _find_pii_keys(obj: Any, path: str = "") -> list[str]:
    errors: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_lower = str(key).lower()
            child = f"{path}.{key}" if path else str(key)
            if key_lower in FORBIDDEN_PII_KEYS:
                errors.append(f"forbidden PII key {child}")
            errors.extend(_find_pii_keys(value, child))
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            errors.extend(_find_pii_keys(value, f"{path}[{idx}]"))
    return errors


def validate_case(case: Any) -> list[str]:
    if not isinstance(case, dict):
        return ["case must be a mapping"]
    errors: list[str] = []
    cid = str(case.get("case_id") or "<case>")
    extra = sorted(set(case) - REQUIRED_CASE_KEYS - OPTIONAL_CASE_KEYS)
    if extra:
        errors.append(f"{cid}: unknown keys {extra}")
    missing = sorted(REQUIRED_CASE_KEYS - set(case))
    if missing:
        errors.append(f"{cid}: missing keys {missing}")
    for pii_err in _find_pii_keys(case):
        errors.append(f"{cid}: {pii_err}")
    if not isinstance(case.get("case_id"), str) or not re.fullmatch(r"ORD-(?:ZW|PTT|JA|EN|KO|WEB)-\d{3}", case.get("case_id", "")):
        errors.append(f"{cid}: invalid case_id")
    source = case.get("source")
    if not isinstance(source, dict):
        errors.append(f"{cid}: source must be a mapping")
    else:
        extra_s = sorted(set(source) - REQUIRED_SOURCE_KEYS - OPTIONAL_SOURCE_KEYS)
        missing_s = sorted(REQUIRED_SOURCE_KEYS - set(source))
        if extra_s:
            errors.append(f"{cid}: source unknown keys {extra_s}")
        if missing_s:
            errors.append(f"{cid}: source missing keys {missing_s}")
        kind = source.get("source_kind")
        url = source.get("source_url")
        if kind not in ALLOWED_SOURCE_KINDS:
            errors.append(f"{cid}: invalid source_kind {kind!r}")
        if not isinstance(url, str):
            errors.append(f"{cid}: source_url must be string")
        else:
            if not url.startswith("https://"):
                errors.append(f"{cid}: source_url must be https")
            if kind == "public_case_study" and not url.startswith("https://www.ziwei.my/cases-study/"):
                errors.append(f"{cid}: public_case_study URL must be a ziwei.my case-study URL")
        if not isinstance(source.get("source_title"), str) or not source.get("source_title", "").strip():
            errors.append(f"{cid}: source_title must be non-empty")
        if not isinstance(source.get("retrieved_at"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", source.get("retrieved_at", "")):
            errors.append(f"{cid}: retrieved_at must be YYYY-MM-DD")
        if source.get("anonymized") is not True:
            errors.append(f"{cid}: source.anonymized must be true")
        lang = source.get("source_language")
        if lang is not None and lang not in ALLOWED_SOURCE_LANGUAGES:
            errors.append(f"{cid}: invalid source_language {lang!r}")
        platform = source.get("source_platform")
        if platform is not None and platform not in ALLOWED_SOURCE_PLATFORMS:
            errors.append(f"{cid}: invalid source_platform {platform!r}")
        school = source.get("source_school")
        if school is not None and school not in ALLOWED_SOURCE_SCHOOLS:
            errors.append(f"{cid}: invalid source_school {school!r}")
        if "interpretation_not_ground_truth" in source and not isinstance(source.get("interpretation_not_ground_truth"), bool):
            errors.append(f"{cid}: interpretation_not_ground_truth must be boolean")
        if school in NON_ZIWEI_SCHOOLS and source.get("interpretation_not_ground_truth") is not True:
            errors.append(f"{cid}: non-Ziwei source_school {school!r} requires interpretation_not_ground_truth true")
        if "translation_note" in source and (not isinstance(source.get("translation_note"), str) or not source.get("translation_note", "").strip()):
            errors.append(f"{cid}: translation_note must be non-empty string")
    birth = case.get("birth_data")
    if not isinstance(birth, dict):
        errors.append(f"{cid}: birth_data must be a mapping")
    else:
        extra_b = sorted(set(birth) - REQUIRED_BIRTH_KEYS)
        missing_b = sorted(REQUIRED_BIRTH_KEYS - set(birth))
        if extra_b:
            errors.append(f"{cid}: birth_data unknown keys {extra_b}")
        if missing_b:
            errors.append(f"{cid}: birth_data missing keys {missing_b}")
        calendar = birth.get("calendar")
        date = birth.get("date")
        if calendar not in ALLOWED_CALENDARS:
            errors.append(f"{cid}: invalid calendar {calendar!r}")
        if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            errors.append(f"{cid}: date must be YYYY-MM-DD")
        else:
            y, m, d = (int(part) for part in date.split("-"))
            if calendar == "solar":
                import datetime as _dt
                try:
                    _dt.date(y, m, d)
                except ValueError as exc:
                    errors.append(f"{cid}: invalid solar date: {exc}")
            elif calendar == "lunar":
                if not (1 <= m <= 12 and 1 <= d <= 30):
                    errors.append(f"{cid}: invalid lunar month/day {m}/{d}")
        time_str = birth.get("time")
        branch = birth.get("time_branch")
        if not isinstance(time_str, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_str):
            errors.append(f"{cid}: time must be HH:MM")
        elif branch not in BRANCHES:
            errors.append(f"{cid}: invalid time_branch {branch!r}")
        elif not _time_branch_matches(time_str, branch):
            errors.append(f"{cid}: time {time_str} does not match time_branch {branch}")
        if birth.get("gender") not in ALLOWED_GENDERS:
            errors.append(f"{cid}: invalid gender {birth.get('gender')!r}")
        location = birth.get("location")
        if location not in _supported_cities():
            errors.append(f"{cid}: unsupported city {location!r}")
        if not isinstance(birth.get("location_assumption"), str) or not birth.get("location_assumption", "").strip():
            errors.append(f"{cid}: location_assumption must be non-empty")
    confidence = case.get("birth_time_confidence")
    if confidence not in ALLOWED_CONFIDENCES:
        errors.append(f"{cid}: invalid birth_time_confidence {confidence!r}")
    time_basis = case.get("time_basis")
    if time_basis not in ALLOWED_TIME_BASES:
        errors.append(f"{cid}: invalid time_basis {time_basis!r}")
    if confidence == "branch_only" and time_basis != "branch_midpoint":
        errors.append(f"{cid}: branch_only requires time_basis=branch_midpoint")
    if confidence == "documented_time" and time_basis != "reported_time":
        errors.append(f"{cid}: documented_time requires time_basis=reported_time")
    topics = case.get("presenting_topics")
    if not isinstance(topics, list) or not topics or any(t not in ALLOWED_TOPICS for t in topics):
        errors.append(f"{cid}: presenting_topics must be a non-empty list of allowed topics")
    facts = case.get("life_facts")
    if not isinstance(facts, list) or any(not isinstance(x, str) or not x.strip() for x in facts):
        errors.append(f"{cid}: life_facts must be a list of non-empty strings")
    elif any(PII_PATTERN.search(x) for x in facts):
        errors.append(f"{cid}: life_facts contains unredacted URL/email/phone/IP")
    if not isinstance(case.get("notes"), str) or not case.get("notes", "").strip():
        errors.append(f"{cid}: notes must be non-empty")
    claims = case.get("source_chart_claims")
    if claims is not None and (
        not isinstance(claims, dict)
        or any(not isinstance(k, str) or not isinstance(v, str) for k, v in claims.items())
    ):
        errors.append(f"{cid}: source_chart_claims must be mapping of strings")
    for key in ("reported_birth_place", "reported_time_source", "source_article_id"):
        if key in case and (not isinstance(case[key], str) or not case[key].strip()):
            errors.append(f"{cid}: {key} must be non-empty string")
    if "corpus_tier" in case and case["corpus_tier"] not in ALLOWED_CORPUS_TIERS:
        errors.append(f"{cid}: invalid corpus_tier {case['corpus_tier']!r}")
    if "collection_batch" in case and (not isinstance(case["collection_batch"], str) or not case["collection_batch"].strip()):
        errors.append(f"{cid}: collection_batch must be non-empty string")
    if "curation_notes" in case and (not isinstance(case["curation_notes"], str) or not case["curation_notes"].strip()):
        errors.append(f"{cid}: curation_notes must be non-empty string")
    return errors


def validate_cases(cases: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for case in cases:
        errors.extend(validate_case(case))
        cid = str(case.get("case_id") or "")
        if cid in seen:
            errors.append(f"{cid}: duplicate case_id")
        seen.add(cid)
        if not errors:
            try:
                birth = case["birth_data"]
                build_chart(
                    {
                        "calendar": birth["calendar"], "date": birth["date"], "time": birth["time"],
                        "gender": birth["gender"], "location": birth["location"],
                    },
                    ruleset=_ansing_rules(),
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{cid}: chart build failed: {exc}")
    return errors


def _chart_hash(chart: dict[str, Any]) -> str:
    payload = json.dumps(chart, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _case_report(case: dict[str, Any], inference_rules) -> dict[str, Any]:
    birth = case["birth_data"]
    chart = build_chart(
        {
            "calendar": birth["calendar"], "date": birth["date"], "time": birth["time"],
            "gender": birth["gender"], "location": birth["location"],
        },
        ruleset=_ansing_rules(),
    )
    ming = next(p for p in chart["palaces"] if p.get("is_ming"))
    shen = next(p for p in chart["palaces"] if p.get("is_shen"))
    main_by_palace: dict[str, list[str]] = {}
    for palace in chart["palaces"]:
        mains = sorted(
            str(star.get("name"))
            for star in palace.get("stars", [])
            if isinstance(star, dict) and star.get("category") == "主曜"
        )
        main_by_palace[str(palace["palace"])] = mains
    ming_mains = main_by_palace.get("命宮", [])
    eval_result = evaluate_rules(chart, inference_rules, include_draft=False)
    status_counts = Counter(str(item.get("status")) for item in eval_result.get("results", []))
    probe_star = ming_mains[0] if ming_mains else None
    packet = build_consultation_packet(
        chart, palace="命宮", star=probe_star, layer="natal",
        max_entries=12, max_passages=6, max_citations=120,
    )
    gap_codes = sorted({str(g.get("code")) for g in packet.get("gaps", []) if isinstance(g, dict)})
    return {
        "case_id": case["case_id"],
        "source_kind": case["source"]["source_kind"],
        "source_url": case["source"]["source_url"],
        "source_language": case["source"].get("source_language") or "unspecified",
        "source_platform": case["source"].get("source_platform") or "unspecified",
        "source_school": case["source"].get("source_school") or "unspecified",
        "birth": {
            "calendar": birth["calendar"], "date": birth["date"],
            "time": birth["time"], "time_branch": birth["time_branch"],
            "gender": birth["gender"], "location": birth["location"],
        },
        "birth_time_confidence": case["birth_time_confidence"],
        "presenting_topics": sorted(case["presenting_topics"]),
        "chart_hash": _chart_hash(chart),
        "chart": {
            "ming_palace": ming.get("palace"),
            "ming_branch": ming.get("branch"),
            "ming_stem": ming.get("stem"),
            "shen_palace": shen.get("palace"),
            "shen_branch": shen.get("branch"),
            "wuxing_ju": chart.get("wuxing_ju"),
            "life_master": chart.get("life_master"),
            "body_master": chart.get("body_master"),
            "sihua": chart.get("sihua"),
            "chart_metadata": chart.get("chart_metadata"),
            "main_star_combo": "+".join(ming_mains) if ming_mains else "空宮",
            "main_stars_by_palace": main_by_palace,
        },
        "rule_eval_counts": {k: int(status_counts[k]) for k in sorted(status_counts)},
        "consultation_probe": {
            "palace": "命宮",
            "star_filter": probe_star,
            "entry_count": len(packet.get("entries", [])),
            "entry_count_total": int(packet.get("truncated", {}).get("entry_count_total", len(packet.get("entries", [])))),
            "assertion_count": len(packet.get("assertions", [])),
            "rule_count": len(packet.get("rules", [])),
            "gap_codes": gap_codes,
            "top_entry_ids": [e.get("entry_id") for e in packet.get("entries", [])[:5]],
        },
    }


def build_reports(directory: Path | str | None = None, *, write: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    root = Path(directory) if directory is not None else ORDINARY_DIR
    cases = load_cases(root)
    errors = validate_cases(cases)
    if errors:
        raise OrdinaryCaseError("; ".join(errors[:5]))
    selected_cases, eval_cfg, corpus_case_count = select_eval_cases(cases, root)
    inference_rules = index_mod.load_ruleset_from_index()
    rule_errors = validate_ruleset(inference_rules)
    if rule_errors:
        raise OrdinaryCaseError("inference ruleset validation failed: " + "; ".join(rule_errors[:3]))
    records = [_case_report(case, inference_rules) for case in selected_cases]
    charts_text = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for record in records
    )
    report_sha = hashlib.sha256(charts_text.encode("utf-8")).hexdigest()
    topics_counter = Counter(t for record in records for t in record["presenting_topics"])
    gap_counter = Counter(g for record in records for g in record["consultation_probe"]["gap_codes"])
    rule_status_counter: Counter[str] = Counter()
    for record in records:
        for status_name, count in record["rule_eval_counts"].items():
            rule_status_counter[status_name] += int(count)
    summary = {
        "schema_version": 1,
        "corpus": "modern-ordinary",
        "case_count": len(records),
        "corpus_case_count": corpus_case_count,
        "sampled_case_count": len(records),
        "evaluation_config": {
            "active_tiers": list(eval_cfg.get("active_tiers") or []),
            "sample_size": eval_cfg.get("sample_size"),
            "sample_seed": eval_cfg.get("sample_seed"),
        },
        "source_kind_counts": dict(sorted(Counter(r["source_kind"] for r in records).items())),
        "source_language_counts": dict(sorted(Counter(r["source_language"] for r in records).items())),
        "source_platform_counts": dict(sorted(Counter(r["source_platform"] for r in records).items())),
        "source_school_counts": dict(sorted(Counter(r["source_school"] for r in records).items())),
        "corpus_source_kind_counts": dict(sorted(Counter(str((c.get("source") or {}).get("source_kind") or "unspecified") for c in cases).items())),
        "corpus_source_language_counts": dict(sorted(Counter(str((c.get("source") or {}).get("source_language") or "unspecified") for c in cases).items())),
        "corpus_source_platform_counts": dict(sorted(Counter(str((c.get("source") or {}).get("source_platform") or "unspecified") for c in cases).items())),
        "corpus_source_school_counts": dict(sorted(Counter(str((c.get("source") or {}).get("source_school") or "unspecified") for c in cases).items())),
        "birth_time_confidence_counts": dict(sorted(Counter(r["birth_time_confidence"] for r in records).items())),
        "calendar_counts": dict(sorted(Counter(r["birth"]["calendar"] for r in records).items())),
        "gender_counts": dict(sorted(Counter(r["birth"]["gender"] for r in records).items())),
        "wuxing_ju_counts": dict(sorted(Counter(str(r["chart"]["wuxing_ju"]) for r in records).items())),
        "ming_branch_counts": dict(sorted(Counter(str(r["chart"]["ming_branch"]) for r in records).items())),
        "main_star_combo_counts": dict(sorted(Counter(r["chart"]["main_star_combo"] for r in records).items())),
        "presenting_topic_counts": dict(sorted(topics_counter.items())),
        "consultation_gap_counts": dict(sorted(gap_counter.items())),
        "empty_ming_palace_count": sum(1 for r in records if r["chart"]["main_star_combo"] == "空宮"),
        "consultation_rule_count_total": sum(r["consultation_probe"]["rule_count"] for r in records),
        "consultation_rule_evidence_case_count": sum(1 for r in records if r["consultation_probe"]["rule_count"] > 0),
        "rule_eval_status_counts": dict(sorted(rule_status_counter.items())),
        "cases_with_matched_reviewed_rule": sum(1 for r in records if r["rule_eval_counts"].get("matched", 0) > 0),
        "report_sha256": report_sha,
    }
    if write:
        report_path = root / "reports/charts.jsonl"
        summary_path = root / "reports/summary.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(charts_text, encoding="utf-8")
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return records, summary


def validate_corpus(directory: Path | str | None = None, *, check_generated: bool = True) -> list[str]:
    root = Path(directory) if directory is not None else ORDINARY_DIR
    try:
        cases = load_cases(root)
        errors = validate_cases(cases)
        errors.extend(validate_eval_config(load_eval_config(root)))
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    if errors:
        return errors
    if not check_generated:
        return []
    try:
        records, summary = build_reports(root, write=False)
    except Exception as exc:  # noqa: BLE001
        return [f"cannot build ordinary case report: {exc}"]
    charts_text = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for record in records
    )
    summary_text = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    report_path = root / "reports/charts.jsonl"
    summary_path = root / "reports/summary.json"
    if not report_path.exists():
        errors.append(f"ordinary report missing: {report_path}")
    elif report_path.read_text(encoding="utf-8") != charts_text:
        errors.append("ordinary charts.jsonl is out of date; run scripts.kb.ordinary_cases build")
    if not summary_path.exists():
        errors.append(f"ordinary summary missing: {summary_path}")
    elif summary_path.read_text(encoding="utf-8") != summary_text:
        errors.append("ordinary summary.json is out of date; run scripts.kb.ordinary_cases build")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ordinary-person case corpus validation and reports")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "validate", "summary", "report"):
        p = sub.add_parser(name)
        p.add_argument("--directory", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            _records, summary = build_reports(args.directory, write=True)
            print("ordinary cases built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "validate":
            errors = validate_corpus(args.directory)
            if errors:
                print(f"ordinary cases invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("ordinary cases valid")
            return 0
        if args.command == "summary":
            errors = validate_corpus(args.directory)
            if errors:
                raise OrdinaryCaseError("; ".join(errors[:5]))
            _records, summary = build_reports(args.directory, write=False)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "report":
            errors = validate_corpus(args.directory)
            if errors:
                raise OrdinaryCaseError("; ".join(errors[:5]))
            root = Path(args.directory) if args.directory is not None else ORDINARY_DIR
            print((root / "reports/charts.jsonl").read_text(encoding="utf-8"), end="")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
