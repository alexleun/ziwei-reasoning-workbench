"""Deterministic review packet and hash-bound review-record validation."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from scripts.kb.common import ROOT, normalize_text

REVIEWS_DIR = ROOT / "docs/kb/reviews"
MANIFEST_PATH = REVIEWS_DIR / "manifest.yaml"
PACKET_PATH = REVIEWS_DIR / "packet.json"
SUMMARY_PATH = REVIEWS_DIR / "summary.json"
RULE_PACKET_PATH = REVIEWS_DIR / "rule-packet.json"
RULE_SUMMARY_PATH = REVIEWS_DIR / "rule-summary.json"
SEED_RULES_PATH = ROOT / "docs/kb/rules/inference/rules.yaml"
RECORDS_DIR = REVIEWS_DIR / "records"
ALLOWED_DECISIONS = {"approved", "rejected", "needs_review"}
ALLOWED_TARGET_KINDS = {"assertion", "rule", "clause", "entry"}
ALLOWED_REVIEWER_TYPES = {"agent", "human", "owner"}
ALLOWED_REVIEW_MODES = {"self", "independent_agent", "owner", "human_expert", "unspecified"}
REQUIRED_RECORD_KEYS = {
    "schema_version",
    "review_id",
    "reviewer",
    "reviewed_at",
    "decision",
    "targets",
    "notes",
    "checks",
}
OPTIONAL_RECORD_KEYS = {"reviewer_type", "review_mode", "review_provenance"}
ALLOWED_RECORD_KEYS = REQUIRED_RECORD_KEYS | OPTIONAL_RECORD_KEYS
CORE_ASSERTION_FIELDS = (
    "assertion_id",
    "entry_id",
    "claim_ids",
    "quote",
    "layer_scope",
    "conditions",
    "outcome",
    "modality",
    "observation_expectations",
)
CORE_RULE_FIELDS = (
    "rule_id",
    "description",
    "topic",
    "rule_kind",
    "layer_scope",
    "reasoning_moves",
    "modality",
    "condition",
    "conclusion",
    "source",
    "knowledge_refs",
)
CORE_ENTRY_FIELDS = (
    "entry_id",
    "work",
    "section_id",
    "domain",
    "title",
    "subjects",
    "modality",
    "reasoning_moves",
    "chart_facts",
    "related_entries",
    "line_spans",
    "quote",
    "observation_descriptors",
    "provenance",
    "passages",
)


class ReviewError(RuntimeError):
    """Raised for malformed review data or packet generation failures."""


def canonical_hash(obj: Any) -> str:
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def assertion_core(assertion: dict[str, Any]) -> dict[str, Any]:
    core: dict[str, Any] = {}
    for key in CORE_ASSERTION_FIELDS:
        if key in assertion:
            core[key] = copy.deepcopy(assertion[key])
    core.setdefault("layer_scope", assertion.get("layer_scope"))
    return core


def assertion_content_hash(assertion: dict[str, Any]) -> str:
    return canonical_hash(assertion_core(assertion))


def rule_core(rule: dict[str, Any]) -> dict[str, Any]:
    core: dict[str, Any] = {}
    for key in CORE_RULE_FIELDS:
        if key in rule:
            core[key] = copy.deepcopy(rule[key])
    return core


def rule_content_hash(rule: dict[str, Any]) -> str:
    return canonical_hash(rule_core(rule))


def entry_core(entry: dict[str, Any]) -> dict[str, Any]:
    core: dict[str, Any] = {}
    for key in CORE_ENTRY_FIELDS:
        if key in entry:
            core[key] = copy.deepcopy(entry[key])
    return core


def entry_content_hash(entry: dict[str, Any]) -> str:
    return canonical_hash(entry_core(entry))


def load_seed_rules(path: Path | str | None = None) -> list[dict[str, Any]]:
    source = Path(path) if path is not None else SEED_RULES_PATH
    if not source.exists():
        raise ReviewError(f"Seed rules not found: {source}")
    doc = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    rules = doc.get("rules") if isinstance(doc, dict) else None
    if not isinstance(rules, list):
        raise ReviewError("Seed rules file must contain a rules list")
    out = [rule for rule in rules if isinstance(rule, dict) and rule.get("rule_id")]
    return sorted(out, key=lambda rule: str(rule["rule_id"]))


def _reviews_root(directory: Path | str | None = None) -> Path:
    return Path(directory) if directory is not None else REVIEWS_DIR


def load_manifest(directory: Path | str | None = None) -> dict[str, Any]:
    root = _reviews_root(directory)
    path = root / "manifest.yaml"
    if not path.exists():
        raise ReviewError(f"Review manifest not found: {path}")
    manifest = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(manifest, dict):
        raise ReviewError("review manifest must be a mapping")
    return manifest


def load_review_records(directory: Path | str | None = None) -> list[dict[str, Any]]:
    root = _reviews_root(directory)
    manifest = load_manifest(root)
    records_dir = root / str(manifest.get("records_dir") or "records")
    if not records_dir.exists():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(records_dir.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(doc, dict) and isinstance(doc.get("records"), list):
            for item in doc["records"]:
                if isinstance(item, dict):
                    item = dict(item)
                    item.setdefault("_file", str(path))
                    records.append(item)
        elif isinstance(doc, dict):
            doc = dict(doc)
            doc.setdefault("_file", str(path))
            records.append(doc)
    return records


def validate_record_format(record: Any, idx: int = 0) -> list[str]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["review record must be a mapping"]
    rid = str(record.get("review_id") or f"records[{idx}]")
    extra = sorted(set(record) - ALLOWED_RECORD_KEYS - {"_file"})
    if extra:
        errors.append(f"{rid}: unknown keys {extra}")
    for key in sorted(REQUIRED_RECORD_KEYS):
        if key not in record:
            errors.append(f"{rid}: missing required field {key}")
    if record.get("schema_version") != 1:
        errors.append(f"{rid}: schema_version must be 1")
    if not isinstance(record.get("review_id"), str) or not record.get("review_id", "").strip():
        errors.append(f"{rid}: review_id must be non-empty string")
    if not isinstance(record.get("reviewer"), str) or not record.get("reviewer", "").strip():
        errors.append(f"{rid}: reviewer must be non-empty string")
    reviewed_at = record.get("reviewed_at")
    if not isinstance(reviewed_at, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", reviewed_at):
        errors.append(f"{rid}: reviewed_at must be YYYY-MM-DD string")
    if record.get("decision") not in ALLOWED_DECISIONS:
        errors.append(f"{rid}: invalid decision {record.get('decision')!r}")
    if "reviewer_type" in record and record.get("reviewer_type") not in ALLOWED_REVIEWER_TYPES:
        errors.append(f"{rid}: invalid reviewer_type {record.get('reviewer_type')!r}")
    if "review_mode" in record:
        mode = record.get("review_mode")
        if not isinstance(mode, str) or mode not in ALLOWED_REVIEW_MODES:
            errors.append(f"{rid}: invalid review_mode {mode!r}")
        elif mode == "human_expert":
            prov = record.get("review_provenance")
            if not (
                (isinstance(prov, str) and prov.strip())
                or (isinstance(prov, dict) and bool(prov))
            ):
                errors.append(f"{rid}: review_mode=human_expert requires explicit review_provenance")
    if "review_provenance" in record:
        prov = record.get("review_provenance")
        if not (
            (isinstance(prov, str) and prov.strip())
            or (isinstance(prov, dict) and bool(prov))
        ):
            errors.append(f"{rid}: review_provenance must be non-empty string or object")
    if not isinstance(record.get("notes"), str) or not record.get("notes", "").strip():
        errors.append(f"{rid}: notes must be non-empty string")
    checks = record.get("checks")
    if not isinstance(checks, list) or not checks or any(not isinstance(c, str) or not c.strip() for c in checks):
        errors.append(f"{rid}: checks must be non-empty list of strings")
    targets = record.get("targets")
    if not isinstance(targets, list) or not targets:
        errors.append(f"{rid}: targets must be non-empty list")
        return errors
    seen: set[tuple[str, str]] = set()
    has_clause_target = any(
        isinstance(target, dict) and target.get("kind") == "clause"
        for target in targets
    )
    if has_clause_target and record.get("reviewer_type") not in ALLOWED_REVIEWER_TYPES:
        errors.append(
            f"{rid}: clause review records require reviewer_type in {sorted(ALLOWED_REVIEWER_TYPES)}"
        )
    for tidx, target in enumerate(targets):
        label = f"{rid}: targets[{tidx}]"
        if not isinstance(target, dict):
            errors.append(f"{label}: must be mapping")
            continue
        extra_t = sorted(set(target) - {"kind", "id", "content_hash"})
        if extra_t:
            errors.append(f"{label}: unknown keys {extra_t}")
        kind = target.get("kind")
        id_ = target.get("id")
        ch = target.get("content_hash")
        if kind not in ALLOWED_TARGET_KINDS:
            errors.append(f"{label}: invalid kind {kind!r}")
        if not isinstance(id_, str) or not id_.strip():
            errors.append(f"{label}: id must be non-empty string")
        if not isinstance(ch, str) or not re.fullmatch(r"[0-9a-f]{64}", ch or ""):
            errors.append(f"{label}: content_hash must be 64-char sha256 hex")
        if isinstance(kind, str) and isinstance(id_, str):
            key = (kind, id_)
            if key in seen:
                errors.append(f"{rid}: duplicate target {key}")
            seen.add(key)
    return errors


def _is_default_reviews_dir(directory: Path | str | None = None) -> bool:
    return directory is None or Path(directory).resolve() == REVIEWS_DIR.resolve()


def target_hash_index() -> dict[tuple[str, str], str]:
    from scripts.kb import clauses as clauses_mod
    from scripts.kb import index as index_mod

    assertions = index_mod.load_assertions_catalog()
    rules = index_mod.load_rules_catalog()
    entries = index_mod.load_entries_catalog()
    index: dict[tuple[str, str], str] = {}
    for assertion in assertions:
        if isinstance(assertion, dict) and assertion.get("assertion_id"):
            index[("assertion", str(assertion["assertion_id"]))] = assertion_content_hash(assertion)
    for rule in rules:
        if isinstance(rule, dict) and rule.get("rule_id"):
            index[("rule", str(rule["rule_id"]))] = rule_content_hash(rule)
    for entry in entries:
        if isinstance(entry, dict) and entry.get("entry_id"):
            index[("entry", str(entry["entry_id"]))] = entry_content_hash(entry)
    try:
        clause_records = index_mod.load_clauses_catalog()
    except Exception:  # noqa: BLE001
        try:
            clause_records = clauses_mod.load_clauses()
        except Exception:  # noqa: BLE001
            clause_records = []
    for clause in clause_records:
        if isinstance(clause, dict) and clause.get("clause_id"):
            index[("clause", str(clause["clause_id"]))] = clauses_mod.clause_content_hash(clause)
    return index


def validate_review_records(
    records: list[dict[str, Any]],
    *,
    index: dict[tuple[str, str], str] | None = None,
) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    superseded_approved_keys: set[tuple[str, str]] = set()
    if index is not None:
        for record in records:
            if not isinstance(record, dict) or record.get("decision") != "approved":
                continue
            for target in record.get("targets") or []:
                if not isinstance(target, dict):
                    continue
                key = (str(target.get("kind")), str(target.get("id")))
                if key in index and index[key] == target.get("content_hash"):
                    superseded_approved_keys.add(key)
    for idx, record in enumerate(records):
        errs = validate_record_format(record, idx)
        errors.extend(errs)
        if not isinstance(record, dict):
            continue
        rid = str(record.get("review_id") or f"records[{idx}]")
        if rid in seen_ids:
            errors.append(f"{rid}: duplicate review_id")
        seen_ids.add(rid)
        if index is not None:
            for target in record.get("targets") or []:
                if not isinstance(target, dict):
                    continue
                key = (str(target.get("kind")), str(target.get("id")))
                if key not in index:
                    errors.append(f"{rid}: target not found: {key[0]}/{key[1]}")
                elif index[key] != target.get("content_hash"):
                    if record.get("decision") == "rejected":
                        # Historical rejected records intentionally retain the hash they reviewed.
                        continue
                    if record.get("decision") == "approved" and key in superseded_approved_keys:
                        # Historical approved record superseded by a newer approved current-hash record.
                        continue
                    errors.append(
                        f"{rid}: content_hash mismatch for {key[0]}/{key[1]}"
                    )
    return errors


def build_review_lookup(
    records: list[dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    lookup: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        for target in rec.get("targets") or []:
            if not isinstance(target, dict):
                continue
            key = (str(target.get("kind")), str(target.get("id")))
            lookup.setdefault(key, []).append({
                "review_id": rec.get("review_id"),
                "decision": rec.get("decision"),
                "content_hash": target.get("content_hash"),
                "reviewer": rec.get("reviewer"),
                "reviewer_type": rec.get("reviewer_type"),
                "review_mode": rec.get("review_mode"),
                "review_provenance": rec.get("review_provenance"),
            })
    return lookup


def validate_reviewed_item(
    kind: str,
    item: dict[str, Any],
    *,
    review_records: list[dict[str, Any]] | None = None,
    review_lookup: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
) -> list[str]:
    if kind not in ALLOWED_TARGET_KINDS:
        return [f"invalid reviewed target kind {kind!r}"]
    if kind == "assertion":
        item_id = item.get("assertion_id")
        content_hash = assertion_content_hash(item)
    elif kind == "rule":
        item_id = item.get("rule_id")
        content_hash = rule_content_hash(item)
    elif kind == "entry":
        item_id = item.get("entry_id")
        content_hash = entry_content_hash(item)
    else:
        from scripts.kb import clauses as clauses_mod

        item_id = item.get("clause_id")
        content_hash = clauses_mod.clause_content_hash(item)
    if review_lookup is None:
        try:
            records = review_records if review_records is not None else load_review_records()
        except Exception as exc:  # noqa: BLE001
            return [f"cannot load review records for {item_id}: {exc}"]
        review_lookup = build_review_lookup(records)
    errors: list[str] = []
    for entry in review_lookup.get((kind, str(item_id)), []):
        rid = entry.get("review_id")
        if entry.get("decision") == "approved":
            if entry.get("content_hash") != content_hash:
                errors.append(f"{item_id}: review {rid} content_hash mismatch")
            elif not isinstance(entry.get("reviewer"), str) or not entry.get("reviewer", "").strip():
                errors.append(f"{item_id}: review {rid} missing reviewer")
            elif kind == "clause" and entry.get("reviewer_type") not in {"human", "owner"}:
                errors.append(
                    f"{item_id}: review {rid} reviewer_type must be human or owner to mark a clause reviewed"
                )
            else:
                return []
        else:
            decision = entry.get("decision")
            if entry.get("content_hash") != content_hash:
                errors.append(
                    f"{item_id}: review {rid} is {decision} and has stale content_hash mismatch"
                )
            else:
                errors.append(f"{item_id}: review {rid} is not approved")
    if not errors:
        errors.append(f"{item_id}: reviewed status requires an approved review record with matching content_hash")
    return errors


def _linked_rules_by_assertion() -> dict[str, list[str]]:
    from scripts.kb import index as index_mod

    out: dict[str, list[str]] = {}
    for rule in index_mod.load_rules_catalog():
        if not isinstance(rule, dict):
            continue
        for ref in rule.get("knowledge_refs") or []:
            if isinstance(ref, dict) and ref.get("assertion_id"):
                out.setdefault(str(ref["assertion_id"]), []).append(str(rule["rule_id"]))
    return out



def load_remediation_notes(directory: Path | str | None = None) -> dict[str, Any]:
    root = _reviews_root(directory)
    path = root / "remediation-notes.yaml"
    if not path.exists():
        raise ReviewError(f"Remediation notes not found: {path}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ReviewError("remediation-notes.yaml must be a mapping")
    return doc


def validate_remediation_notes(
    directory: Path | str | None = None,
    *,
    records: list[dict[str, Any]] | None = None,
    index: dict[tuple[str, str], str] | None = None,
    packet: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    try:
        doc = load_remediation_notes(directory)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    items = doc.get("items")
    if not isinstance(items, list):
        return ["remediation-notes: items must be a list"]
    if doc.get("target_count") != 30 or len(items) != 30:
        errors.append(
            f"remediation-notes: requires 30 targets, target_count={doc.get('target_count')!r} items={len(items)}"
        )
    recs = records if records is not None else load_review_records(directory)
    old_targets: dict[tuple[str, str, str], str] = {}
    for rec in recs:
        if not isinstance(rec, dict):
            continue
        for target in rec.get("targets") or []:
            if isinstance(target, dict):
                old_targets[(str(rec.get("review_id")), str(target.get("kind")), str(target.get("id")))] = str(target.get("content_hash"))
    expected_ids: set[str] = set()
    if packet is not None:
        expected_ids = {str(t.get("id")) for t in packet.get("targets") or [] if isinstance(t, dict)}
    seen: set[str] = set()
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"remediation-notes: items[{idx}] must be a mapping")
            continue
        aid = str(item.get("assertion_id") or "")
        label = aid or f"items[{idx}]"
        if not aid:
            errors.append(f"{label}: missing assertion_id")
            continue
        if aid in seen:
            errors.append(f"{label}: duplicate assertion_id")
        seen.add(aid)
        if expected_ids and aid not in expected_ids:
            errors.append(f"{label}: not a current review packet target")
        if item.get("status") != "ready_for_review":
            errors.append(f"{label}: status must be ready_for_review")
        if not str(item.get("old_reason_summary") or "").strip():
            errors.append(f"{label}: old_reason_summary must be non-empty")
        old_rid = str(item.get("old_review_id") or "")
        old_hash = str(item.get("old_content_hash") or "")
        recorded = old_targets.get((old_rid, "assertion", aid))
        if recorded is not None and recorded != old_hash:
            errors.append(f"{label}: old_content_hash does not match review record {old_rid}")
        if not old_hash or not str(item.get("new_content_hash") or ""):
            errors.append(f"{label}: old_content_hash and new_content_hash are required")
        if index is not None:
            expected = index.get(("assertion", aid))
            if expected is None:
                errors.append(f"{label}: assertion not found in index")
            elif item.get("new_content_hash") != expected:
                errors.append(f"{label}: new_content_hash does not match current assertion content hash")
    if expected_ids and seen != expected_ids:
        errors.append(f"remediation-notes: missing packet targets {sorted(expected_ids - seen)}")
    return errors

def build_review_packet(
    directory: Path | str | None = None,
    *,
    write: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    from scripts.kb import index as index_mod

    if write and _is_default_reviews_dir(directory):
        index_mod.build_index()
    assertions = index_mod.load_assertions_catalog()
    linked = _linked_rules_by_assertion()
    by_id = {str(a["assertion_id"]): a for a in assertions if isinstance(a, dict) and a.get("assertion_id")}
    core_ids = sorted(aid for aid in by_id if aid.startswith("AS-CORE-"))
    non_core_ids = sorted(aid for aid in by_id if not aid.startswith(("AS-CORE-", "AS-FULL-")))
    selected_ids = core_ids + non_core_ids[: max(0, 30 - len(core_ids))]
    targets: list[dict[str, Any]] = []
    for aid in selected_ids:
        assertion = by_id[aid]
        assertion_view = assertion_core(assertion)
        evidence = {
            "quote_length_normalized": len(normalize_text(str(assertion.get("quote") or ""))),
            "predicate_count": len(assertion.get("conditions", {}).get("all", []))
            if isinstance(assertion.get("conditions"), dict) and isinstance(assertion.get("conditions", {}).get("all"), list)
            else 0,
            "multi_factor": False,
            "sihua": False,
            "brightness_or_auxiliary": False,
            "raw_relation": False,
        }
        from scripts.kb.assertions import collect_predicates, AUX_MODIFIER_STARS

        preds = collect_predicates(assertion.get("conditions"))
        evidence["predicate_count"] = len(preds)
        evidence["multi_factor"] = len(preds) >= 2
        evidence["sihua"] = any(str(p.get("fact", "")).startswith("sihua.") for p in preds if isinstance(p, dict))
        evidence["brightness_or_auxiliary"] = any(
            isinstance(p, dict)
            and (
                ".brightness." in str(p.get("fact", ""))
                or (isinstance(p.get("value"), str) and p.get("value") in AUX_MODIFIER_STARS)
            )
            for p in preds
        )
        evidence["raw_relation"] = any(
            isinstance(p, dict)
            and ("relation_stars" in str(p.get("fact", "")) or "relation_main_stars" in str(p.get("fact", "")))
            for p in preds
        )
        targets.append({
            "kind": "assertion",
            "id": aid,
            "entry_id": assertion.get("entry_id"),
            "content_hash": assertion_content_hash(assertion),
            "assertion": assertion_view,
            "quality_evidence": evidence,
            "linked_rule_ids": sorted(linked.get(aid, [])),
            "checklist": [
                "quote 為正文 claim 且可對回原文",
                "outcome 為 curated 摘要而非照抄 quote",
                "conditions 與 quote 的宮位／星曜／限定語一致",
                "predicate 型別正確且 fact path 可解析",
                "modality／layer_scope／provenance 完整",
            ],
            "review_status": assertion.get("review_status", "draft"),
        })
    packet = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "targets": targets,
    }
    if _is_default_reviews_dir(directory):
        records = index_mod.load_review_records_catalog()
    else:
        records = load_review_records(directory)
    target_hashes = {str(t["id"]): str(t["content_hash"]) for t in targets}
    relevant_records = [
        rec for rec in records
        if isinstance(rec, dict)
        and any(
            isinstance(target, dict) and target.get("kind") == "assertion"
            for target in (rec.get("targets") or [])
        )
    ]
    approved_targets: set[str] = set()
    rejected_targets: set[str] = set()
    for rec in relevant_records:
        for target in rec.get("targets") or []:
            if not isinstance(target, dict) or target.get("kind") != "assertion":
                continue
            tid = str(target.get("id"))
            if tid not in target_hashes or str(target.get("content_hash")) != target_hashes[tid]:
                continue
            if rec.get("decision") == "approved":
                approved_targets.add(tid)
            elif rec.get("decision") == "rejected":
                rejected_targets.add(tid)
    status_counts = Counter(str(t.get("review_status") or "draft") for t in targets)
    summary = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "core_target_count": sum(1 for t in targets if t["id"].startswith("AS-CORE-")),
        "linked_rule_count": sum(len(t["linked_rule_ids"]) for t in targets),
        "record_count": len(relevant_records),
        "approved_record_count": sum(1 for r in relevant_records if r.get("decision") == "approved"),
        "rejected_record_count": sum(1 for r in relevant_records if r.get("decision") == "rejected"),
        "approved_target_count": len(approved_targets),
        "rejected_target_count": len(rejected_targets),
        "pending_target_count": len(target_hashes) - len(approved_targets | rejected_targets),
        "reviewed_target_count": sum(1 for t in targets if t.get("review_status") == "reviewed"),
        "review_status_counts": {k: int(status_counts[k]) for k in sorted(status_counts)},
        "packet_hash": canonical_hash(packet),
    }
    if write:
        root = _reviews_root(directory)
        packet_path = root / "packet.json"
        summary_path = root / "summary.json"
        packet_path.parent.mkdir(parents=True, exist_ok=True)
        packet_path.write_text(json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return packet, summary

def build_rule_review_packet(
    directory: Path | str | None = None,
    *,
    write: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    from scripts.kb import index as index_mod

    if write and _is_default_reviews_dir(directory):
        index_mod.build_index()
    seed_rules = load_seed_rules()
    targets: list[dict[str, Any]] = []
    for rule in seed_rules:
        rid = str(rule["rule_id"])
        source_count = len(rule.get("source") or []) if isinstance(rule.get("source"), list) else 0
        targets.append({
            "kind": "rule",
            "id": rid,
            "content_hash": rule_content_hash(rule),
            "rule": rule_core(rule),
            "quality_evidence": {
                "source_count": source_count,
                "has_knowledge_refs": bool(rule.get("knowledge_refs")),
                "rule_kind": str(rule.get("rule_kind") or "inference"),
            },
            "checklist": [
                "source quote 與行號／頁碼可對回原文",
                "condition executable semantics 與原文一致",
                "conclusion.summary 忠實原文、無過度概括",
                "layer_scope／modality／rule_kind／reasoning_moves 完整",
                "knowledge_refs 如存在則對應正確 assertion／entry",
            ],
            "review_status": rule.get("review_status", "draft"),
        })
    packet = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "targets": targets,
    }
    if _is_default_reviews_dir(directory):
        records = index_mod.load_review_records_catalog()
    else:
        records = load_review_records(directory)
    target_hashes = {str(t["id"]): str(t["content_hash"]) for t in targets}
    relevant_records = [
        rec for rec in records
        if isinstance(rec, dict)
        and any(
            isinstance(target, dict) and target.get("kind") == "rule"
            for target in (rec.get("targets") or [])
        )
    ]
    approved_targets: set[str] = set()
    rejected_targets: set[str] = set()
    for rec in relevant_records:
        for target in rec.get("targets") or []:
            if not isinstance(target, dict) or target.get("kind") != "rule":
                continue
            tid = str(target.get("id"))
            if tid not in target_hashes or str(target.get("content_hash")) != target_hashes[tid]:
                continue
            if rec.get("decision") == "approved":
                approved_targets.add(tid)
            elif rec.get("decision") == "rejected":
                rejected_targets.add(tid)
    status_counts = Counter(str(t.get("review_status") or "draft") for t in targets)
    summary = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "procedure_target_count": sum(1 for t in targets if (t.get("rule") or {}).get("rule_kind") == "procedure"),
        "inference_target_count": sum(1 for t in targets if (t.get("rule") or {}).get("rule_kind") != "procedure"),
        "record_count": len(relevant_records),
        "approved_record_count": sum(1 for r in relevant_records if r.get("decision") == "approved"),
        "rejected_record_count": sum(1 for r in relevant_records if r.get("decision") == "rejected"),
        "approved_target_count": len(approved_targets),
        "rejected_target_count": len(rejected_targets),
        "pending_target_count": len(target_hashes) - len(approved_targets | rejected_targets),
        "reviewed_target_count": sum(1 for t in targets if t.get("review_status") == "reviewed"),
        "review_status_counts": {k: int(status_counts[k]) for k in sorted(status_counts)},
        "packet_hash": canonical_hash(packet),
    }
    if write:
        root = _reviews_root(directory)
        manifest = load_manifest(root)
        packet_path = root / str(manifest.get("rule_packet") or RULE_PACKET_PATH.name)
        summary_path = root / str(manifest.get("rule_summary") or RULE_SUMMARY_PATH.name)
        packet_path.parent.mkdir(parents=True, exist_ok=True)
        packet_path.write_text(json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return packet, summary


def validate_reviews(
    directory: Path | str | None = None,
    *,
    check_generated: bool = True,
    load_index: bool = True,
) -> list[str]:
    from scripts.kb import index as index_mod

    formal = _is_default_reviews_dir(directory)
    errors: list[str] = []
    if load_index and formal:
        idx_errors = index_mod.validate_index()
        errors.extend(idx_errors)
        if idx_errors:
            return errors
    try:
        manifest = load_manifest(directory)
        records = load_review_records(directory)
        review_lookup = build_review_lookup(records)
    except Exception as exc:  # noqa: BLE001
        return [str(exc)]
    if manifest.get("schema_version") != 1:
        return ["review manifest: schema_version must be 1"]
    if load_index and formal:
        try:
            db_records = index_mod.load_review_records_catalog()

            def _canonical_record_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
                out = []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    clean = {k: v for k, v in item.items() if k != "_file"}
                    clean["targets"] = sorted(
                        clean.get("targets") or [],
                        key=lambda t: (str(t.get("kind")), str(t.get("id")), str(t.get("content_hash")))
                        if isinstance(t, dict) else ("", "", ""),
                    )
                    out.append(clean)
                return sorted(out, key=lambda r: str(r.get("review_id")))

            if _canonical_record_list(db_records) != _canonical_record_list(records):
                errors.append("review records YAML out of sync with SQLite index review tables; run scripts.kb.index build")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"cannot verify review YAML against SQLite index: {exc}")
    index = target_hash_index() if load_index else None
    errors.extend(validate_review_records(records, index=index))
    if errors:
        return errors
    packet = None
    summary = None
    root = _reviews_root(directory)
    legacy_packet = bool(manifest.get("packet") or manifest.get("rule_packet"))
    if legacy_packet:
        packet, summary = build_review_packet(directory, write=False)
        if (packet.get("target_count") or 0) < 30:
            errors.append(f"review packet: requires at least 30 targets, got {packet.get('target_count')}")
        errors.extend(
            validate_remediation_notes(directory, records=records, index=index, packet=packet)
        )
        packet_path = root / str(manifest.get("packet") or "packet.json")
        summary_path = root / str(manifest.get("summary") or "summary.json")
        if check_generated:
            if not packet_path.exists():
                errors.append(f"review packet missing: {packet_path}")
            elif packet_path.read_text(encoding="utf-8") != json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n":
                errors.append("review packet.json is out of date; run scripts.kb.review packet")
            if not summary_path.exists():
                errors.append(f"review summary missing: {summary_path}")
            elif summary_path.read_text(encoding="utf-8") != json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n":
                errors.append("review summary.json is out of date; run scripts.kb.review packet")
        rule_packet, rule_summary = build_rule_review_packet(directory, write=False)
        if rule_packet.get("target_count") != 27:
            errors.append(
                f"rule review packet: requires all 27 seed rules, got {rule_packet.get('target_count')}"
            )
        if check_generated:
            rule_packet_path = root / str(manifest.get("rule_packet") or RULE_PACKET_PATH.name)
            rule_summary_path = root / str(manifest.get("rule_summary") or RULE_SUMMARY_PATH.name)
            if not rule_packet_path.exists():
                errors.append(f"rule review packet missing: {rule_packet_path}")
            elif rule_packet_path.read_text(encoding="utf-8") != json.dumps(rule_packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n":
                errors.append("rule-packet.json is out of date; run scripts.kb.review rule-packet")
            if not rule_summary_path.exists():
                errors.append(f"rule review summary missing: {rule_summary_path}")
            elif rule_summary_path.read_text(encoding="utf-8") != json.dumps(rule_summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n":
                errors.append("rule-summary.json is out of date; run scripts.kb.review rule-packet")
    if load_index:
        assertions = index_mod.load_assertions_catalog()
    else:
        from scripts.kb.assertions import load_curated_assertions

        _am, assertions = load_curated_assertions()
    for assertion in assertions:
        if isinstance(assertion, dict) and assertion.get("review_status") == "reviewed":
            errors.extend(
                validate_reviewed_item("assertion", assertion, review_records=records, review_lookup=review_lookup)
            )
    rules = index_mod.load_rules_catalog() if load_index else load_seed_rules()
    for rule in rules:
        if isinstance(rule, dict) and rule.get("review_status") == "reviewed":
            errors.extend(
                validate_reviewed_item("rule", rule, review_records=records, review_lookup=review_lookup)
            )
    try:
        from scripts.kb import clauses as clauses_mod

        clause_items = (
            index_mod.load_clauses_catalog() if load_index else clauses_mod.load_clauses()
        )
    except Exception:  # noqa: BLE001
        clause_items = []
    for clause in clause_items:
        if isinstance(clause, dict) and clause.get("review_status") == "reviewed":
            errors.extend(
                validate_reviewed_item("clause", clause, review_records=records, review_lookup=review_lookup)
            )
    try:
        entry_items = index_mod.load_entries_catalog() if load_index else []
    except Exception:  # noqa: BLE001
        entry_items = []
    for entry in entry_items:
        if isinstance(entry, dict) and entry.get("review_status") == "reviewed":
            errors.extend(
                validate_reviewed_item("entry", entry, review_records=records, review_lookup=review_lookup)
            )
    if formal and load_index and legacy_packet and summary is not None:
        if summary.get("approved_target_count", 0) < 20:
            errors.append(
                f"reviews: formal corpus requires at least 20/30 approved targets, got {summary.get('approved_target_count', 0)}"
            )
        if summary.get("reviewed_target_count", 0) < 20:
            errors.append(
                f"reviews: formal corpus requires at least 20/30 reviewed assertions, got {summary.get('reviewed_target_count', 0)}"
            )
    return errors

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review packet and hash-bound review records")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("packet", "validate", "summary", "rule-packet", "rule-summary"):
        p = sub.add_parser(name)
        p.add_argument("--reviews-dir", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "packet":
            _packet, summary = build_review_packet(args.reviews_dir, write=True)
            print("review packet built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "rule-packet":
            _packet, summary = build_rule_review_packet(args.reviews_dir, write=True)
            print("rule review packet built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "validate":
            errors = validate_reviews(args.reviews_dir)
            if errors:
                print(f"reviews invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("reviews valid")
            return 0
        if args.command == "summary":
            errors = validate_reviews(args.reviews_dir)
            if errors:
                raise ReviewError("; ".join(errors[:5]))
            _packet, summary = build_review_packet(args.reviews_dir, write=False)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "rule-summary":
            errors = validate_reviews(args.reviews_dir)
            if errors:
                raise ReviewError("; ".join(errors[:5]))
            _packet, summary = build_rule_review_packet(args.reviews_dir, write=False)
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
