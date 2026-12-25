"""Structured assertions distilled from knowledge entries, plus rule compiler."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.facts import FactError, resolve_fact
from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_MODALITIES,
    ALLOWED_OPS,
    ALLOWED_REASONING_MOVES,
    ALLOWED_REVIEW_STATUSES,
    collect_predicates,
    fact_domain,
    validate_condition,
)
from scripts.kb import index as index_mod
from scripts.kb.common import ROOT, normalize_text
from scripts.kb.entries import (
    CANONICAL_PALACES,
    _build_entry_records,
    canonical_star_names,
    load_curated,
)

ASSERTIONS_DIR = ROOT / "docs/kb/knowledge/assertions"
MANIFEST_PATH = ASSERTIONS_DIR / "manifest.yaml"
CATALOG_PATH = ASSERTIONS_DIR / "catalog.jsonl"
SUMMARY_PATH = ASSERTIONS_DIR / "summary.json"
COMPILED_RULES_PATH = ROOT / "docs/kb/rules/inference/compiled_rules.yaml"
QUARANTINED_PATH = ASSERTIONS_DIR / "quarantined.yaml"
RULESET_VERSION = "0.3.0"

ALLOWED_ASSERTION_KEYS = {
    "assertion_id",
    "entry_id",
    "claim_ids",
    "quote",
    "layer_scope",
    "conditions",
    "outcome",
    "modality",
    "review_status",
    "observation_expectations",
}
REQUIRED_ASSERTION_KEYS = ALLOWED_ASSERTION_KEYS - {"observation_expectations"}
AUX_MODIFIER_STARS = {
    "左輔", "右弼", "天魁", "天鉞", "文昌", "文曲", "祿存", "天馬",
    "擎羊", "陀羅", "火星", "鈴星", "地空", "地劫", "天刑", "大耗",
}
SIMPLIFIED_STAR_MAP = {
    "天机": "天機", "太阳": "太陽", "廉贞": "廉貞", "太阴": "太陰",
    "贪狼": "貪狼", "巨门": "巨門", "七杀": "七殺", "破军": "破軍",
    "禄存": "祿存", "天钺": "天鉞", "天马": "天馬", "铃星": "鈴星",
    "陀罗": "陀羅", "左辅": "左輔", "右弼": "右弼", "文昌": "文昌",
    "文曲": "文曲", "擎羊": "擎羊", "火星": "火星", "地空": "地空",
    "地劫": "地劫", "紫微": "紫微", "武曲": "武曲", "天同": "天同",
    "天府": "天府", "天相": "天相", "天梁": "天梁",
}
STAR_GROUP_TERMS = {
    "煞曜": {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫"},
    "四煞": {"擎羊", "陀羅", "火星", "鈴星"},
    "空劫": {"地空", "地劫"},
    "羊陀": {"擎羊", "陀羅"},
    "火鈴": {"火星", "鈴星"},
    "輔弼": {"左輔", "右弼"},
    "昌曲": {"文昌", "文曲"},
    "魁鉞": {"天魁", "天鉞"},
    "魁銊": {"天魁", "天鉞"},
    "魁铖": {"天魁", "天鉞"},
    "左右": {"左輔", "右弼"},
    "日月": {"太陽", "太陰"},
    "紫貪": {"紫微", "貪狼"},
    "紫破": {"紫微", "破軍"},
    "紫府": {"紫微", "天府"},
    "紫相": {"紫微", "天相"},
    "武殺": {"武曲", "七殺"},
    "武破": {"武曲", "破軍"},
    "武貪": {"武曲", "貪狼"},
    "武府": {"武曲", "天府"},
    "廉殺": {"廉貞", "七殺"},
    "廉破": {"廉貞", "破軍"},
    "廉貪": {"廉貞", "貪狼"},
    "廉府": {"廉貞", "天府"},
    "廉相": {"廉貞", "天相"},
    "同梁": {"天同", "天梁"},
    "同巨": {"天同", "巨門"},
    "陽梁": {"太陽", "天梁"},
    "機月": {"天機", "太陰"},
    "機巨": {"天機", "巨門"},
    "機梁": {"天機", "天梁"},
    "巨機": {"巨門", "天機"},
    "殺破狼": {"七殺", "破軍", "貪狼"},
    "煞": {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫"},
    "諸煞": {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫"},
    "六煞": {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫"},
    "刑": {"天刑"},
    "耗": {"大耗"},
    "虛": {"天虛"},
    "刑耗": {"天刑", "大耗"},
    "虛耗": {"天虛", "大耗"},
    "輔佐": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞"},
    "輔佐吉曜": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞"},
    "輔佐諸吉": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞"},
    "吉曜": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"},
    "吉星": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"},
    "諸吉": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"},
    "文星": {"文昌", "文曲"},
    "文曜": {"文昌", "文曲"},
    "科文": {"文昌", "文曲"},
    "祿馬": {"祿存", "天馬"},
    "龍鳳": {"龍池", "鳳閣"},
    "台座": {"三台", "八座"},
    "武相": {"武曲", "天相"},
    "紫殺": {"紫微", "七殺"},
    "眾吉": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"},
    "輔佐諸曜": {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"},
    "刑月": {"天刑", "天月"},
}


def _quote_trad_text(text: str) -> str:
    out = str(text)
    for simp, trad in SIMPLIFIED_STAR_MAP.items():
        out = out.replace(simp, trad)
    for simp, trad in {
        "对": "對", "宫": "宮", "无": "無", "为": "為", "见": "見", "贞": "貞",
        "庙": "廟", "阴": "陰", "阳": "陽", "机": "機", "权": "權", "禄": "祿",
        "辅": "輔", "铖": "鉞", "钺": "鉞", "杀": "殺", "阎": "閻",
        "鈐": "鈴", "铃": "鈴", "人阴": "太陰", "人陰": "太陰",
        "此微": "紫微", "巨六": "巨門", "太機": "天機", "鐵": "鉞",
        "虚": "虛", "龙": "龍", "凤": "鳳", "武由": "武曲", "然曜": "煞曜",
    }.items():
        out = out.replace(simp, trad)
    return normalize_text(out)


STAR_QUOTE_ALIASES = {
    "太陽": ("日",),
    "太陰": ("月",),
    "祿存": ("祿",),
    "天馬": ("馬",),
    "天魁": ("魁",),
    "天鉞": ("鉞", "鐵", "銊"),
    "左輔": ("左",),
    "右弼": ("右",),
    "文昌": ("昌",),
    "文曲": ("曲",),
    "破軍": ("破",),
}


def _heading_like_quote(quote: str) -> bool:
    norm = normalize_text(quote)
    if len(norm) < 12:
        return True
    if re.fullmatch(r"\d+[\u4e00-\u9fff]+", norm):
        return True
    if re.fullmatch(r"[（(]?[0-9一二三四五六七八九十]+[）)]?[\u4e00-\u9fff]{0,8}宮?", quote.strip()):
        return True
    if norm.endswith("宮") and len(norm) <= 10:
        return True
    return False


def _copy_normalized(text: str) -> str:
    normalized = normalize_text(text)
    return re.sub(r"[\s，。；;、：:！!？?（）()【】\[\]「」『』·．.,]+", "", normalized)


def _quote_summary_similarity(quote: str, summary: str) -> float:
    q = _copy_normalized(quote)
    s = _copy_normalized(summary)
    if not q or not s:
        return 0.0
    if len(q) < 2 or len(s) < 2:
        return 1.0 if q == s else 0.0
    q_bigrams = {q[i:i + 2] for i in range(len(q) - 1)}
    s_bigrams = {s[i:i + 2] for i in range(len(s) - 1)}
    return len(q_bigrams & s_bigrams) / max(1, len(q_bigrams | s_bigrams))


def assertion_metrics(items: list[dict[str, Any]]) -> dict[str, int]:
    sihua = brightness = auxiliary = brightness_or_auxiliary = raw_relation = palace_multi = multi_factor = 0
    core = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        aid = str(item.get("assertion_id") or "")
        if aid.startswith("AS-CORE-"):
            core += 1
        preds = [p for p in collect_predicates(item.get("conditions")) if isinstance(p, dict)]
        if len(preds) >= 2:
            multi_factor += 1
        if any(str(p.get("fact", "")).startswith("sihua.") for p in preds):
            sihua += 1
        has_brightness = any(".brightness." in str(p.get("fact", "")) for p in preds)
        has_aux = any(
            isinstance(p.get("value"), str) and p.get("value") in AUX_MODIFIER_STARS
            for p in preds
        )
        if has_brightness:
            brightness += 1
        if has_aux:
            auxiliary += 1
        if has_brightness or has_aux:
            brightness_or_auxiliary += 1
        if any(
            "relation_stars" in str(p.get("fact", ""))
            or "relation_main_stars" in str(p.get("fact", ""))
            for p in preds
        ):
            raw_relation += 1
        if any(str(p.get("fact", "")).startswith("palace.") for p in preds) and len(preds) >= 2:
            palace_multi += 1
    return {
        "core_assertion_count": core,
        "multi_factor_assertion_count": multi_factor,
        "sihua_assertion_count": sihua,
        "brightness_assertion_count": brightness,
        "auxiliary_modifier_assertion_count": auxiliary,
        "brightness_or_auxiliary_assertion_count": brightness_or_auxiliary,
        "raw_relation_assertion_count": raw_relation,
        "palace_multi_predicate_assertion_count": palace_multi,
    }


class AssertionDataError(RuntimeError):
    """Raised for malformed assertions or compiler failures."""


def load_entries_catalog() -> dict[str, dict[str, Any]]:
    try:
        catalog = index_mod.load_entries_catalog()
    except Exception as exc:  # noqa: BLE001
        raise AssertionDataError(f"knowledge index unavailable for assertions: {exc}") from exc
    return {str(e["entry_id"]): e for e in catalog}


def _curated_entries_by_id() -> dict[str, dict[str, Any]]:
    from scripts.kb import entries as entries_mod

    catalog, _summary = entries_mod.build_catalog(write=False)
    return {str(e["entry_id"]): e for e in catalog}


def _is_default_assertions_dir(directory: Path | str | None = None) -> bool:
    return directory is None or Path(directory).resolve() == ASSERTIONS_DIR.resolve()


@lru_cache(maxsize=1)
def validation_chart() -> dict[str, Any]:
    from scripts.kb.entries import validation_charts

    charts = validation_charts()
    if not charts:
        raise AssertionDataError("validation charts unavailable")
    return next(iter(charts.values()))


def load_curated_assertions(
    directory: Path | str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    root = Path(directory) if directory is not None else ASSERTIONS_DIR
    manifest_path = root / "manifest.yaml"
    if not manifest_path.exists():
        raise AssertionDataError(f"Assertion manifest not found: {manifest_path}")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    if not isinstance(manifest, dict):
        raise AssertionDataError("assertion manifest must be a mapping")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise AssertionDataError("assertion manifest: files must be non-empty list")
    assertions: list[dict[str, Any]] = []
    for rel in files:
        path = root / str(rel)
        if not path.exists():
            raise AssertionDataError(f"Curated assertion file not found: {path}")
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict) or not isinstance(doc.get("assertions"), list):
            raise AssertionDataError(f"{rel}: expected mapping with assertions list")
        assertions.extend(doc["assertions"])
    return manifest, assertions


def load_quarantined_assertions(
    directory: Path | str | None = None,
) -> list[dict[str, Any]]:
    root = Path(directory) if directory is not None else ASSERTIONS_DIR
    path = root / "quarantined.yaml"
    if not path.exists():
        return []
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise AssertionDataError(f"Invalid quarantined assertions YAML: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("assertions"), list):
        raise AssertionDataError("quarantined.yaml must contain an assertions list")
    return [item for item in doc["assertions"] if isinstance(item, dict)]


def validate_quarantined_assertions(
    quarantined: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for idx, item in enumerate(quarantined):
        if not isinstance(item, dict):
            errors.append(f"quarantine[{idx}]: must be mapping")
            continue
        aid = str(item.get("assertion_id") or "")
        label = aid or f"quarantine[{idx}]"
        if not aid or not str(item.get("entry_id") or "").strip():
            errors.append(f"{label}: assertion_id and entry_id required")
        if aid in seen:
            errors.append(f"{label}: duplicate quarantined assertion_id")
        seen.add(aid)
        if not isinstance(item.get("reason"), str) or not item.get("reason", "").strip():
            errors.append(f"{label}: reason must be non-empty")
    return errors


def _validate_predicate_fact_path(
    fact: str, entry: dict[str, Any], placeholder: bool, quote_norm: str = ""
) -> str | None:
    subj = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
    entry_palaces = list(subj.get("palaces") or [])
    if placeholder:
        if "{palace}" not in fact or not fact.startswith("palace.{palace}."):
            return "placeholder must be exactly palace.{palace}.*"
        if entry_palaces:
            return "{palace} placeholder only allowed when entry subjects.palaces is empty"
        return None
    if "{palace}" in fact:
        return "{palace} placeholder must be exactly palace.{palace}.*"
    if fact.startswith("palace."):
        parts = fact.split(".")
        palace = parts[1] if len(parts) > 1 else ""
        if palace not in CANONICAL_PALACES:
            return f"unknown palace in condition fact: {palace!r}"
        if palace not in entry_palaces and normalize_text(palace) not in quote_norm:
            return f"concrete palace fact {palace!r} must match entry subjects.palaces or quote"
    return None


def validate_assertions_shape(
    assertions: list[dict[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
    *,
    review_records: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(assertions, list):
        return ["assertions: must be a list"]
    review_lookup = None
    try:
        from scripts.kb import review as _review_mod

        _records = review_records if review_records is not None else _review_mod.load_review_records()
        review_lookup = _review_mod.build_review_lookup(_records)
    except Exception:
        review_lookup = None
    seen_ids: set[str] = set()
    for idx, assertion in enumerate(assertions):
        label = (
            assertion.get("assertion_id")
            if isinstance(assertion, dict) and isinstance(assertion.get("assertion_id"), str)
            else f"assertions[{idx}]"
        )
        if not isinstance(assertion, dict):
            errors.append(f"{label}: assertion must be a mapping")
            continue
        extra = sorted(set(assertion) - ALLOWED_ASSERTION_KEYS)
        if extra:
            errors.append(f"{label}: unknown keys {extra}")
        for key in sorted(REQUIRED_ASSERTION_KEYS):
            if key not in assertion:
                errors.append(f"{label}: missing required field {key}")
            elif assertion[key] in (None, "", []):
                errors.append(f"{label}: missing required field {key}")
        aid = assertion.get("assertion_id")
        if not isinstance(aid, str) or not aid.strip():
            errors.append(f"{label}: assertion_id must be non-empty string")
        else:
            label = aid
            if aid in seen_ids:
                errors.append(f"{aid}: duplicate assertion_id")
            seen_ids.add(aid)
        eid = assertion.get("entry_id")
        entry = entries_by_id.get(str(eid)) if isinstance(eid, str) else None
        if entry is None:
            errors.append(f"{label}: unknown entry_id {eid!r}")
            continue
        claim_ids = assertion.get("claim_ids")
        entry_claim_ids = {p.get("claim_id") for p in entry.get("passages", [])}
        if not isinstance(claim_ids, list) or not claim_ids or any(
            not isinstance(c, str) or not c.strip() for c in claim_ids
        ):
            errors.append(f"{label}: claim_ids must be a non-empty list of strings")
            claim_ids = []
        else:
            if len(claim_ids) != len(set(claim_ids)):
                errors.append(f"{label}: claim_ids contains duplicates")
            bad_claims = sorted(c for c in claim_ids if c not in entry_claim_ids)
            if bad_claims:
                errors.append(f"{label}: claim_ids not in entry passages: {bad_claims}")
        quote = assertion.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"{label}: quote must be non-empty string")
        else:
            if _heading_like_quote(quote):
                errors.append(f"{label}: quote must be body text (heading-like or too short quote rejected)")
            if claim_ids:
                claim_text = normalize_text(
                    "".join(
                        str(p.get("raw_text") or "")
                        for p in entry.get("passages", [])
                        if p.get("claim_id") in set(claim_ids)
                    )
                )
                if normalize_text(quote) not in claim_text:
                    errors.append(f"{label}: quote not found in claim_ids")
        scopes = assertion.get("layer_scope")
        if not isinstance(scopes, list) or not scopes:
            errors.append(f"{label}: layer_scope must be non-empty list")
        else:
            if len(scopes) != len(set(str(s) for s in scopes)):
                errors.append(f"{label}: layer_scope contains duplicates")
            bad_scopes = sorted(str(s) for s in scopes if s not in ALLOWED_LAYER_SCOPES)
            if bad_scopes:
                errors.append(f"{label}: invalid layer_scope {bad_scopes}")
        condition = assertion.get("conditions")
        if not isinstance(condition, dict):
            errors.append(f"{label}: conditions must be a condition mapping")
        else:
            for err in validate_condition(condition):
                errors.append(f"{label}: {err}")
            predicates = collect_predicates(condition)
            if not predicates:
                errors.append(f"{label}: conditions must contain at least one predicate")
            if not any(
                isinstance(p, dict) and str(p.get("fact", "")).startswith("palace.")
                for p in predicates
            ):
                errors.append(f"{label}: conditions requires at least one palace predicate")
            quote_norm = normalize_text(quote) if isinstance(quote, str) else ""
            quote_trad = _quote_trad_text(quote) if isinstance(quote, str) else ""
            entry_stars = set((entry.get("subjects") or {}).get("stars") or [])
            entry_palaces = set((entry.get("subjects") or {}).get("palaces") or [])
            if re.search(r"對宮.{0,4}無正曜", quote_trad):
                if not any(
                    isinstance(p, dict)
                    and str(p.get("fact", "")).endswith("relation_main_stars.opposite")
                    and p.get("op") == "is_empty"
                    for p in predicates
                ):
                    errors.append(f"{label}: 對宮無正曜 requires raw relation_main_stars.opposite is_empty")
                if any(
                    isinstance(p, dict)
                    and str(p.get("fact", "")).endswith(("relation_main_stars.opposite", "relation_visible_main_stars.opposite"))
                    and p.get("op") in {"not_empty", "exists", "contains"}
                    for p in predicates
                ):
                    errors.append(f"{label}: 對宮無正曜 contradicts opposite non-empty predicate")
            for pidx, pred in enumerate(predicates):
                plabel = f"{label}: conditions predicate[{pidx}]"
                if not isinstance(pred, dict):
                    errors.append(f"{plabel}: must be mapping")
                    continue
                fact = pred.get("fact")
                op = pred.get("op")
                if not isinstance(fact, str) or fact_domain(fact) != "chart" or fact.startswith("observation."):
                    errors.append(f"{plabel}: chart domain fact required, got {fact!r}")
                    continue
                if not isinstance(op, str) or op not in ALLOWED_OPS:
                    errors.append(f"{plabel}: invalid op {op!r}")
                fact_err = _validate_predicate_fact_path(fact, entry, "{palace}" in fact, quote_trad)
                if fact_err:
                    errors.append(f"{plabel}: {fact_err}")
                if op in {"contains", "not_contains", "equals", "not_equals", "in", "not_in"}:
                    values = pred.get("value") if isinstance(pred.get("value"), list) else [pred.get("value")]
                    for val in values:
                        if isinstance(val, str) and val in canonical_star_names():
                            quote_compact = _copy_normalized(quote_trad)
                            group_ok = any(
                                _copy_normalized(term) in quote_compact and val in members
                                for term, members in STAR_GROUP_TERMS.items()
                            )
                            if (
                                normalize_text(val) not in quote_trad
                                and not group_ok
                                and not any(alias in quote_trad for alias in STAR_QUOTE_ALIASES.get(val, ()))
                            ):
                                errors.append(
                                    f"{plabel}: condition star {val!r} not supported by quote or group term"
                                )
                            if fact.endswith(".main_stars") and val not in {
                                "紫微", "天機", "太陽", "武曲", "天同", "廉貞", "天府", "太陰",
                                "貪狼", "巨門", "天相", "天梁", "七殺", "破軍",
                            } and val not in STAR_GROUP_TERMS:
                                errors.append(
                                    f"{plabel}: main_stars condition value {val!r} must be a main star or group term"
                                )
                        if isinstance(val, str) and val in CANONICAL_PALACES:
                            if val not in entry_palaces and normalize_text(val) not in quote_norm:
                                errors.append(
                                    f"{plabel}: condition palace {val!r} not in quote or entry subjects"
                                )
                if ".brightness." in fact:
                    star = fact.split(".brightness.", 1)[1]
                    if star not in entry_stars and normalize_text(star) not in quote_trad:
                        errors.append(
                            f"{plabel}: brightness star {star!r} not in quote or entry subjects"
                        )
        outcome = assertion.get("outcome")
        if not isinstance(outcome, dict):
            errors.append(f"{label}: outcome must be a mapping")
        else:
            extra = sorted(set(outcome) - {"summary", "tags"})
            if extra:
                errors.append(f"{label}: outcome unknown keys {extra}")
            summary = outcome.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                errors.append(f"{label}: outcome.summary must be non-empty string")
            elif isinstance(quote, str) and quote.strip():
                qn = normalize_text(quote)
                sn = normalize_text(summary)
                q_copy = _copy_normalized(quote)
                s_copy = _copy_normalized(summary)
                if (
                    sn == qn
                    or qn in sn
                    or q_copy == s_copy
                    or (q_copy and (q_copy in s_copy or s_copy in q_copy))
                    or _quote_summary_similarity(quote, summary) >= 0.80
                ):
                    errors.append(f"{label}: outcome.summary must not copy or near-copy quote verbatim")
            tags = outcome.get("tags")
            if tags is not None and not (
                isinstance(tags, list) and all(isinstance(t, str) and t for t in tags)
            ):
                errors.append(f"{label}: outcome.tags must be a list of strings")
        obs_expectations = assertion.get("observation_expectations")
        if obs_expectations is not None:
            if not isinstance(obs_expectations, list) or not obs_expectations:
                errors.append(f"{label}: observation_expectations must be a non-empty list")
            else:
                try:
                    from scripts.kb.physiognomy import load_observation_schema
                    obs_fields = load_observation_schema().get("fields") or {}
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{label}: observation schema unavailable: {exc}")
                    obs_fields = {}
                for oidx, pred in enumerate(obs_expectations):
                    olabel = f"{label}: observation_expectations[{oidx}]"
                    if not isinstance(pred, dict):
                        errors.append(f"{olabel}: must be a mapping")
                        continue
                    if not isinstance(pred.get("fact"), str) or not pred["fact"].startswith("observation."):
                        errors.append(f"{olabel}: fact must start with observation.")
                    for err in validate_condition({"all": [pred]}):
                        errors.append(f"{olabel}: {err}")
                    fact = str(pred.get("fact") or "")
                    if fact.startswith("observation.") and len(fact.split(".")) == 2:
                        field = fact.split(".")[1]
                        if field not in obs_fields:
                            errors.append(f"{olabel}: unknown observation field {field!r}")
                        else:
                            val = pred.get("value")
                            vals = val if isinstance(val, list) else [val]
                            allowed = set(str(v) for v in (obs_fields[field].get("values") or []))
                            if pred.get("op") not in {"not_empty", "is_empty", "exists", "not_exists"}:
                                bad = [str(v) for v in vals if str(v) not in allowed]
                                if bad:
                                    errors.append(f"{olabel}: value not in controlled vocabulary {bad}")
        if entry.get("domain") == "physiognomy_profile" and "observation_expectations" not in assertion:
            errors.append(f"{label}: physiognomy_profile assertion requires observation_expectations")
        modality = assertion.get("modality")
        if modality not in ALLOWED_MODALITIES:
            errors.append(f"{label}: invalid modality {modality!r}")
        review = assertion.get("review_status")
        if review not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{label}: invalid review_status {review!r}")
        elif review == "reviewed":
            try:
                from scripts.kb.review import validate_reviewed_item
                for rec_err in validate_reviewed_item(
                    "assertion", assertion, review_records=review_records, review_lookup=review_lookup
                ):
                    errors.append(f"{label}: {rec_err}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{label}: review validation unavailable: {exc}")
    return errors


def validate_assertion_coverage(
    assertions: list[dict[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
    *,
    quarantined_entry_ids: set[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    if len(assertions) < 122:
        errors.append(f"assertions: R1 coverage requires at least 122 assertions, got {len(assertions)}")
    metrics = assertion_metrics(assertions)
    if metrics["core_assertion_count"] < 24:
        errors.append(
            f"assertion coverage: requires at least 24 AS-CORE multi-factor assertions, got {metrics['core_assertion_count']}"
        )
    if metrics["sihua_assertion_count"] < 6:
        errors.append(f"assertion coverage: requires at least 6 sihua assertions, got {metrics['sihua_assertion_count']}")
    if metrics["brightness_or_auxiliary_assertion_count"] < 6:
        errors.append("assertion coverage: requires at least 6 brightness or auxiliary modifier assertions")
    if metrics["raw_relation_assertion_count"] < 6:
        errors.append(
            f"assertion coverage: requires at least 6 raw relation assertions, got {metrics['raw_relation_assertion_count']}"
        )
    if metrics["palace_multi_predicate_assertion_count"] < 6:
        errors.append("assertion coverage: requires at least 6 palace multi-predicate assertions")
    covered_entries = {
        str(a.get("entry_id")) for a in assertions if isinstance(a, dict)
    }
    if quarantined_entry_ids is None:
        quarantined_entry_ids = {
            str(item.get("entry_id")) for item in load_quarantined_assertions() if item.get("entry_id")
        }
    quarantined_ids = set(quarantined_entry_ids)
    uncovered = sorted(
        eid for eid in entries_by_id if eid not in covered_entries and eid not in quarantined_ids
    )
    if uncovered:
        errors.append(f"assertion coverage: uncovered entries ({len(uncovered)}): {uncovered[:10]}")
    star_entries = [
        e for e in entries_by_id.values() if e.get("domain") == "star_profile"
    ]
    galaxy_entries = [
        e for e in entries_by_id.values() if e.get("domain") == "galaxy_profile"
    ]
    for entry in sorted(star_entries, key=lambda e: e["entry_id"]):
        if entry["entry_id"] not in covered_entries:
            errors.append(f"assertion coverage: missing star_profile entry {entry['entry_id']}")
    for entry in sorted(galaxy_entries, key=lambda e: e["entry_id"]):
        if entry["entry_id"] not in covered_entries:
            errors.append(f"assertion coverage: missing galaxy_profile entry {entry['entry_id']}")
    palace_codes = ["MG", "XD", "FQ", "ZN", "CB", "JE", "QY", "JY", "SY", "TZ", "FD", "FM"]
    assertion_entries = [
        entries_by_id[str(a.get("entry_id"))]
        for a in assertions
        if isinstance(a, dict) and str(a.get("entry_id")) in entries_by_id
    ]
    for code in palace_codes:
        sz_prefix = f"SZ-U2-{code}"
        if not any(
            e.get("work") == "SZ" and str(e.get("section_id", "")).startswith(sz_prefix)
            for e in assertion_entries
        ):
            errors.append(f"assertion coverage: missing SZ palace assertion for {sz_prefix}")
        jy_section = f"JY-U4-PALACES-{code}"
        if not any(
            e.get("work") == "JY" and e.get("section_id") == jy_section
            for e in assertion_entries
        ):
            errors.append(f"assertion coverage: missing JY palace assertion for {jy_section}")
    return errors


def _substitute_condition(node: Any, palace: str | None) -> Any:
    if isinstance(node, dict):
        if "fact" in node and isinstance(node.get("fact"), str) and "{palace}" in node["fact"]:
            if palace is None:
                raise AssertionDataError("palace is required to expand {palace} placeholder")
            out = copy.deepcopy(node)
            out["fact"] = node["fact"].replace("{palace}", palace)
            return out
        return {k: _substitute_condition(v, palace) for k, v in node.items()}
    if isinstance(node, list):
        return [_substitute_condition(v, palace) for v in node]
    return node


def validate_assertion_fact_paths(
    assertions: list[dict[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    chart = validation_chart()
    for assertion in assertions:
        if not isinstance(assertion, dict):
            continue
        aid = str(assertion.get("assertion_id"))
        entry = entries_by_id.get(str(assertion.get("entry_id")))
        condition = assertion.get("conditions")
        if entry is None or not isinstance(condition, dict):
            continue
        predicates = collect_predicates(condition)
        for pidx, pred in enumerate(predicates):
            if not isinstance(pred, dict) or not isinstance(pred.get("fact"), str):
                continue
            fact = pred["fact"]
            targets: list[str | None]
            if "{palace}" in fact:
                targets = list(CANONICAL_PALACES)
            else:
                targets = [None]
            for palace in targets:
                candidate = fact.replace("{palace}", palace) if palace else fact
                try:
                    result = resolve_fact(chart, candidate, "natal")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{aid}: conditions predicate[{pidx}]: {candidate} failed to resolve: {exc}")
                    break
                if not result.found and not str(result.reason or "").startswith("missing_fact"):
                    errors.append(
                        f"{aid}: conditions predicate[{pidx}]: {candidate} did not resolve: {result.reason or 'missing_fact'}"
                    )
                    break
    return errors


def build_assertion_record(
    assertion: dict[str, Any],
    entry: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    claim_ids = list(assertion.get("claim_ids") or [])
    claim_set = set(claim_ids)
    passages = [
        copy.deepcopy(p)
        for p in (entry.get("passages") or [])
        if isinstance(p, dict) and p.get("claim_id") in claim_set
    ]
    return {
        "assertion_schema_version": manifest.get("assertion_schema_version"),
        "assertion_version": manifest.get("assertion_version"),
        "assertion_id": assertion.get("assertion_id"),
        "entry_id": assertion.get("entry_id"),
        "entry_title": entry.get("title"),
        "entry_domain": entry.get("domain"),
        "work": entry.get("work"),
        "section_id": entry.get("section_id"),
        "section_title": entry.get("section_title"),
        "layer_scope": list(assertion.get("layer_scope") or []),
        "conditions": copy.deepcopy(assertion.get("conditions")),
        "outcome": copy.deepcopy(assertion.get("outcome")),
        "modality": assertion.get("modality"),
        "review_status": assertion.get("review_status"),
        "claim_ids": claim_ids,
        "quote": assertion.get("quote"),
        "subjects": copy.deepcopy(entry.get("subjects")),
        "passages": passages,
        "provenance": copy.deepcopy(entry.get("provenance")),
        **(
            {"observation_expectations": copy.deepcopy(assertion["observation_expectations"])}
            if "observation_expectations" in assertion else {}
        ),
    }


def build_assertion_catalog(
    assertions: list[dict[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    records = [
        build_assertion_record(a, entries_by_id[str(a["entry_id"])], manifest)
        for a in assertions
    ]
    records.sort(key=lambda r: (str(r["assertion_id"]), str(r["entry_id"])))
    return records


def build_assertion_summary(
    catalog: list[dict[str, Any]],
    assertions: list[dict[str, Any]],
    manifest: dict[str, Any],
    quarantined: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    work_counts = Counter(str(r["work"]) for r in catalog)
    domain_counts = Counter(str(r["entry_domain"]) for r in catalog)
    modality_counts = Counter(str(r["modality"]) for r in catalog)
    review_counts = Counter(str(r["review_status"]) for r in catalog)
    relation_count = sum(
        1
        for r in catalog
        if any(
            "relation_" in str(p.get("fact", ""))
            for p in collect_predicates(r.get("conditions"))
        )
    )
    covered_entries = {str(a["entry_id"]) for a in assertions if isinstance(a, dict)}
    metrics = assertion_metrics(catalog)
    return {
        "assertion_schema_version": manifest.get("assertion_schema_version"),
        "assertion_version": manifest.get("assertion_version"),
        "assertion_count": len(catalog),
        "covered_entry_count": len(covered_entries),
        "work_counts": {k: int(work_counts[k]) for k in sorted(work_counts)},
        "domain_counts": {k: int(domain_counts[k]) for k in sorted(domain_counts)},
        "modality_counts": {k: int(modality_counts[k]) for k in sorted(modality_counts)},
        "review_status_counts": {k: int(review_counts[k]) for k in sorted(review_counts)},
        "relation_assertion_count": relation_count,
        "core_assertion_count": metrics["core_assertion_count"],
        "multi_factor_assertion_count": metrics["multi_factor_assertion_count"],
        "sihua_assertion_count": metrics["sihua_assertion_count"],
        "brightness_assertion_count": metrics["brightness_assertion_count"],
        "auxiliary_modifier_assertion_count": metrics["auxiliary_modifier_assertion_count"],
        "brightness_or_auxiliary_assertion_count": metrics["brightness_or_auxiliary_assertion_count"],
        "raw_relation_assertion_count": metrics["raw_relation_assertion_count"],
        "palace_multi_predicate_assertion_count": metrics["palace_multi_predicate_assertion_count"],
        "quarantined_assertion_count": len(quarantined or []),
        "quarantined_entry_count": len({
            str(item.get("entry_id")) for item in (quarantined or [])
            if isinstance(item, dict) and item.get("entry_id")
        }),
    }


def serialize_catalog(catalog: list[dict[str, Any]]) -> str:
    return "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in catalog
    )


def serialize_summary(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def validate_assertions(
    directory: Path | str | None = None,
    *,
    check_generated: bool = True,
    entries_by_id: dict[str, dict[str, Any]] | None = None,
    review_records: list[dict[str, Any]] | None = None,
) -> list[str]:
    try:
        manifest, assertions = load_curated_assertions(directory)
        quarantined = load_quarantined_assertions(directory)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    if manifest.get("assertion_schema_version") != 1:
        return [f"assertion manifest: assertion_schema_version must be 1"]
    if not isinstance(manifest.get("assertion_version"), str) or not manifest.get("assertion_version", "").strip():
        return ["assertion manifest: assertion_version must be non-empty"]
    if entries_by_id is not None:
        ents = entries_by_id
    else:
        try:
            ents = load_entries_catalog()
        except Exception as exc:  # noqa: BLE001
            return [str(exc)]
    errors = validate_assertions_shape(
        assertions, ents, review_records=review_records
    )
    if errors:
        return errors
    errors = validate_quarantined_assertions(quarantined)
    if errors:
        return errors
    quarantined_entry_ids = {
        str(item.get("entry_id")) for item in quarantined if item.get("entry_id")
    }
    errors = validate_assertion_coverage(
        assertions, ents, quarantined_entry_ids=quarantined_entry_ids
    )
    if errors:
        return errors
    errors = validate_assertion_fact_paths(assertions, ents)
    if errors:
        return errors
    catalog = build_assertion_catalog(assertions, ents, manifest)
    summary = build_assertion_summary(catalog, assertions, manifest, quarantined)
    covered_ids = {str(a["entry_id"]) for a in assertions if isinstance(a, dict)}
    summary["total_entry_count"] = len(ents)
    summary["uncovered_entry_count"] = len(set(ents) - covered_ids)
    if check_generated:
        root = Path(directory) if directory is not None else ASSERTIONS_DIR
        summary_path = root / str(manifest.get("summary") or "summary.json")
        if not summary_path.exists():
            errors.append(f"assertion summary missing: {summary_path}")
        elif summary_path.read_text(encoding="utf-8") != serialize_summary(summary):
            errors.append("assertion summary.json is out of date; run scripts.kb.assertions build")
        if _is_default_assertions_dir(directory):
            errors.extend(index_mod.validate_index(check_summary=False))
    return errors


def build_assertions(
    directory: Path | str | None = None,
    *,
    write: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest, assertions = load_curated_assertions(directory)
    quarantined = load_quarantined_assertions(directory)
    ents = _curated_entries_by_id()
    errors = validate_assertions(directory, check_generated=False, entries_by_id=ents)
    if errors:
        raise AssertionDataError(
            f"assertion validation failed ({len(errors)} error(s)): " + "; ".join(errors[:5])
        )
    catalog = build_assertion_catalog(assertions, ents, manifest)
    summary = build_assertion_summary(catalog, assertions, manifest, quarantined)
    covered = {str(a["entry_id"]) for a in assertions if isinstance(a, dict)}
    summary["total_entry_count"] = len(ents)
    summary["uncovered_entry_count"] = len(set(ents) - covered)
    if write:
        root = Path(directory) if directory is not None else ASSERTIONS_DIR
        summary_path = root / str(manifest.get("summary") or "summary.json")
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(serialize_summary(summary), encoding="utf-8")
        if _is_default_assertions_dir(directory):
            index_mod.build_index()
    return catalog, summary


def _palace_code_map() -> dict[str, str]:
    codes = ["MG", "XD", "FQ", "ZN", "CB", "JE", "QY", "JY", "SY", "TZ", "FD", "FM"]
    return dict(zip(CANONICAL_PALACES, codes))


def compile_assertions(
    *,
    write: bool = True,
    assertions_dir: Path | str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest, assertions = load_curated_assertions(assertions_dir)
    ents = _curated_entries_by_id()
    errors = validate_assertions(
        assertions_dir, check_generated=False, entries_by_id=ents
    )
    if errors:
        raise AssertionDataError(
            f"cannot compile assertions ({len(errors)} error(s)): " + "; ".join(errors[:5])
        )
    catalog = build_assertion_catalog(assertions, ents, manifest)
    seed_path = ROOT / "docs/kb/rules/inference/rules.yaml"
    seed_doc = yaml.safe_load(seed_path.read_text(encoding="utf-8")) or {}
    seed_ids = {
        str(r.get("rule_id")) for r in (seed_doc.get("rules") or []) if isinstance(r, dict)
    }
    code_map = _palace_code_map()
    from scripts.kb import review as review_mod

    approved_rule_hashes: set[tuple[str, str]] = set()
    for record in review_mod.load_review_records():
        if not isinstance(record, dict) or record.get("decision") != "approved":
            continue
        for target in record.get("targets") or []:
            if (
                isinstance(target, dict)
                and target.get("kind") == "rule"
                and target.get("id")
                and target.get("content_hash")
            ):
                approved_rule_hashes.add((str(target["id"]), str(target["content_hash"])))
    compiled: list[dict[str, Any]] = []
    for assertion, record in zip(
        sorted(assertions, key=lambda a: str(a["assertion_id"])),
        catalog,
    ):
        entry = ents[str(assertion["entry_id"])]
        condition = record["conditions"]
        condition_text = json.dumps(condition, ensure_ascii=False)
        has_placeholder = "{palace}" in condition_text
        entry_palaces = list((entry.get("subjects") or {}).get("palaces") or [])
        if has_placeholder:
            if entry_palaces:
                raise AssertionDataError(
                    f"{assertion['assertion_id']}: placeholder in palace-bound entry"
                )
            targets: list[str | None] = list(CANONICAL_PALACES)
        elif entry_palaces:
            targets = [entry_palaces[0]]
        else:
            targets = [None]
        sources: list[dict[str, Any]] = []
        passage_by_id = {
            p.get("claim_id"): p for p in (record.get("passages") or []) if isinstance(p, dict)
        }
        for cid in assertion.get("claim_ids") or []:
            passage = passage_by_id.get(cid)
            if passage is None:
                raise AssertionDataError(
                    f"{assertion['assertion_id']}: missing passage for claim {cid}"
                )
            work = record.get("work")
            quote = str(passage.get("raw_text") or "")
            if work == "SZ":
                ps, pe = passage.get("page_start"), passage.get("page_end")
                if not isinstance(ps, int) or not isinstance(pe, int):
                    raise AssertionDataError(
                        f"{assertion['assertion_id']}: SZ passage {cid} missing page range"
                    )
                anchor = {"work": "SZ", "page_start": ps, "page_end": pe, "quote": quote}
            elif work == "JY":
                ls, le = passage.get("line_start"), passage.get("line_end")
                if not isinstance(ls, int) or not isinstance(le, int):
                    raise AssertionDataError(
                        f"{assertion['assertion_id']}: JY passage {cid} missing line range"
                    )
                anchor = {"work": "JY", "line_start": ls, "line_end": le, "quote": quote}
            elif work == "AX":
                tfile = passage.get("transcription_file")
                tls = passage.get("transcription_line_start")
                tle = passage.get("transcription_line_end")
                if not isinstance(tfile, str) or not tfile or not isinstance(tls, int) or not isinstance(tle, int):
                    raise AssertionDataError(
                        f"{assertion['assertion_id']}: AX passage {cid} missing transcription provenance"
                    )
                anchor = {
                    "work": "AX", "transcription_file": tfile,
                    "transcription_line_start": tls, "transcription_line_end": tle,
                    "printed_page_start": passage.get("printed_page_start"),
                    "printed_page_end": passage.get("printed_page_end"), "quote": quote,
                }
            else:
                raise AssertionDataError(f"{assertion['assertion_id']}: unknown work {work!r}")
            if anchor not in sources:
                sources.append(anchor)
        sources.sort(
            key=lambda s: (
                str(s.get("work")),
                int(s.get("page_start") or 0),
                int(s.get("line_start") or 0),
                str(s.get("quote")),
            )
        )
        is_phys = entry.get("domain") == "physiognomy_profile"
        prefix = "PHY-KN-" if is_phys else "INF-KN-"
        for target_palace in targets:
            if target_palace is None:
                rule_id = f"{prefix}{assertion['assertion_id']}"
                rule_condition = copy.deepcopy(condition)
            else:
                code = code_map[target_palace]
                rule_id = f"{prefix}{assertion['assertion_id']}-{code}"
                rule_condition = _substitute_condition(condition, target_palace)
            if is_phys:
                exp = copy.deepcopy(assertion.get("observation_expectations") or [])
                if not exp:
                    raise AssertionDataError(f"{assertion['assertion_id']}: physiognomy assertion missing observation_expectations")
                rule_condition = {"all": [rule_condition, *exp]}
            if rule_id in seed_ids:
                raise AssertionDataError(f"compiled rule_id collides with seed rule: {rule_id}")
            rule = {
                "rule_id": rule_id,
                "description": f"{entry.get('title')}：{record['outcome'].get('summary')}",
                "topic": "physiognomy" if is_phys else "core_inference",
                "rule_kind": "inference",
                "layer_scope": list(assertion.get("layer_scope") or []),
                "reasoning_moves": list(entry.get("reasoning_moves") or []),
                "modality": assertion.get("modality"),
                "condition": rule_condition,
                "conclusion": {
                    "summary": record["outcome"].get("summary"),
                    "tags": list(record["outcome"].get("tags") or []),
                },
                "source": copy.deepcopy(sources),
                "knowledge_refs": [
                    {
                        "assertion_id": assertion["assertion_id"],
                        "entry_id": assertion["entry_id"],
                        "claim_ids": list(assertion.get("claim_ids") or []),
                    }
                ],
                "review_status": "draft",
            }
            if (rule_id, review_mod.rule_content_hash(rule)) in approved_rule_hashes:
                rule["review_status"] = "reviewed"
            compiled.append(rule)
    compiled.sort(key=lambda r: str(r["rule_id"]))
    if len({r["rule_id"] for r in compiled}) != len(compiled):
        raise AssertionDataError("compiled rule_id collision")
    compiled_doc = {
        "schema_version": 2,
        "ruleset_version": RULESET_VERSION,
        "rules": compiled,
    }
    summary = {
        "ruleset_version": RULESET_VERSION,
        "compiled_rule_count": len(compiled),
        "assertion_family_count": len({r["knowledge_refs"][0]["assertion_id"] for r in compiled}),
        "expanded_rule_count": len(compiled),
        "assertion_count": len(catalog),
        "all_draft": all(r["review_status"] == "draft" for r in compiled),
        "review_status_counts": dict(sorted(Counter(r["review_status"] for r in compiled).items())),
    }
    if write:
        if not COMPILED_RULES_PATH.parent.exists():
            raise AssertionDataError(f"ruleset directory missing: {COMPILED_RULES_PATH.parent}")
        COMPILED_RULES_PATH.write_text(
            yaml.safe_dump(
                compiled_doc,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
                width=1000,
            ),
            encoding="utf-8",
        )
        if _is_default_assertions_dir(assertions_dir):
            index_mod.build_index()
    return compiled, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build/validate/compile knowledge assertions")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "validate", "summary", "compile"):
        p = sub.add_parser(name)
        p.add_argument("--assertions-dir", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            errors = validate_assertions(args.assertions_dir)
            if errors:
                print(f"assertions invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("assertions valid")
            return 0
        if args.command == "build":
            _catalog, summary = build_assertions(args.assertions_dir, write=True)
            print("assertions built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "summary":
            errors = validate_assertions(args.assertions_dir)
            if errors:
                raise AssertionDataError("; ".join(errors[:5]))
            _catalog, summary = build_assertions(args.assertions_dir, write=False)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "compile":
            _rules, summary = compile_assertions(write=True)
            print("compiled rules built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
