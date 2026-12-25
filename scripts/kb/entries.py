"""Deterministic main-corpus knowledge-entry catalogue, validator and query CLI."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.engine import _apply_op
from scripts.inference.facts import FactError, resolve_fact
from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_MODALITIES,
    ALLOWED_OPS,
    ALLOWED_REASONING_MOVES,
    ALLOWED_REVIEW_STATUSES,
    fact_domain,
    validate_condition,
)
from scripts.kb import index as index_mod
from scripts.kb.common import (
    JIANGYI_OUTLINE_PATH,
    ROOT,
    SECTION_TREE_PATH,
    load_source_lines,
    normalize_text,
    read_jsonl,
)
from zwds.chart import (
    BRANCHES,
    FU_STARS,
    MAIN_STARS,
    SHA_STARS,
    ZUO_STARS,
    build_chart,
)
from zwds.rules import load_ruleset as load_anshing_rules

KNOWLEDGE_DIR = ROOT / "docs/kb/knowledge"
MANIFEST_PATH = KNOWLEDGE_DIR / "manifest.yaml"
COVERAGE_PATH = KNOWLEDGE_DIR / "coverage.yaml"
CATALOG_PATH = KNOWLEDGE_DIR / "catalog.jsonl"
SUMMARY_PATH = KNOWLEDGE_DIR / "summary.json"

ALLOWED_DOMAINS = {
    "star_profile",
    "galaxy_profile",
    "auxiliary_profile",
    "transformation_profile",
    "palace_overview",
    "palace_star",
    "palace_disease_category",
    "physiognomy_profile",
}
PALACE_BOUND_DOMAINS = {
    "palace_overview",
    "palace_star",
    "palace_disease_category",
}
CANONICAL_PALACES = [
    "命宮",
    "兄弟宮",
    "夫妻宮",
    "子女宮",
    "財帛宮",
    "疾厄宮",
    "遷移宮",
    "交友宮",
    "事業宮",
    "田宅宮",
    "福德宮",
    "父母宮",
]
CANONICAL_BRANCHES = list(BRANCHES)
GALAXY_GROUPS = {f"G{i}" for i in range(1, 7)}
CORE_SZ_ROOTS = (
    "SZ-U1-ZHENGYAO",
    "SZ-U1-GALAXY",
    "SZ-U1-FZZL",
    "SZ-U2",
)
ALLOWED_WORKS = {"DEMO"}  # fallback; use allowed_works() for dynamic BYO works
ALLOWED_COVERAGE_CLASSES = {"non_entry", "reserved"}

REQUIRED_ENTRY_KEYS = {
    "entry_id",
    "work",
    "section_id",
    "domain",
    "title",
    "subjects",
    "modality",
    "reasoning_moves",
    "review_status",
    "chart_facts",
    "related_entries",
}
OPTIONAL_ENTRY_KEYS = {"line_spans", "quote", "observation_descriptors"}
ALLOWED_ENTRY_KEYS = REQUIRED_ENTRY_KEYS | OPTIONAL_ENTRY_KEYS
SUBJECT_KEYS = {"stars", "palaces", "branches", "galaxy_group"}
HINT_KEYS = {"fact", "op", "value", "scope"}


class KnowledgeEntryError(RuntimeError):
    """Raised for malformed curated knowledge or query failures."""


@lru_cache(maxsize=1)
def canonical_star_names() -> frozenset[str]:
    names: set[str] = set(MAIN_STARS) | set(FU_STARS) | set(ZUO_STARS) | set(SHA_STARS)
    ruleset = load_anshing_rules()
    for rid, table in ruleset.tables.items():
        if rid.startswith("brightness."):
            for values in table["rows"].values():
                names.update(values.keys())
    for key in (
        "stars.changsheng_order",
        "stars.boshi_order",
        "stars.jiangqian_order",
        "stars.suiqian_order",
    ):
        names.update(ruleset.param(key)["order"])
    names.update({"化祿", "化權", "化科", "化忌"})
    return frozenset(names)


@lru_cache(maxsize=16)
def load_work_claims(work: str) -> list[dict[str, Any]]:
    filename = "demo_claims.jsonl" if work == "DEMO" else f"{work.lower()}_claims.jsonl"
    path = ROOT / "docs/kb/claims" / filename
    return read_jsonl(path) if path.exists() else []


@lru_cache(maxsize=1)
def load_section_works() -> dict[str, dict[str, Any]]:
    tree = yaml.safe_load(SECTION_TREE_PATH.read_text(encoding="utf-8")) or {}
    return {w["work_id"]: w for w in tree.get("works", [])}


def allowed_works() -> set[str]:
    try:
        works = set(load_section_works())
    except Exception:  # noqa: BLE001
        works = set()
    return works or set(ALLOWED_WORKS)


def _work_nodes(work: str) -> list[dict[str, Any]]:
    return list(load_section_works()[work]["nodes"])


def _node_by_id(work: str, section_id: str) -> dict[str, Any] | None:
    return next((n for n in _work_nodes(work) if n.get("section_id") == section_id), None)


def _children_map(nodes: list[dict[str, Any]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for node in nodes:
        parent = node.get("parent_id")
        if parent:
            out.setdefault(str(parent), []).append(str(node["section_id"]))
    return out


def _descendant_ids(nodes: list[dict[str, Any]], root: str) -> list[str]:
    children = _children_map(nodes)
    out: list[str] = []
    stack = [root]
    seen: set[str] = set()
    while stack:
        sid = stack.pop()
        if sid in seen:
            continue
        seen.add(sid)
        out.append(sid)
        stack.extend(children.get(sid, []))
    return out


def required_sz_sections() -> list[str]:
    nodes = _work_nodes("SZ")
    out: set[str] = set()
    for root in CORE_SZ_ROOTS:
        out.update(_descendant_ids(nodes, root))
    return sorted(out)


def required_jy_chapters() -> dict[str, tuple[int, int]]:
    outline = yaml.safe_load(JIANGYI_OUTLINE_PATH.read_text(encoding="utf-8")) or {}
    out: dict[str, tuple[int, int]] = {}
    for node in outline.get("nodes", []):
        if isinstance(node, dict) and node.get("parent_id") == "JY-U4-PALACES":
            out[str(node["section_id"])] = (
                int(node["line_start"]),
                int(node["line_end"]),
            )
    return out


def _knowledge_root(directory: Path | str | None = None) -> Path:
    return Path(directory) if directory is not None else KNOWLEDGE_DIR


def load_curated(directory: Path | str | None = None) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    root = _knowledge_root(directory)
    manifest_path = root / "manifest.yaml"
    if not manifest_path.exists():
        raise KnowledgeEntryError(f"Knowledge manifest not found: {manifest_path}")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    if not isinstance(manifest, dict):
        raise KnowledgeEntryError("manifest.yaml must be a mapping")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise KnowledgeEntryError("manifest.yaml: files must be a non-empty list")
    entries: list[dict[str, Any]] = []
    for rel in files:
        path = root / str(rel)
        if not path.exists():
            raise KnowledgeEntryError(f"Curated entry file not found: {path}")
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list):
            raise KnowledgeEntryError(f"{rel}: expected mapping with entries list")
        for item in doc["entries"]:
            if isinstance(item, dict):
                entries.append(item)
            else:
                entries.append(item)  # let shape validation report it
    coverage_name = manifest.get("coverage") or "coverage.yaml"
    coverage_path = root / str(coverage_name)
    if not coverage_path.exists():
        raise KnowledgeEntryError(f"Coverage file not found: {coverage_path}")
    coverage = yaml.safe_load(coverage_path.read_text(encoding="utf-8")) or {}
    if not isinstance(coverage, dict):
        raise KnowledgeEntryError("coverage.yaml must be a mapping")
    return manifest, entries, coverage


def _entry_label(entry: Any, idx: int) -> str:
    if isinstance(entry, dict) and isinstance(entry.get("entry_id"), str) and entry["entry_id"].strip():
        return entry["entry_id"]
    return f"entries[{idx}]"


def _validate_subject_list(
    values: Any,
    *,
    field: str,
    allowed: set[str] | frozenset[str],
    entry_id: str,
    errors: list[str],
) -> list[str]:
    if not isinstance(values, list):
        errors.append(f"{entry_id}: subjects.{field} must be a list")
        return []
    if any(not isinstance(v, str) or not v.strip() for v in values):
        errors.append(f"{entry_id}: subjects.{field} must contain non-empty strings")
        return []
    if len(values) != len(set(values)):
        errors.append(f"{entry_id}: subjects.{field} contains duplicates")
    bad = sorted(v for v in values if v not in allowed)
    if bad:
        errors.append(f"{entry_id}: subjects.{field} contains non-canonical values {bad}")
    return [v for v in values if isinstance(v, str)]


def validate_entries_shape(
    entries: list[dict[str, Any]],
    *,
    source_lines: list[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(entries, list):
        return ["entries: must be a list"]
    lines = source_lines if source_lines is not None else load_source_lines("DEMO")
    stars_allowed = canonical_star_names()
    seen_ids: set[str] = set()
    for idx, entry in enumerate(entries):
        label = _entry_label(entry, idx)
        if not isinstance(entry, dict):
            errors.append(f"{label}: entry must be a mapping")
            continue
        extra_keys = sorted(set(entry) - ALLOWED_ENTRY_KEYS)
        if extra_keys:
            errors.append(f"{label}: unknown keys {extra_keys}")
        for key in sorted(REQUIRED_ENTRY_KEYS):
            if key not in entry:
                errors.append(f"{label}: missing required field {key}")
            elif key != "related_entries" and entry[key] in (None, "", []):
                errors.append(f"{label}: missing required field {key}")
        entry_id = entry.get("entry_id")
        if not isinstance(entry_id, str) or not entry_id.strip():
            errors.append(f"{label}: entry_id must be a non-empty string")
        else:
            label = entry_id.strip()
            if entry_id in seen_ids:
                errors.append(f"{entry_id}: duplicate entry_id")
            seen_ids.add(entry_id)
        work = entry.get("work")
        if work not in allowed_works():
            errors.append(f"{label}: invalid work {work!r}")
        section_id = entry.get("section_id")
        node = None
        if not isinstance(section_id, str) or not section_id.strip():
            errors.append(f"{label}: section_id must be a non-empty string")
        elif work in allowed_works():
            node = _node_by_id(work, section_id)
            if node is None:
                errors.append(f"{label}: section_id not found in {work} section tree: {section_id}")
        domain = entry.get("domain")
        if domain not in ALLOWED_DOMAINS:
            errors.append(f"{label}: invalid domain {domain!r}")
        if not isinstance(entry.get("title"), str) or not entry.get("title", "").strip():
            errors.append(f"{label}: title must be a non-empty string")
        subjects = entry.get("subjects")
        sub_stars: list[str] = []
        sub_palaces: list[str] = []
        if not isinstance(subjects, dict):
            errors.append(f"{label}: subjects must be a mapping")
        else:
            extra_sub = sorted(set(subjects) - SUBJECT_KEYS)
            missing_sub = sorted(SUBJECT_KEYS - set(subjects))
            if extra_sub:
                errors.append(f"{label}: subjects unknown keys {extra_sub}")
            if missing_sub:
                errors.append(f"{label}: subjects missing keys {missing_sub}")
            sub_stars = _validate_subject_list(
                subjects.get("stars", []),
                field="stars",
                allowed=stars_allowed,
                entry_id=label,
                errors=errors,
            )
            sub_palaces = _validate_subject_list(
                subjects.get("palaces", []),
                field="palaces",
                allowed=set(CANONICAL_PALACES),
                entry_id=label,
                errors=errors,
            )
            _validate_subject_list(
                subjects.get("branches", []),
                field="branches",
                allowed=set(CANONICAL_BRANCHES),
                entry_id=label,
                errors=errors,
            )
            if "galaxy_group" in subjects:
                gg = subjects.get("galaxy_group")
                if gg is not None and (not isinstance(gg, str) or gg not in GALAXY_GROUPS):
                    errors.append(f"{label}: subjects.galaxy_group invalid {gg!r}")
        modality = entry.get("modality")
        if modality not in ALLOWED_MODALITIES:
            errors.append(f"{label}: invalid modality {modality!r}")
        moves = entry.get("reasoning_moves")
        if not isinstance(moves, list) or not moves:
            errors.append(f"{label}: reasoning_moves must be a non-empty list")
        else:
            if any(not isinstance(m, str) for m in moves):
                errors.append(f"{label}: reasoning_moves must contain strings")
            else:
                if len(moves) != len(set(moves)):
                    errors.append(f"{label}: reasoning_moves contains duplicates")
                bad = sorted(m for m in moves if m not in ALLOWED_REASONING_MOVES)
                if bad:
                    errors.append(f"{label}: invalid reasoning_move {bad}")
        review = entry.get("review_status")
        if review not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{label}: invalid review_status {review!r}")
        if domain == "star_profile" and len(sub_stars) != 1:
            errors.append(f"{label}: star_profile requires exactly one subject star")
        if domain == "galaxy_profile":
            if not sub_stars:
                errors.append(f"{label}: galaxy_profile requires subject stars")
            if isinstance(subjects, dict) and subjects.get("galaxy_group") not in GALAXY_GROUPS:
                errors.append(f"{label}: galaxy_profile requires subjects.galaxy_group G1..G6")
        if domain in PALACE_BOUND_DOMAINS and not sub_palaces:
            errors.append(f"{label}: {domain} requires subjects.palaces")

        hints = entry.get("chart_facts")
        if not isinstance(hints, list) or not hints:
            errors.append(f"{label}: chart_facts must be a non-empty list")
        else:
            for hidx, hint in enumerate(hints):
                hlabel = f"{label}: chart_facts[{hidx}]"
                if not isinstance(hint, dict):
                    errors.append(f"{hlabel}: must be a mapping")
                    continue
                extra = sorted(set(hint) - HINT_KEYS)
                if extra:
                    errors.append(f"{hlabel}: unknown keys {extra}")
                for key in ("fact", "op", "value"):
                    if key not in hint:
                        errors.append(f"{hlabel}: missing {key}")
                fact = hint.get("fact")
                op = hint.get("op")
                if not isinstance(fact, str) or not fact.strip():
                    errors.append(f"{hlabel}: fact must be a non-empty string")
                    continue
                if not isinstance(op, str) or op not in ALLOWED_OPS:
                    errors.append(f"{hlabel}: invalid op {op!r}")
                scope = hint.get("scope", "natal")
                if scope not in ALLOWED_LAYER_SCOPES:
                    errors.append(f"{hlabel}: invalid scope {scope!r}")
                if fact_domain(fact) != "chart" or fact.startswith("observation."):
                    errors.append(
                        f"{hlabel}: chart facts must use chart domain, got {fact!r}"
                    )
                pred = {k: hint[k] for k in ("fact", "op", "value") if k in hint}
                for err in validate_condition({"all": [pred]}):
                    errors.append(f"{hlabel}: {err}")
                placeholder_count = fact.count("{palace}")
                if placeholder_count:
                    if placeholder_count != 1 or not fact.startswith("palace.{palace}."):
                        errors.append(f"{hlabel}: {{palace}} placeholder must be palace.{{palace}}.*")
                    if sub_palaces:
                        errors.append(
                            f"{hlabel}: {{palace}} placeholder only allowed when subjects.palaces is empty"
                        )
                    if domain in PALACE_BOUND_DOMAINS:
                        errors.append(
                            f"{hlabel}: palace-bound domain {domain} cannot use {{palace}} placeholder"
                        )
                elif fact.startswith("palace."):
                    parts = fact.split(".")
                    palace = parts[1] if len(parts) > 1 else ""
                    if palace not in CANONICAL_PALACES:
                        errors.append(f"{hlabel}: unknown palace in fact {palace!r}")
                    elif not sub_palaces or palace not in sub_palaces:
                        errors.append(
                            f"{hlabel}: concrete palace fact {palace!r} must match subjects.palaces"
                        )
        if "observation_descriptors" in entry:
            descriptors = entry.get("observation_descriptors")
            if not isinstance(descriptors, list):
                errors.append(f"{label}: observation_descriptors must be a list")
            else:
                try:
                    from scripts.kb.physiognomy import load_observation_schema
                    fields = (load_observation_schema().get("fields") or {})
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{label}: observation schema unavailable: {exc}")
                    fields = {}
                for didx, desc in enumerate(descriptors):
                    dlabel = f"{label}: observation_descriptors[{didx}]"
                    if not isinstance(desc, dict):
                        errors.append(f"{dlabel}: must be a mapping")
                        continue
                    if set(desc) != {"field", "value"}:
                        errors.append(f"{dlabel}: expected {{field, value}}")
                        continue
                    field, value = desc.get("field"), desc.get("value")
                    if field not in fields:
                        errors.append(f"{dlabel}: unknown observation field {field!r}")
                    else:
                        allowed = set(str(v) for v in (fields[field].get("values") or []))
                        if value not in allowed:
                            errors.append(f"{dlabel}: value {value!r} not in controlled vocabulary for {field}")
        related = entry.get("related_entries")
        if not isinstance(related, list) or any(not isinstance(x, str) or not x.strip() for x in related):
            errors.append(f"{label}: related_entries must be a list of entry ids")
        else:
            if len(related) != len(set(related)):
                errors.append(f"{label}: related_entries contains duplicates")
            if entry.get("entry_id") in related:
                errors.append(f"{label}: related_entries cannot reference itself")

        line_spans = entry.get("line_spans")
        quote = entry.get("quote")
        if work in {"JY", "DEMO"}:
            if not isinstance(line_spans, list) or not line_spans:
                errors.append(f"{label}: JY entries require non-empty line_spans")
            else:
                for sidx, span in enumerate(line_spans):
                    slabel = f"{label}: line_spans[{sidx}]"
                    if not isinstance(span, dict) or set(span) != {"line_start", "line_end"}:
                        errors.append(f"{slabel}: expected {{line_start, line_end}}")
                        continue
                    ls, le = span.get("line_start"), span.get("line_end")
                    if (
                        not isinstance(ls, int)
                        or isinstance(ls, bool)
                        or not isinstance(le, int)
                        or isinstance(le, bool)
                        or ls < 1
                        or le < ls
                    ):
                        errors.append(f"{slabel}: invalid line range {ls!r}-{le!r}")
                        continue
                    if node is not None:
                        n_start, n_end = int(node["line_start"]), int(node["line_end"])
                        if not (n_start <= ls <= le <= n_end):
                            errors.append(
                                f"{slabel}: lines {ls}-{le} outside section {section_id} lines {n_start}-{n_end}"
                            )
                    if le > len(lines):
                        errors.append(f"{slabel}: lines {ls}-{le} exceed source length {len(lines)}")
                if not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{label}: JY entries require non-empty quote")
                else:
                    span_texts = []
                    for span in line_spans if isinstance(line_spans, list) else []:
                        if not isinstance(span, dict):
                            continue
                        ls, le = span.get("line_start"), span.get("line_end")
                        if (
                            isinstance(ls, int)
                            and isinstance(le, int)
                            and 1 <= ls <= le <= len(lines)
                        ):
                            span_texts.append(normalize_text("".join(lines[ls - 1 : le])))
                    if span_texts and not any(normalize_text(quote) in text for text in span_texts):
                        errors.append(f"{label}: quote not found in line_spans")
        else:
            if line_spans not in (None, []):
                errors.append(f"{label}: line_spans only allowed for JY entries")
            if quote not in (None, ""):
                errors.append(f"{label}: quote only allowed for JY entries")
    return errors


def validate_coverage(
    entries: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if not isinstance(coverage, dict):
        return ["coverage: must be a mapping"]
    if coverage.get("version") not in (None, 1):
        errors.append(f"coverage: unsupported version {coverage.get('version')!r}")
    entries_by_id = {
        e.get("entry_id"): e for e in entries if isinstance(e, dict) and isinstance(e.get("entry_id"), str)
    }
    # SZ
    sz_cov = coverage.get("sz")
    if not isinstance(sz_cov, dict) or not isinstance(sz_cov.get("sections"), list):
        errors.append("coverage.sz.sections must be a list")
    else:
        required = set(required_sz_sections())
        seen_sections: set[str] = set()
        used_entries: set[str] = set()
        for idx, item in enumerate(sz_cov["sections"]):
            label = f"coverage.sz.sections[{idx}]"
            if not isinstance(item, dict):
                errors.append(f"{label}: must be a mapping")
                continue
            sid = item.get("section_id")
            if not isinstance(sid, str) or not sid:
                errors.append(f"{label}: missing section_id")
                continue
            if item.get("section_id") in seen_sections:
                errors.append(f"coverage: duplicate assignment for section {sid}")
            seen_sections.add(sid)
            if sid not in required:
                errors.append(f"coverage: unknown or out-of-scope SZ section {sid}")
            has_entry = "entry_id" in item
            has_class = "classification" in item
            if has_entry == has_class:
                errors.append(f"coverage: section {sid} must have exactly one of entry_id or classification")
                continue
            if has_entry:
                eid = item.get("entry_id")
                if not isinstance(eid, str) or eid not in entries_by_id:
                    errors.append(f"coverage: section {sid}: unknown entry_id {eid!r}")
                    continue
                if eid in used_entries:
                    errors.append(f"coverage: duplicate entry assignment {eid} for section {sid}")
                used_entries.add(eid)
                entry = entries_by_id[eid]
                if entry.get("work") != "SZ":
                    errors.append(f"coverage: entry {eid}: work must be SZ for section {sid}")
                if entry.get("section_id") != sid:
                    errors.append(
                        f"coverage: entry {eid}: section_id {entry.get('section_id')!r} != coverage section {sid!r}"
                    )
            else:
                cls = item.get("classification")
                if cls not in ALLOWED_COVERAGE_CLASSES:
                    errors.append(f"coverage: section {sid}: invalid classification {cls!r}")
                if not isinstance(item.get("reason"), str) or not item.get("reason", "").strip():
                    errors.append(f"coverage: section {sid}: classification requires non-empty reason")
        for sid in sorted(required - seen_sections):
            errors.append(f"coverage: missing required SZ section {sid}")
        for eid, entry in sorted(entries_by_id.items()):
            if entry.get("work") == "SZ" and eid not in used_entries:
                errors.append(f"entry {eid}: not assigned in coverage.sz.sections")
    # JY
    jy_cov = coverage.get("jy")
    if not isinstance(jy_cov, dict) or not isinstance(jy_cov.get("chapters"), list):
        errors.append("coverage.jy.chapters must be a list")
    else:
        expected_chapters = required_jy_chapters()
        seen_chapters: set[str] = set()
        used_entries: set[str] = set()
        for idx, item in enumerate(jy_cov["chapters"]):
            label = f"coverage.jy.chapters[{idx}]"
            if not isinstance(item, dict):
                errors.append(f"{label}: must be a mapping")
                continue
            sid = item.get("section_id")
            if not isinstance(sid, str) or not sid:
                errors.append(f"{label}: missing section_id")
                continue
            if sid in seen_chapters:
                errors.append(f"coverage: duplicate JY chapter {sid}")
            seen_chapters.add(sid)
            if sid not in expected_chapters:
                errors.append(f"coverage: unknown JY palace chapter {sid}")
                continue
            chapter_start, chapter_end = expected_chapters[sid]
            eids = item.get("entries")
            if not isinstance(eids, list) or not eids:
                errors.append(f"coverage: JY chapter {sid}: entries must be a non-empty list")
                eids = []
            intervals: list[tuple[int, int, str]] = []
            for eid in eids:
                if not isinstance(eid, str) or eid not in entries_by_id:
                    errors.append(f"coverage: JY chapter {sid}: unknown entry {eid!r}")
                    continue
                if eid in used_entries:
                    errors.append(f"coverage: duplicate JY entry assignment {eid}")
                used_entries.add(eid)
                entry = entries_by_id[eid]
                if entry.get("work") != "JY":
                    errors.append(f"coverage: entry {eid}: work must be JY for chapter {sid}")
                if entry.get("section_id") != sid:
                    errors.append(
                        f"coverage: entry {eid}: section_id {entry.get('section_id')!r} != chapter {sid!r}"
                    )
                spans = entry.get("line_spans")
                if isinstance(spans, list):
                    for span in spans:
                        if isinstance(span, dict):
                            ls, le = span.get("line_start"), span.get("line_end")
                            if isinstance(ls, int) and isinstance(le, int):
                                intervals.append((ls, le, eid))
            non_entry_spans = item.get("non_entry_spans", [])
            if non_entry_spans is None:
                non_entry_spans = []
            if not isinstance(non_entry_spans, list):
                errors.append(f"coverage: JY chapter {sid}: non_entry_spans must be a list")
                non_entry_spans = []
            for nidx, span in enumerate(non_entry_spans):
                slabel = f"coverage: JY chapter {sid}: non_entry_spans[{nidx}]"
                if not isinstance(span, dict):
                    errors.append(f"{slabel}: must be a mapping")
                    continue
                ls, le = span.get("line_start"), span.get("line_end")
                if not isinstance(ls, int) or not isinstance(le, int) or ls > le:
                    errors.append(f"{slabel}: invalid line range")
                    continue
                if not isinstance(span.get("reason"), str) or not span.get("reason", "").strip():
                    errors.append(f"{slabel}: requires non-empty reason")
                intervals.append((ls, le, f"non_entry:{ls}-{le}"))
            if not intervals:
                errors.append(f"coverage: JY chapter {sid}: no line spans to cover chapter")
                continue
            for ls, le, source in intervals:
                if not (chapter_start <= ls <= le <= chapter_end):
                    errors.append(
                        f"coverage: JY chapter {sid}: span {ls}-{le} ({source}) outside {chapter_start}-{chapter_end}"
                    )
            sorted_intervals = sorted(intervals, key=lambda x: (x[0], x[1]))
            prev_end = chapter_start - 1
            for ls, le, source in sorted_intervals:
                if ls <= prev_end:
                    errors.append(
                        f"coverage: JY chapter {sid}: overlapping line spans near {ls}-{le} ({source})"
                    )
                elif ls > prev_end + 1:
                    errors.append(
                        f"coverage: JY chapter {sid}: gap lines {prev_end + 1}-{ls - 1} before {source}"
                    )
                prev_end = max(prev_end, le)
            if prev_end < chapter_end:
                errors.append(
                    f"coverage: JY chapter {sid}: gap lines {prev_end + 1}-{chapter_end} at chapter end"
                )
        for sid in sorted(set(expected_chapters) - seen_chapters):
            errors.append(f"coverage: missing JY palace chapter {sid}")
        for eid, entry in sorted(entries_by_id.items()):
            if entry.get("work") == "JY" and eid not in used_entries:
                if not str(entry.get("section_id", "")).startswith("JY-U4-PALACES-"):
                    continue
                errors.append(f"entry {eid}: not assigned in coverage.jy.chapters")
    return errors


def validate_related_entries(entries: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    by_id = {
        e.get("entry_id"): e for e in entries if isinstance(e, dict) and isinstance(e.get("entry_id"), str)
    }
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        eid = entry.get("entry_id")
        related = entry.get("related_entries")
        if not isinstance(related, list):
            continue
        subj = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
        e_palaces = set(subj.get("palaces") or []) if isinstance(subj.get("palaces"), list) else set()
        e_stars = set(subj.get("stars") or []) if isinstance(subj.get("stars"), list) else set()
        for target_id in related:
            if target_id == eid:
                errors.append(f"{eid}: related_entries: self reference")
                continue
            target = by_id.get(target_id)
            if target is None:
                errors.append(f"{eid}: related_entries: unknown target {target_id}")
                continue
            if target.get("work") == entry.get("work"):
                errors.append(f"{eid}: related_entries: must cross works, got {target_id}")
            t_related = target.get("related_entries")
            if not isinstance(t_related, list) or eid not in t_related:
                errors.append(f"{eid}: related_entries: asymmetric link to {target_id}")
            t_subj = target.get("subjects") if isinstance(target.get("subjects"), dict) else {}
            t_palaces = set(t_subj.get("palaces") or []) if isinstance(t_subj.get("palaces"), list) else set()
            t_stars = set(t_subj.get("stars") or []) if isinstance(t_subj.get("stars"), list) else set()
            if not ((e_palaces & t_palaces) or (e_stars & t_stars)):
                errors.append(
                    f"{eid}: related_entries: no shared palace or star with {target_id}"
                )
    return errors


@lru_cache(maxsize=1)
def validation_charts() -> dict[str, dict[str, Any]]:
    fixtures_dir = ROOT / "tests/fixtures/anshing_cases"
    wanted = ("ax-01", "ax-05", "ax-09", "ax-17")
    charts: dict[str, dict[str, Any]] = {}
    ansing = load_anshing_rules()
    for cid in wanted:
        matches = sorted(fixtures_dir.glob(f"{cid}_*.yaml"))
        if not matches:
            continue
        path = matches[0]
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not doc.get("input"):
            continue
        charts[cid] = build_chart(
            doc["input"],
            ruleset=ansing,
            pan_type=doc.get("pan_type", "heaven"),
            query={
                "year": 2050,
                "month": 1,
                "day": 1,
                "day_ganzhi": "甲子",
                "hour": "12:00",
            },
        )
    return charts


def validate_chart_facts(entries: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_errors: set[str] = set()

    def add(msg: str) -> None:
        if msg not in seen_errors:
            seen_errors.add(msg)
            errors.append(msg)

    charts = validation_charts()
    if not charts:
        return ["validation charts unavailable: no named engine fixtures found"]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get("entry_id"))
        hints = entry.get("chart_facts")
        if not isinstance(hints, list):
            continue
        for hidx, hint in enumerate(hints):
            if not isinstance(hint, dict):
                continue
            fact_template = hint.get("fact")
            op = hint.get("op")
            expected = hint.get("value")
            scope = hint.get("scope", "natal") or "natal"
            if not isinstance(fact_template, str) or not isinstance(op, str):
                continue
            if "{palace}" in fact_template:
                candidates = [fact_template.replace("{palace}", p) for p in CANONICAL_PALACES]
            else:
                candidates = [fact_template]
            for cid, chart in charts.items():
                for candidate in candidates:
                    try:
                        result = resolve_fact(chart, candidate, scope)
                    except (FactError, Exception) as exc:  # noqa: BLE001
                        add(
                            f"{eid}: chart_facts[{hidx}]: {candidate} (scope={scope}, chart={cid}) "
                            f"failed to resolve: {exc}"
                        )
                        continue
                    if not result.found:
                        add(
                            f"{eid}: chart_facts[{hidx}]: {candidate} (scope={scope}, chart={cid}) "
                            f"did not resolve: {result.reason or 'missing_fact'}"
                        )
                        continue
                    try:
                        outcome = _apply_op(op, result.value, expected)
                    except Exception as exc:  # noqa: BLE001
                        add(
                            f"{eid}: chart_facts[{hidx}]: {candidate} op {op!r} failed: {exc}"
                        )
                        continue
                    if outcome is None:
                        add(
                            f"{eid}: chart_facts[{hidx}]: {candidate} op {op!r} returned unknown"
                        )
    return errors


def _passage_from_claim(claim: dict[str, Any]) -> dict[str, Any]:
    passage = {
        "claim_id": claim.get("claim_id"),
        "raw_text": claim.get("raw_text"),
        "block_type": claim.get("block_type"),
        "page_start": claim.get("page_start"),
        "page_end": claim.get("page_end"),
        "line_start": claim.get("line_start"),
        "line_end": claim.get("line_end"),
        "source_lines": claim.get("source_lines"),
        "source_status": claim.get("source_status"),
        "review_status": claim.get("review_status"),
    }
    for key in (
        "transcription_file", "transcription_line_start", "transcription_line_end",
        "printed_page_start", "printed_page_end",
    ):
        if key in claim:
            passage[key] = claim.get(key)
    return passage


def _section_path(work: str, section_id: str) -> list[str]:
    nodes = _work_nodes(work)
    by_id = {n["section_id"]: n for n in nodes}
    titles: list[str] = []
    current = by_id.get(section_id)
    seen: set[str] = set()
    while current and current.get("section_id") not in seen:
        seen.add(str(current["section_id"]))
        titles.append(str(current.get("title")))
        parent = current.get("parent_id")
        current = by_id.get(parent) if parent else None
    titles.reverse()
    return titles


def _build_entry_records(
    entries: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    claims_by_work: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if claims_by_work is None:
        claims_by_work = {work: load_work_claims(work) for work in allowed_works()}
    works = load_section_works()
    nodes_cache = {work: _work_nodes(work) for work in allowed_works()}
    catalogs: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get("entry_id"))
        work = str(entry.get("work"))
        section_id = str(entry.get("section_id"))
        node = _node_by_id(work, section_id)
        if node is None:
            errors.append(f"{eid}: section not found: {work} {section_id}")
            continue
        work_meta = works[work]
        claims = claims_by_work.get(work, [])
        passages: list[dict[str, Any]] = []
        if work in {"SZ", "AX"}:
            subtree = set(_descendant_ids(nodes_cache[work], section_id))
            relevant = [
                c for c in claims
                if c.get("section_id") in subtree and str(c.get("raw_text") or "").strip()
            ]
            passages = [_passage_from_claim(c) for c in relevant]
            page_starts = [int(p["page_start"]) for p in passages if isinstance(p.get("page_start"), int)]
            page_ends = [int(p["page_end"]) for p in passages if isinstance(p.get("page_end"), int)]
            page_range = [min(page_starts), max(page_ends)] if page_starts and page_ends else None
            line_range = None
        else:
            spans = entry.get("line_spans") if isinstance(entry.get("line_spans"), list) else []
            span_intervals = sorted(
                (int(s["line_start"]), int(s["line_end"]))
                for s in spans
                if isinstance(s, dict)
                and isinstance(s.get("line_start"), int)
                and isinstance(s.get("line_end"), int)
            )
            relevant = [
                c for c in claims
                if isinstance(c.get("line_start"), int)
                and any(ls <= int(c["line_start"]) <= le for ls, le in span_intervals)
                and str(c.get("raw_text") or "").strip()
            ]
            passages = [_passage_from_claim(c) for c in relevant]
            if span_intervals:
                line_range = [min(ls for ls, _ in span_intervals), max(le for _, le in span_intervals)]
            else:
                line_range = None
            page_range = None
        if not passages:
            errors.append(f"{eid}: no source claims/passages found for section {section_id}")
            continue
        provenance = {
            "work": work,
            "work_title": work_meta.get("title"),
            "author": work_meta.get("author"),
            "section_id": section_id,
            "section_title": node.get("title"),
            "section_path": _section_path(work, section_id),
            "source_file": work_meta.get("source_file"),
            "page_range": page_range,
            "line_range": line_range,
        }
        record: dict[str, Any] = {
            "schema_version": manifest.get("schema_version"),
            "knowledge_version": manifest.get("knowledge_version"),
            "entry_id": eid,
            "work": work,
            "work_title": work_meta.get("title"),
            "section_id": section_id,
            "section_title": node.get("title"),
            "domain": entry.get("domain"),
            "title": entry.get("title"),
            "subjects": {
                "stars": list(entry.get("subjects", {}).get("stars", [])),
                "palaces": list(entry.get("subjects", {}).get("palaces", [])),
                "branches": list(entry.get("subjects", {}).get("branches", [])),
                "galaxy_group": entry.get("subjects", {}).get("galaxy_group"),
            },
            "modality": entry.get("modality"),
            "reasoning_moves": list(entry.get("reasoning_moves") or []),
            "review_status": entry.get("review_status"),
            "chart_facts": [
                {
                    "fact": h.get("fact"),
                    "op": h.get("op"),
                    "value": h.get("value"),
                    "scope": h.get("scope", "natal") or "natal",
                }
                for h in (entry.get("chart_facts") or [])
                if isinstance(h, dict)
            ],
            "related_entries": list(entry.get("related_entries") or []),
        }
        record["line_spans"] = [
            {"line_start": s.get("line_start"), "line_end": s.get("line_end")}
            for s in (entry.get("line_spans") or [])
            if isinstance(s, dict)
        ]
        record["quote"] = entry.get("quote")
        if "observation_descriptors" in entry:
            record["observation_descriptors"] = [
                {"field": d.get("field"), "value": d.get("value")}
                for d in (entry.get("observation_descriptors") or [])
                if isinstance(d, dict)
            ]
        record["provenance"] = provenance
        record["passages"] = passages
        catalogs.append(record)
    catalogs.sort(key=lambda r: (str(r.get("entry_id")), str(r.get("work"))))
    return catalogs, errors


def _coverage_summary(
    entries: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    required_sz = required_sz_sections()
    sz_sections = (coverage.get("sz") or {}).get("sections") or []
    sz_entry = sum(1 for x in sz_sections if isinstance(x, dict) and "entry_id" in x)
    sz_non_entry = sum(
        1 for x in sz_sections if isinstance(x, dict) and x.get("classification") == "non_entry"
    )
    sz_reserved = sum(
        1 for x in sz_sections if isinstance(x, dict) and x.get("classification") == "reserved"
    )
    jy_cov = (coverage.get("jy") or {}).get("chapters") or []
    chapters = required_jy_chapters()
    total_jy_lines = sum(end - start + 1 for start, end in chapters.values())
    jy_entries = [e for e in entries if e.get("work") == "JY"]
    jy_chapter_count = len(chapters)
    covered_chapters = sum(
        1 for item in jy_cov
        if isinstance(item, dict) and item.get("section_id") in chapters and item.get("entries")
    )
    return {
        "sz": {
            "required_sections": len(required_sz),
            "entry_sections": sz_entry,
            "non_entry_sections": sz_non_entry,
            "reserved_sections": sz_reserved,
            "covered_sections": sz_entry + sz_non_entry + sz_reserved,
            "coverage_ratio": 1.0 if required_sz and (sz_entry + sz_non_entry + sz_reserved) == len(required_sz) else 0.0,
        },
        "jy": {
            "chapter_count": jy_chapter_count,
            "chapters_covered": covered_chapters,
            "entry_count": len(jy_entries),
            "line_count": total_jy_lines,
            "coverage_ratio": 1.0 if jy_chapter_count and covered_chapters == jy_chapter_count else 0.0,
        },
    }


def build_summary(
    catalog: list[dict[str, Any]],
    entries: list[dict[str, Any]],
    manifest: dict[str, Any],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    work_counts = Counter(str(e.get("work")) for e in catalog)
    domain_counts = Counter(str(e.get("domain")) for e in catalog)
    review_counts = Counter(str(e.get("review_status")) for e in catalog)
    modality_counts = Counter(str(e.get("modality")) for e in catalog)
    move_counts = Counter(
        str(move)
        for e in catalog
        for move in (e.get("reasoning_moves") or [])
        if isinstance(move, str)
    )
    return {
        "schema_version": manifest.get("schema_version"),
        "knowledge_version": manifest.get("knowledge_version"),
        "entry_count": len(catalog),
        "work_counts": {k: int(work_counts[k]) for k in sorted(work_counts)},
        "domain_counts": {k: int(domain_counts[k]) for k in sorted(domain_counts)},
        "review_status_counts": {k: int(review_counts[k]) for k in sorted(review_counts)},
        "modality_counts": {k: int(modality_counts[k]) for k in sorted(modality_counts)},
        "reasoning_move_counts": {k: int(move_counts[k]) for k in sorted(move_counts)},
        "related_link_count": sum(len(e.get("related_entries") or []) for e in catalog),
        "passage_count": sum(len(e.get("passages") or []) for e in catalog),
        "coverage": _coverage_summary(entries, coverage),
    }


def serialize_catalog(catalog: list[dict[str, Any]]) -> str:
    return "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        for record in catalog
    )


def serialize_summary(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _analyze_knowledge_data(
    manifest: dict[str, Any],
    entries: list[dict[str, Any]],
    coverage: dict[str, Any],
    *,
    check_generated: bool = False,
    directory: Path | str | None = None,
) -> tuple[list[str], list[dict[str, Any]] | None, dict[str, Any] | None]:
    if manifest.get("schema_version") != 1:
        return [f"manifest: schema_version must be 1, got {manifest.get('schema_version')!r}"], None, None
    if not isinstance(manifest.get("knowledge_version"), str) or not manifest.get("knowledge_version", "").strip():
        return ["manifest: knowledge_version must be non-empty"], None, None
    errors = validate_entries_shape(entries)
    if errors:
        return errors, None, None
    errors = validate_coverage(entries, coverage)
    if errors:
        return errors, None, None
    errors = validate_related_entries(entries)
    if errors:
        return errors, None, None
    catalog, errors = _build_entry_records(entries, manifest)
    if errors:
        return errors, None, None
    errors = validate_chart_facts(entries)
    if errors:
        return errors, None, None
    summary = build_summary(catalog, entries, manifest, coverage)
    if check_generated:
        root = _knowledge_root(directory)
        summary_path = root / str(manifest.get("summary") or "summary.json")
        if not summary_path.exists():
            errors.append(f"summary missing: {summary_path}")
        elif summary_path.read_text(encoding="utf-8") != serialize_summary(summary):
            errors.append("summary.json is out of date; run scripts.kb.entries build")
        if _is_default_knowledge_dir(directory):
            errors.extend(index_mod.validate_index(check_summary=False))
    if errors:
        return errors, None, None
    return [], catalog, summary


def validate_knowledge_data(
    manifest: dict[str, Any],
    entries: list[dict[str, Any]],
    coverage: dict[str, Any],
    *,
    check_generated: bool = False,
    directory: Path | str | None = None,
) -> list[str]:
    errors, _catalog, _summary = _analyze_knowledge_data(
        manifest,
        entries,
        coverage,
        check_generated=check_generated,
        directory=directory,
    )
    return errors


def validate_knowledge(
    directory: Path | str | None = None,
    *,
    check_generated: bool = True,
) -> list[str]:
    try:
        manifest, entries, coverage = load_curated(directory)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    return validate_knowledge_data(
        manifest,
        entries,
        coverage,
        check_generated=check_generated,
        directory=directory,
    )


def build_catalog(
    directory: Path | str | None = None,
    *,
    write: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest, entries, coverage = load_curated(directory)
    errors, catalog, summary = _analyze_knowledge_data(
        manifest, entries, coverage, check_generated=False
    )
    if errors or catalog is None or summary is None:
        raise KnowledgeEntryError(
            f"knowledge validation failed ({len(errors)} error(s)): " + "; ".join(errors[:5])
        )
    if write:
        root = _knowledge_root(directory)
        summary_path = root / str(manifest.get("summary") or "summary.json")
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(serialize_summary(summary), encoding="utf-8")
        if _is_default_knowledge_dir(directory):
            index_mod.build_index()
    return catalog, summary


def _is_default_knowledge_dir(directory: Path | str | None = None) -> bool:
    return directory is None or Path(directory).resolve() == KNOWLEDGE_DIR.resolve()


def _load_catalog(directory: Path | str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if _is_default_knowledge_dir(directory):
        try:
            catalog = index_mod.load_entries_catalog()
        except Exception as exc:  # noqa: BLE001
            raise KnowledgeEntryError(f"knowledge index unavailable: {exc}") from exc
        summary_path = KNOWLEDGE_DIR / str(
            (yaml.safe_load((KNOWLEDGE_DIR / "manifest.yaml").read_text(encoding="utf-8")) or {}).get("summary")
            or "summary.json"
        )
        if not summary_path.exists():
            raise KnowledgeEntryError(f"knowledge summary missing: {summary_path}")
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise KnowledgeEntryError(f"knowledge summary unreadable: {exc}") from exc
        return catalog, summary
    manifest, entries, coverage = load_curated(directory)
    errors, catalog, summary = _analyze_knowledge_data(
        manifest,
        entries,
        coverage,
        check_generated=True,
        directory=directory,
    )
    if errors or catalog is None or summary is None:
        raise KnowledgeEntryError(
            f"knowledge validation failed ({len(errors)} error(s)): " + "; ".join(errors[:5])
        )
    return catalog, summary


def _load_chart_file(path: str) -> dict[str, Any]:
    if path == "-":
        raw = sys.stdin.read()
    else:
        source = Path(path)
        if not source.exists():
            raise KnowledgeEntryError(f"Chart file not found: {path}")
        raw = source.read_text(encoding="utf-8")
    try:
        chart = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise KnowledgeEntryError(f"Invalid chart JSON: {exc}") from exc
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise KnowledgeEntryError("Invalid chart JSON: expected object with non-empty palaces list")
    return chart


def evaluate_entry_hints(
    entry: dict[str, Any],
    chart: dict[str, Any],
    *,
    chart_palace: str | None = None,
) -> dict[str, Any]:
    evidence: list[dict[str, Any]] = []
    statuses: list[str] = []
    subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
    subject_palaces = list(subjects.get("palaces") or [])
    for h in entry.get("chart_facts") or []:
        if not isinstance(h, dict):
            continue
        template = str(h.get("fact"))
        op = str(h.get("op"))
        expected = h.get("value")
        scope = h.get("scope", "natal") or "natal"
        palace_used: str | None = None
        if "{palace}" in template:
            if chart_palace:
                palace_used = chart_palace
            elif subject_palaces:
                palace_used = str(subject_palaces[0])
            else:
                status = "not_applicable"
                statuses.append(status)
                evidence.append({
                    "template_fact": template,
                    "fact": None,
                    "op": op,
                    "expected": expected,
                    "actual": None,
                    "scope": scope,
                    "palace": None,
                    "status": status,
                    "borrowed_from": [],
                    "reason": "palace_required",
                })
                continue
            fact = template.replace("{palace}", palace_used)
        else:
            fact = template
        try:
            result = resolve_fact(chart, fact, scope)
        except Exception as exc:  # noqa: BLE001
            status = "unknown"
            statuses.append(status)
            evidence.append({
                "template_fact": template,
                "fact": fact,
                "op": op,
                "expected": expected,
                "actual": None,
                "scope": scope,
                "palace": palace_used,
                "status": status,
                "borrowed_from": [],
                "reason": str(exc),
            })
            continue
        if not result.found:
            reason = result.reason or f"missing_fact: {fact}"
            status = "not_applicable" if str(reason).startswith("layer_not_available") else "unknown"
            statuses.append(status)
            evidence.append({
                "template_fact": template,
                "fact": fact,
                "op": op,
                "expected": expected,
                "actual": None,
                "scope": scope,
                "palace": palace_used,
                "status": status,
                "borrowed_from": list(result.borrowed_from),
                "reason": reason,
            })
            continue
        outcome = _apply_op(op, result.value, expected)
        status = "matched" if outcome is True else "unmatched" if outcome is False else "unknown"
        statuses.append(status)
        evidence.append({
            "template_fact": template,
            "fact": fact,
            "op": op,
            "expected": expected,
            "actual": result.value,
            "scope": scope,
            "palace": palace_used,
            "status": status,
            "borrowed_from": list(result.borrowed_from),
            "reason": None if outcome is not None else "unknown_op_result",
        })
    if "unmatched" in statuses:
        aggregate = "unmatched"
    elif "unknown" in statuses:
        aggregate = "unknown"
    elif "not_applicable" in statuses:
        aggregate = "not_applicable"
    else:
        aggregate = "matched"
    return {"hint_status": aggregate, "evidence": evidence}


def _related_summaries(
    entry: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rid in sorted(entry.get("related_entries") or []):
        target = by_id.get(rid)
        if target is None:
            continue
        out.append({
            "entry_id": target["entry_id"],
            "work": target["work"],
            "title": target["title"],
            "section_id": target["section_id"],
            "domain": target["domain"],
            "subjects": target["subjects"],
        })
    return out


def query_entries(
    *,
    directory: Path | str | None = None,
    work: str | None = None,
    section: str | None = None,
    domain: str | None = None,
    star: str | None = None,
    palace: str | None = None,
    include_related: bool = False,
    chart: dict[str, Any] | None = None,
    chart_palace: str | None = None,
) -> dict[str, Any]:
    if work is not None and work not in allowed_works():
        raise KnowledgeEntryError(f"Invalid --work filter: {work!r}")
    if domain is not None and domain not in ALLOWED_DOMAINS:
        raise KnowledgeEntryError(f"Invalid --domain filter: {domain!r}")
    if star is not None and star not in canonical_star_names():
        raise KnowledgeEntryError(f"Invalid --star filter: {star!r}")
    if palace is not None and palace not in CANONICAL_PALACES:
        raise KnowledgeEntryError(f"Invalid --palace filter: {palace!r}")
    if section is not None:
        valid_sections = {
            n.get("section_id") for w in load_section_works().values() for n in w.get("nodes", [])
        }
        if section not in valid_sections:
            raise KnowledgeEntryError(f"Invalid --section filter: {section!r}")
    if chart_palace is not None and chart_palace not in CANONICAL_PALACES:
        raise KnowledgeEntryError(f"Invalid --palace for chart expansion: {chart_palace!r}")
    catalog, _summary = _load_catalog(directory)
    by_id = {e["entry_id"]: e for e in catalog}
    selected: list[dict[str, Any]] = []
    for entry in catalog:
        if work is not None and entry["work"] != work:
            continue
        if section is not None and entry["section_id"] != section:
            continue
        if domain is not None and entry["domain"] != domain:
            continue
        if star is not None and star not in (entry["subjects"].get("stars") or []):
            continue
        if palace is not None:
            entry_palaces = entry["subjects"].get("palaces") or []
            # General star/galaxy entries (empty palace list) apply to every palace.
            if entry_palaces and palace not in entry_palaces:
                continue
        item = json.loads(json.dumps(entry, ensure_ascii=False))
        if include_related:
            item["related"] = _related_summaries(entry, by_id)
        if chart is not None:
            item["chart_match"] = evaluate_entry_hints(entry, chart, chart_palace=chart_palace)
        selected.append(item)
    selected.sort(key=lambda e: (str(e.get("entry_id")), str(e.get("work"))))
    query: dict[str, Any] = {}
    for key, value in (
        ("work", work),
        ("section", section),
        ("domain", domain),
        ("star", star),
        ("palace", palace),
        ("chart_supplied", chart is not None),
        ("include_related", include_related),
    ):
        if value is not None:
            query[key] = value
    if chart is not None and chart_palace is not None:
        query["chart_palace"] = chart_palace
    return {
        "query": query,
        "entry_count": len(selected),
        "entries": selected,
    }


def show_entry(entry_id: str, *, directory: Path | str | None = None) -> dict[str, Any]:
    catalog, _summary = _load_catalog(directory)
    for entry in catalog:
        if entry.get("entry_id") == entry_id:
            return entry
    raise KnowledgeEntryError(f"Knowledge entry not found: {entry_id}")


def _print_errors(prefix: str, errors: list[str]) -> None:
    print(f"{prefix}: {len(errors)} error(s)", file=sys.stderr)
    for err in errors:
        print(f"  - {err}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Structured main-corpus knowledge entries")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("build", "validate", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--knowledge-dir", default=None)

    q = sub.add_parser("query")
    q.add_argument("--knowledge-dir", default=None)
    q.add_argument("--work", default=None)
    q.add_argument("--section", default=None)
    q.add_argument("--domain", default=None)
    q.add_argument("--star", default=None)
    q.add_argument("--palace", default=None)
    q.add_argument("--include-related", action="store_true")
    q.add_argument("--chart-file", default=None)

    s = sub.add_parser("show")
    s.add_argument("entry_id")
    s.add_argument("--knowledge-dir", default=None)

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            _catalog, summary = build_catalog(args.knowledge_dir, write=True)
            print(
                "knowledge catalog built: "
                + json.dumps(summary, ensure_ascii=False, sort_keys=True)
            )
            return 0
        if args.command == "validate":
            errors = validate_knowledge(args.knowledge_dir)
            if errors:
                _print_errors("knowledge validation failed", errors)
                return 1
            print("knowledge valid")
            return 0
        if args.command == "summary":
            errors = validate_knowledge(args.knowledge_dir)
            if errors:
                raise KnowledgeEntryError("; ".join(errors[:5]))
            _catalog, summary = _load_catalog(args.knowledge_dir)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "show":
            entry = show_entry(args.entry_id, directory=args.knowledge_dir)
            print(json.dumps(entry, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "query":
            chart = _load_chart_file(args.chart_file) if args.chart_file is not None else None
            payload = query_entries(
                directory=args.knowledge_dir,
                work=args.work,
                section=args.section,
                domain=args.domain,
                star=args.star,
                palace=args.palace,
                include_related=args.include_related,
                chart=chart,
                chart_palace=args.palace,
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
