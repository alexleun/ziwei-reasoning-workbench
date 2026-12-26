"""Deterministic review queue, append-only review decisions and coverage summary.

This module never fabricates rules or rewrites curated sources, raw claims or
session transcripts. Review records are hash-bound and use an explicit owner
review mode; AI/model review is never promoted to human-expert validation.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from scripts.kb import agent_tools, clauses as clauses_mod, index as index_mod, provenance as prov, review
from scripts.kb.common import ROOT

REVIEWS_DIR = ROOT / "docs/kb/reviews"
SESSION_DECISION_LOG = ROOT / "var/reviews/session_premise_decisions.jsonl"
KIND_ORDER = ("assertion", "rule", "entry", "clause", "session_premise", "temporal_gap")
ALLOWED_KINDS = set(KIND_ORDER)
REVIEW_MODES = ("self", "independent_agent", "owner", "human_expert", "unspecified")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_LIMIT = 20
MAX_LIMIT = 200


class ReviewWorkflowError(RuntimeError):
    """Deterministic user-facing review workflow error."""


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(prov.canonical_json(obj).encode("utf-8")).hexdigest()


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._:-]+", "_", value)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _today() -> str:
    return date.today().isoformat()


def classify_review_mode(record: dict[str, Any]) -> str:
    raw = record.get("review_mode")
    if isinstance(raw, str) and raw.strip():
        mode = raw.strip().lower()
        if mode in REVIEW_MODES:
            return mode
    reviewer = str(record.get("reviewer") or "").strip().lower()
    if "owner" in reviewer:
        return "owner"
    if "subagent" in reviewer or "independent" in reviewer or "parallel" in reviewer:
        return "independent_agent"
    if "current-model" in reviewer or "model" in reviewer or reviewer.startswith("ai"):
        return "self"
    return "unspecified"


def _validate_common_fields(
    *,
    decision: str,
    reviewer: str,
    reviewed_at: str | None,
    notes: str,
    checks: list[str],
    review_mode: str,
    review_provenance: Any,
) -> tuple[str, list[str], dict[str, Any]]:
    if decision not in {"approved", "rejected", "needs_review"}:
        raise ReviewWorkflowError(
            f"decision must be one of approved/rejected/needs_review, got {decision!r}"
        )
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ReviewWorkflowError("reviewer must be a non-empty string")
    reviewed = reviewed_at or _today()
    if not isinstance(reviewed, str) or not DATE_RE.match(reviewed):
        raise ReviewWorkflowError("reviewed_at must be YYYY-MM-DD")
    if not isinstance(notes, str) or not notes.strip():
        raise ReviewWorkflowError("notes must be a non-empty string")
    if isinstance(checks, str):
        checks = [checks]
    if not isinstance(checks, list) or not checks or any(
        not isinstance(c, str) or not c.strip() for c in checks
    ):
        raise ReviewWorkflowError("checks must be a non-empty list of non-empty strings")
    checks_norm = [c.strip() for c in checks]
    if review_mode != "owner":
        raise ReviewWorkflowError(
            "review workflow only records explicit review_mode=owner decisions; "
            "it never promotes review to human_expert"
        )
    if review_provenance is None:
        review_provenance = {"actor_type": "owner", "surface": "cli"}
    if isinstance(review_provenance, str):
        if not review_provenance.strip():
            raise ReviewWorkflowError("review_provenance must be non-empty")
        prov_norm: Any = review_provenance.strip()
    elif isinstance(review_provenance, dict) and review_provenance:
        prov_norm = copy.deepcopy(review_provenance)
    else:
        raise ReviewWorkflowError("review_provenance must be a non-empty object or string")
    return reviewed, checks_norm, prov_norm


def _knowledge_context() -> dict[str, Any]:
    try:
        return agent_tools._knowledge_context()
    except Exception as exc:  # noqa: BLE001
        raise ReviewWorkflowError(f"knowledge context unavailable: {exc}") from exc


def _reviews_root(reviews_dir: Path | str | None) -> Path:
    return Path(reviews_dir) if reviews_dir is not None else REVIEWS_DIR


def _review_records(review_records: list[dict[str, Any]] | None, reviews_dir: Path | str | None) -> list[dict[str, Any]]:
    if review_records is not None:
        return list(review_records)
    return review.load_review_records(reviews_dir)


def _records_dir(reviews_dir: Path | str | None) -> Path:
    root = _reviews_root(reviews_dir)
    manifest = review.load_manifest(root)
    return root / str(manifest.get("records_dir") or "records")


def _decision_records_by_target(records: list[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    by_target: dict[tuple[str, str], list[dict[str, Any]]] = {}
    ordered = sorted(
        [r for r in records if isinstance(r, dict)],
        key=lambda r: (str(r.get("reviewed_at") or ""), str(r.get("review_id") or "")),
    )
    for rec in ordered:
        decision = rec.get("decision")
        if decision not in {"approved", "rejected", "needs_review"}:
            continue
        for target in rec.get("targets") or []:
            if not isinstance(target, dict):
                continue
            key = (str(target.get("kind") or ""), str(target.get("id") or ""))
            by_target.setdefault(key, []).append({
                "review_id": rec.get("review_id"),
                "decision": decision,
                "content_hash": str(target.get("content_hash") or ""),
                "reviewed_at": rec.get("reviewed_at"),
                "review_mode": rec.get("review_mode"),
                "reviewer": rec.get("reviewer"),
            })
    return by_target


def _matching_decisions(by_target: dict[tuple[str, str], list[dict[str, Any]]], kind: str, target_id: str, current_hash: str) -> list[dict[str, Any]]:
    return [item for item in by_target.get((kind, target_id), []) if item.get("content_hash") == current_hash]


def _item_id(kind: str, target_id: str, content_hash: str, prefix: str | None = None) -> str:
    base = f"reviewq:{kind}:"
    if prefix:
        base += f"{prefix}:"
    return f"{base}{_safe_id(target_id)}:{content_hash[:12]}"


def _source_anchor_for_entry(entry: dict[str, Any]) -> dict[str, Any]:
    prov_doc = entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {}
    first_line = None
    if isinstance(entry.get("line_spans"), list) and entry["line_spans"]:
        first = entry["line_spans"][0]
        if isinstance(first, dict):
            first_line = first.get("line_start")
    return {
        "work": entry.get("work"),
        "section_id": entry.get("section_id"),
        "entry_id": entry.get("entry_id"),
        "citation": f"[{entry.get('entry_id')}]",
        "source_file": prov_doc.get("source_file"),
        "line_start": first_line,
    }


def _record_reasons(has_approved: bool, has_needs: bool, has_rejected: bool, review_status: str) -> list[str]:
    if has_approved:
        return [] if review_status == "reviewed" else ["approved_record_status_pending_promotion"]
    if has_needs:
        return ["needs_review"]
    if has_rejected:
        return ["rejected_record_but_reviewed"] if review_status == "reviewed" else ["previously_rejected_current_hash"]
    return ["unreviewed_target"] if review_status != "reviewed" else ["missing_current_approval"]


def _session_decision_records(path: Path | str | None = None) -> list[dict[str, Any]]:
    log_path = Path(path) if path is not None else SESSION_DECISION_LOG
    if not log_path.exists():
        return []
    out: list[dict[str, Any]] = []
    for lineno, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except Exception as exc:  # noqa: BLE001
            raise ReviewWorkflowError(f"session premise decision log line {lineno} invalid JSON: {exc}") from exc
        if not isinstance(item, dict):
            raise ReviewWorkflowError(f"session premise decision log line {lineno} must be an object")
        out.append(item)
    return out


def _session_decision_state(records: list[dict[str, Any]]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    state: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for rec in records:
        key = (
            str(rec.get("session_id") or ""),
            str(rec.get("evidence_id") or ""),
            str(rec.get("output_hash") or ""),
            str(rec.get("content_hash") or ""),
        )
        state[key] = rec
    return state


def _session_output(session_id: str, session_dir: Path | str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], str, str | None]:
    req: dict[str, Any] = {"session_id": session_id}
    if session_dir is not None:
        req["session_dir"] = str(session_dir)
    try:
        root = agent_tools._session_root(req)
        _sdir, transcript_path, metadata_path, _lock = agent_tools._session_paths(root, session_id)
        events, _meta = agent_tools._validate_transcript(
            transcript_path, metadata_path, session_id=session_id,
            version=prov.version_metadata(), check_version=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise ReviewWorkflowError(f"session {session_id!r} unavailable/invalid: {exc}") from exc
    receipts = agent_tools._validation_receipts_from_events(events)
    output = None
    output_hash = None
    validation_evidence_id = None
    for receipt in reversed(receipts):
        if isinstance(receipt.get("output"), dict):
            output = receipt["output"]
            output_hash = str(receipt.get("output_hash") or _canonical_hash(output))
            validation_evidence_id = receipt.get("evidence_id")
            break
    if output is None or output_hash is None:
        raise ReviewWorkflowError(f"session {session_id!r} has no validated structured output")
    return events, output, output_hash, validation_evidence_id


def collect_items(
    *,
    reviews_dir: Path | str | None = None,
    review_records: list[dict[str, Any]] | None = None,
    session_review_log: Path | str | None = None,
    session_sources: list[dict[str, Any]] | None = None,
    entries: list[dict[str, Any]] | None = None,
    assertions: list[dict[str, Any]] | None = None,
    rules: list[dict[str, Any]] | None = None,
    clauses: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    ctx = None
    if entries is None or assertions is None or rules is None or clauses is None:
        ctx = _knowledge_context()
    entries_use = list(entries if entries is not None else ctx["entries"])
    assertions_use = list(assertions if assertions is not None else ctx["assertions"])
    rules_use = list(rules if rules is not None else ctx["rules"])
    clauses_use = list(clauses if clauses is not None else ctx.get("clauses") or [])
    records = _review_records(review_records, reviews_dir)
    by_target = _decision_records_by_target(records)
    items: list[dict[str, Any]] = []

    for item in sorted(assertions_use, key=lambda a: str(a.get("assertion_id") or "")):
        aid = str(item.get("assertion_id") or "")
        if not aid:
            continue
        current_hash = review.assertion_content_hash(item)
        matches = _matching_decisions(by_target, "assertion", aid, current_hash)
        reasons = _record_reasons(
            any(m.get("decision") == "approved" for m in matches),
            any(m.get("decision") == "needs_review" for m in matches),
            any(m.get("decision") == "rejected" for m in matches),
            str(item.get("review_status") or "draft"),
        )
        if not reasons:
            continue
        items.append({
            "item_id": _item_id("assertion", aid, current_hash),
            "kind": "assertion",
            "target_id": aid,
            "content_hash": current_hash,
            "reason_codes": sorted(reasons),
            "current_status": str(item.get("review_status") or "draft"),
            "suggested_actions": ["approved", "rejected", "needs_review"],
            "work": item.get("work"),
            "layer_scope": list(item.get("layer_scope") or []),
            "source_anchor": {
                "entry_id": item.get("entry_id"),
                "citation": f"[{aid}]",
                "quote": str(item.get("quote") or "")[:240],
            },
            "summary": f"{aid}: {item.get('entry_title') or ''}"[:240],
            "metadata": {"layer_scope": list(item.get("layer_scope") or [])},
            "read_only": False,
        })

    for item in sorted(rules_use, key=lambda r: str(r.get("rule_id") or "")):
        rid = str(item.get("rule_id") or "")
        if not rid:
            continue
        current_hash = review.rule_content_hash(item)
        matches = _matching_decisions(by_target, "rule", rid, current_hash)
        reasons = _record_reasons(
            any(m.get("decision") == "approved" for m in matches),
            any(m.get("decision") == "needs_review" for m in matches),
            any(m.get("decision") == "rejected" for m in matches),
            str(item.get("review_status") or "draft"),
        )
        if not reasons:
            continue
        source = item.get("source") if isinstance(item.get("source"), list) else []
        work = source[0].get("work") if source and isinstance(source[0], dict) else None
        items.append({
            "item_id": _item_id("rule", rid, current_hash),
            "kind": "rule",
            "target_id": rid,
            "content_hash": current_hash,
            "reason_codes": sorted(reasons),
            "current_status": str(item.get("review_status") or "draft"),
            "suggested_actions": ["approved", "rejected", "needs_review"],
            "work": work,
            "layer_scope": list(item.get("layer_scope") or []),
            "source_anchor": {
                "citation": f"[{rid}]",
                "knowledge_refs": item.get("knowledge_refs"),
                "source": item.get("source"),
            },
            "summary": f"{rid}: {item.get('description') or ''}"[:240],
            "metadata": {"topic": item.get("topic"), "rule_kind": item.get("rule_kind")},
            "read_only": False,
        })

    for entry in sorted(entries_use, key=lambda e: str(e.get("entry_id") or "")):
        eid = str(entry.get("entry_id") or "")
        if not eid:
            continue
        current_hash = review.entry_content_hash(entry)
        matches = _matching_decisions(by_target, "entry", eid, current_hash)
        has_approved = any(m.get("decision") == "approved" for m in matches)
        if has_approved:
            continue
        has_needs = any(m.get("decision") == "needs_review" for m in matches)
        has_rejected = any(m.get("decision") == "rejected" for m in matches)
        review_status = str(entry.get("review_status") or "draft")
        if has_needs:
            reasons = ["needs_review"]
        elif has_rejected:
            reasons = ["rejected_entry_review"]
        else:
            reasons = ["draft_entry"] if review_status != "reviewed" else ["missing_current_approval"]
        items.append({
            "item_id": _item_id("entry", eid, current_hash),
            "kind": "entry",
            "target_id": eid,
            "content_hash": current_hash,
            "reason_codes": sorted(reasons),
            "current_status": review_status,
            "suggested_actions": ["approved", "rejected", "needs_review"],
            "work": entry.get("work"),
            "layer_scope": [],
            "source_anchor": _source_anchor_for_entry(entry),
            "summary": f"{eid}: {entry.get('title') or ''} ({entry.get('domain')})"[:240],
            "metadata": {
                "domain": entry.get("domain"),
                "section_id": entry.get("section_id"),
                "section_title": entry.get("section_title"),
                "title": entry.get("title"),
                "review_status": review_status,
            },
            "read_only": False,
        })

    for clause in sorted(clauses_use, key=lambda c: str(c.get("clause_id") or "")):
        cid = str(clause.get("clause_id") or "")
        if not cid:
            continue
        current_hash = clauses_mod.clause_content_hash(clause)
        matches = _matching_decisions(by_target, "clause", cid, current_hash)
        reasons = _record_reasons(
            any(m.get("decision") == "approved" for m in matches),
            any(m.get("decision") == "needs_review" for m in matches),
            any(m.get("decision") == "rejected" for m in matches),
            str(clause.get("review_status") or "draft"),
        )
        if not reasons:
            continue
        items.append({
            "item_id": _item_id("clause", cid, current_hash),
            "kind": "clause",
            "target_id": cid,
            "content_hash": current_hash,
            "reason_codes": sorted(reasons),
            "current_status": str(clause.get("review_status") or "draft"),
            "suggested_actions": ["approved", "rejected", "needs_review"],
            "work": clause.get("work"),
            "layer_scope": list((clause.get("subject") or {}).get("layer_scope") or []),
            "source_anchor": {
                "section_id": clause.get("section_id"),
                "claim_id": clause.get("claim_id"),
                "citation": f"[{cid}]",
                "quote": str(clause.get("quote") or "")[:240],
                "source_url": clause.get("source_url"),
                "source_revision": clause.get("source_revision"),
            },
            "summary": f"{cid}: {str(clause.get('outcome_text') or '')[:200]}",
            "metadata": {"modality": clause.get("modality"), "polarity": clause.get("polarity")},
            "read_only": False,
        })

    session_records = _session_decision_records(session_review_log)
    session_state = _session_decision_state(session_records)
    for source in session_sources or []:
        session_id = str(source.get("session_id") or "")
        if not session_id:
            continue
        try:
            _events, output, output_hash, validation_evidence_id = _session_output(session_id, source.get("session_dir"))
        except ReviewWorkflowError:
            continue
        for idx, premise in enumerate(output.get("source_premises") or []):
            if not isinstance(premise, dict):
                continue
            sr = premise.get("semantic_review")
            status = str(sr.get("status") or "") if isinstance(sr, dict) else ""
            if status not in {"needs_review", "rejected"}:
                continue
            eid = str(premise.get("evidence_id") or premise.get("id") or f"{session_id}:premise:{idx}")
            content_hash = _canonical_hash(premise)
            key = (session_id, eid, output_hash, content_hash)
            latest_decision = session_state.get(key)
            if latest_decision and latest_decision.get("decision") in {"approved", "rejected"}:
                continue
            reasons = [f"session_premise_{status}"]
            if latest_decision and latest_decision.get("decision") == "needs_review":
                reasons = ["needs_review"]
            items.append({
                "item_id": _item_id("session_premise", eid, content_hash, prefix=_safe_id(session_id)),
                "kind": "session_premise",
                "target_id": eid,
                "content_hash": content_hash,
                "reason_codes": sorted(reasons),
                "current_status": status,
                "suggested_actions": ["approved", "rejected", "needs_review"],
                "work": None,
                "layer_scope": [],
                "source_anchor": {
                    "session_id": session_id,
                    "evidence_id": eid,
                    "citation": premise.get("citation") or premise.get("citations"),
                    "semantic_review_status": status,
                },
                "summary": f"{session_id}/{eid}: {str(premise.get('premise') or premise.get('statement') or '')[:180]}",
                "metadata": {"session_id": session_id, "premise_index": idx, "semantic_review_status": status},
                "origin": {
                    "session_id": session_id,
                    "evidence_id": eid,
                    "output_hash": output_hash,
                    "validation_evidence_id": validation_evidence_id,
                    "semantic_review_status": status,
                    "premise_index": idx,
                },
                "read_only": False,
            })

    temporal = agent_tools._temporal_layer_coverage(assertions_use, rules_use)
    for layer in sorted((temporal.get("per_layer") or {}).keys()):
        counts = temporal["per_layer"].get(layer) or {}
        for cov_kind, reason in (("assertions", "temporal_assertion_gap"), ("rules", "temporal_rule_gap")):
            count = int(counts.get(cov_kind) or 0)
            if count != 0:
                continue
            target_id = f"{layer}:{cov_kind}"
            content_hash = _canonical_hash({"coverage_kind": cov_kind, "count": 0, "layer": layer})
            items.append({
                "item_id": _item_id("temporal_gap", target_id, content_hash),
                "kind": "temporal_gap",
                "target_id": target_id,
                "content_hash": content_hash,
                "reason_codes": [reason],
                "current_status": "gap",
                "suggested_actions": [],
                "work": None,
                "layer_scope": [layer],
                "source_anchor": {
                    "layer": layer,
                    "coverage_kind": cov_kind,
                    "count": 0,
                    "note": "Read-only coverage gap ticket; no fabricated rules.",
                },
                "summary": f"Temporal gap: {layer} {cov_kind} count=0",
                "metadata": {
                    "layer": layer,
                    "coverage_kind": cov_kind,
                    "assertions": int(counts.get("assertions") or 0),
                    "rules": int(counts.get("rules") or 0),
                },
                "read_only": True,
            })

    items.sort(key=lambda item: (
        KIND_ORDER.index(item["kind"]) if item.get("kind") in KIND_ORDER else len(KIND_ORDER),
        str(item.get("target_id") or ""),
        str(item.get("content_hash") or ""),
    ))
    return items


def _filter_fingerprint(filters: dict[str, Any], session_sources: list[dict[str, Any]]) -> str:
    payload = {
        "filters": filters,
        "session_sources": [
            {"session_id": s.get("session_id"), "session_dir": str(s.get("session_dir") or "")}
            for s in session_sources
        ],
    }
    return prov.sha256_domain("review-queue-filter", payload)[:16]


def _encode_cursor(offset: int, fingerprint: str) -> str:
    raw = prov.canonical_json({"schema_version": 1, "offset": offset, "filter_hash": fingerprint})
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str, fingerprint: str) -> int:
    if not isinstance(cursor, str) or not cursor.strip():
        raise ReviewWorkflowError("cursor must be a non-empty string")
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        doc = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        raise ReviewWorkflowError(f"invalid review queue cursor: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema_version") != 1:
        raise ReviewWorkflowError("invalid review queue cursor schema")
    if doc.get("filter_hash") != fingerprint:
        raise ReviewWorkflowError("review queue cursor does not match current filters")
    offset = doc.get("offset")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ReviewWorkflowError("invalid review queue cursor offset")
    return offset


def queue(
    *,
    kind: str | list[str] | tuple[str, ...] | None = None,
    work: str | None = None,
    layer: str | None = None,
    reason: str | None = None,
    status: str | None = None,
    limit: int = DEFAULT_LIMIT,
    cursor: str | None = None,
    reviews_dir: Path | str | None = None,
    review_records: list[dict[str, Any]] | None = None,
    session_review_log: Path | str | None = None,
    session_sources: list[dict[str, Any]] | None = None,
    entries: list[dict[str, Any]] | None = None,
    assertions: list[dict[str, Any]] | None = None,
    rules: list[dict[str, Any]] | None = None,
    clauses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > MAX_LIMIT:
        raise ReviewWorkflowError(f"limit must be an integer between 1 and {MAX_LIMIT}")
    if kind is None:
        kinds = None
    elif isinstance(kind, str):
        kinds = [kind]
    else:
        kinds = list(kind)
    if kinds:
        bad = sorted({k for k in kinds if k not in ALLOWED_KINDS})
        if bad:
            raise ReviewWorkflowError(f"unknown review queue kind(s): {bad}")
    filters = {
        "kind": sorted(kinds) if kinds else None,
        "work": work,
        "layer": layer,
        "reason": reason,
        "status": status,
    }
    sources = list(session_sources or [])
    fingerprint = _filter_fingerprint(filters, sources)
    offset = _decode_cursor(cursor, fingerprint) if cursor else 0
    items = collect_items(
        reviews_dir=reviews_dir,
        review_records=review_records,
        session_review_log=session_review_log,
        session_sources=sources,
        entries=entries,
        assertions=assertions,
        rules=rules,
        clauses=clauses,
    )
    if filters["kind"]:
        items = [i for i in items if i.get("kind") in filters["kind"]]
    if filters["work"]:
        items = [i for i in items if i.get("work") == filters["work"]]
    if filters["layer"]:
        items = [i for i in items if filters["layer"] in (i.get("layer_scope") or [])]
    if filters["reason"]:
        items = [i for i in items if filters["reason"] in (i.get("reason_codes") or [])]
    if filters["status"]:
        items = [i for i in items if i.get("current_status") == filters["status"]]
    total = len(items)
    if offset > total:
        raise ReviewWorkflowError("review queue cursor out of range")
    page = items[offset:offset + limit]
    end = offset + len(page)
    counts_by_kind = Counter(str(i.get("kind") or "") for i in items)
    counts_by_reason = Counter(str(r) for i in items for r in (i.get("reason_codes") or []))
    return {
        "schema_version": 1,
        "filters": filters,
        "total_items": total,
        "outstanding_count": total,
        "counts_by_kind": {k: int(counts_by_kind[k]) for k in sorted(counts_by_kind)},
        "counts_by_reason": {k: int(counts_by_reason[k]) for k in sorted(counts_by_reason)},
        "offset": offset,
        "limit": limit,
        "returned": len(page),
        "truncated": end < total,
        "next_cursor": _encode_cursor(end, fingerprint) if end < total else None,
        "items": page,
        "note": (
            "Deterministic outstanding review queue; read-only temporal gaps cannot be approved "
            "as fabricated content; decisions are append-only hash-bound owner review records."
        ),
    }


def _target_from_context(kind: str, target_id: str) -> tuple[dict[str, Any], str]:
    ctx = _knowledge_context()
    if kind == "assertion":
        item = ctx["assertions_by_id"].get(target_id)
        if not isinstance(item, dict):
            raise ReviewWorkflowError(f"unknown or inactive assertion target: {target_id!r}")
        return item, review.assertion_content_hash(item)
    if kind == "rule":
        item = ctx["rules_by_id"].get(target_id)
        if not isinstance(item, dict):
            raise ReviewWorkflowError(f"unknown or inactive rule target: {target_id!r}")
        return item, review.rule_content_hash(item)
    if kind == "entry":
        item = ctx["entries_by_id"].get(target_id)
        if not isinstance(item, dict):
            raise ReviewWorkflowError(f"unknown or inactive entry target: {target_id!r}")
        return item, review.entry_content_hash(item)
    if kind == "clause":
        item = ctx["clauses_by_id"].get(target_id)
        if not isinstance(item, dict):
            raise ReviewWorkflowError(f"unknown or inactive clause target: {target_id!r}")
        return item, clauses_mod.clause_content_hash(item)
    raise ReviewWorkflowError(f"unsupported formal review target kind: {kind!r}")


def _require_content_hash(content_hash: Any) -> str:
    if not isinstance(content_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", content_hash):
        raise ReviewWorkflowError("content_hash must be a 64-char lowercase sha256 hex string")
    return content_hash


def _unique_review_id(base: str, existing_ids: set[str]) -> str:
    if base not in existing_ids:
        return base
    idx = 2
    while f"{base}-{idx}" in existing_ids:
        idx += 1
    return f"{base}-{idx}"


def decide(
    *,
    kind: str,
    target_id: str,
    decision: str,
    content_hash: str | None,
    reviewer: str,
    notes: str,
    checks: list[str],
    reviewed_at: str | None = None,
    review_id: str | None = None,
    session_id: str | None = None,
    session_dir: Path | str | None = None,
    output_hash: str | None = None,
    reviews_dir: Path | str | None = None,
    session_review_log: Path | str | None = None,
    review_provenance: Any = None,
    review_mode: str = "owner",
) -> dict[str, Any]:
    reviewed, checks_norm, prov_norm = _validate_common_fields(
        decision=decision,
        reviewer=reviewer,
        reviewed_at=reviewed_at,
        notes=notes,
        checks=checks,
        review_mode=review_mode,
        review_provenance=review_provenance,
    )
    if not isinstance(target_id, str) or not target_id.strip():
        raise ReviewWorkflowError("target_id must be a non-empty string")
    if kind == "temporal_gap":
        raise ReviewWorkflowError(
            "temporal_gap items are read-only triage tickets; cannot approve fabricated assertion/rule content"
        )
    if kind in {"assertion", "rule", "entry", "clause"}:
        expected_hash = _require_content_hash(content_hash)
        _item, current_hash = _target_from_context(kind, target_id)
        if expected_hash != current_hash:
            raise ReviewWorkflowError(
                f"stale target content_hash for {kind}/{target_id}: expected current {current_hash}"
            )
        existing_records = _review_records(None, reviews_dir)
        existing_ids = {str(r.get("review_id")) for r in existing_records if isinstance(r, dict)}
        base_id = review_id or (
            f"rev-owner-{reviewed.replace('-', '')}-{kind}-{_safe_id(target_id)[:48]}-{current_hash[:8]}"
        )
        rid = base_id if review_id else _unique_review_id(base_id, existing_ids)
        if rid in existing_ids:
            raise ReviewWorkflowError(f"duplicate review_id: {rid!r}")
        record = {
            "schema_version": 1,
            "review_id": rid,
            "reviewer": reviewer.strip(),
            "reviewer_type": "owner",
            "reviewed_at": reviewed,
            "decision": decision,
            "review_mode": "owner",
            "review_provenance": prov_norm,
            "targets": [{"kind": kind, "id": target_id, "content_hash": current_hash}],
            "notes": notes.strip(),
            "checks": checks_norm,
        }
        errors = review.validate_record_format(record)
        if errors:
            raise ReviewWorkflowError("; ".join(errors))
        errors = review.validate_review_records([record], index={(kind, target_id): current_hash})
        if errors:
            raise ReviewWorkflowError("; ".join(errors))
        records_dir = _records_dir(reviews_dir)
        path = records_dir / f"{_safe_id(rid)}.yaml"
        if path.exists():
            raise ReviewWorkflowError(f"review record file already exists (append-only): {path}")
        _atomic_write_text(path, yaml.safe_dump(record, allow_unicode=True, sort_keys=False))
        if review._is_default_reviews_dir(reviews_dir):
            index_mod.build_index()
        return {
            "ok": True,
            "kind": kind,
            "target_id": target_id,
            "content_hash": current_hash,
            "decision": decision,
            "review_id": rid,
            "record_path": str(path),
            "record": record,
            "note": "append-only owner review record written; curated corpus files unchanged",
        }
    if kind == "session_premise":
        if not session_id:
            raise ReviewWorkflowError("session_premise decision requires session_id")
        expected_hash = _require_content_hash(content_hash)
        _events, output, actual_output_hash, validation_evidence_id = _session_output(session_id, session_dir)
        if output_hash is not None and output_hash != actual_output_hash:
            raise ReviewWorkflowError("stale session output_hash for session_premise decision")
        match = None
        for idx, premise in enumerate(output.get("source_premises") or []):
            if not isinstance(premise, dict):
                continue
            eid = str(premise.get("evidence_id") or premise.get("id") or "")
            if eid != target_id:
                continue
            if _canonical_hash(premise) == expected_hash:
                match = (idx, premise)
                break
        if match is None:
            raise ReviewWorkflowError(
                f"stale or unknown session premise {target_id!r} in session {session_id!r}"
            )
        idx, premise = match
        record = {
            "schema_version": 1,
            "session_id": session_id,
            "evidence_id": target_id,
            "output_hash": actual_output_hash,
            "validation_evidence_id": validation_evidence_id,
            "content_hash": expected_hash,
            "premise_index": idx,
            "decision": decision,
            "reviewer": reviewer.strip(),
            "reviewed_at": reviewed,
            "review_mode": "owner",
            "review_provenance": prov_norm,
            "notes": notes.strip(),
            "checks": checks_norm,
        }
        path = Path(session_review_log) if session_review_log is not None else SESSION_DECISION_LOG
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        return {
            "ok": True,
            "kind": kind,
            "target_id": target_id,
            "content_hash": expected_hash,
            "decision": decision,
            "session_id": session_id,
            "log_path": str(path),
            "record": record,
            "note": "local append-only session-premise decision appended; transcript unchanged",
        }
    raise ReviewWorkflowError(f"unknown review target kind: {kind!r}")


def coverage_summary(
    *,
    reviews_dir: Path | str | None = None,
    review_records: list[dict[str, Any]] | None = None,
    session_review_log: Path | str | None = None,
    session_sources: list[dict[str, Any]] | None = None,
    entries: list[dict[str, Any]] | None = None,
    assertions: list[dict[str, Any]] | None = None,
    rules: list[dict[str, Any]] | None = None,
    clauses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ctx = None
    if entries is None or assertions is None or rules is None or clauses is None:
        ctx = _knowledge_context()
    entries_use = list(entries if entries is not None else ctx["entries"])
    assertions_use = list(assertions if assertions is not None else ctx["assertions"])
    rules_use = list(rules if rules is not None else ctx["rules"])
    clauses_use = list(clauses if clauses is not None else ctx.get("clauses") or [])
    records = _review_records(review_records, reviews_dir)
    items = collect_items(
        reviews_dir=reviews_dir,
        review_records=records,
        session_review_log=session_review_log,
        session_sources=session_sources,
        entries=entries_use,
        assertions=assertions_use,
        rules=rules_use,
        clauses=clauses_use,
    )
    counts_by_kind = Counter(str(i.get("kind") or "") for i in items)
    counts_by_reason = Counter(str(r) for i in items for r in (i.get("reason_codes") or []))
    review_mode_counts: Counter[str] = Counter()
    decision_counts: Counter[str] = Counter()
    target_kind_counts: Counter[str] = Counter()
    approved_entries: set[str] = set()
    approved_clauses: set[str] = set()
    for rec in records:
        if not isinstance(rec, dict):
            continue
        mode = classify_review_mode(rec)
        review_mode_counts[mode] += 1
        decision = str(rec.get("decision") or "unknown")
        decision_counts[decision] += 1
        if mode != "owner":
            continue
        for target in rec.get("targets") or []:
            if not isinstance(target, dict):
                continue
            kind = str(target.get("kind") or "")
            target_kind_counts[kind] += 1
            if decision == "approved" and kind == "entry":
                approved_entries.add(str(target.get("id") or ""))
            if decision == "approved" and kind == "clause":
                approved_clauses.add(str(target.get("id") or ""))
    entry_draft = sum(
        1 for e in entries_use
        if isinstance(e, dict) and str(e.get("review_status") or "draft") == "draft"
    )
    clause_draft = sum(
        1 for c in clauses_use
        if isinstance(c, dict) and str(c.get("review_status") or "draft") == "draft"
    )
    session_decisions = _session_decision_records(session_review_log)
    session_counts = Counter(str(r.get("decision") or "unknown") for r in session_decisions)
    temporal = agent_tools._temporal_layer_coverage(assertions_use, rules_use)
    gap_layers = sorted(
        {
            str(layer) for layer in (temporal.get("layers_without_assertions") or [])
        }
        | {str(layer) for layer in (temporal.get("layers_without_rules") or [])}
    )
    return {
        "review_queue": {
            "total_outstanding": len(items),
            "counts_by_kind": {k: int(counts_by_kind[k]) for k in sorted(counts_by_kind)},
            "counts_by_reason": {k: int(counts_by_reason[k]) for k in sorted(counts_by_reason)},
            "temporal_gap_ticket_count": int(counts_by_kind.get("temporal_gap", 0)),
            "note": "Counts are deterministic queue visibility only; no opaque ranking or accuracy score.",
        },
        "owner_review_coverage": {
            "review_record_count": len(records),
            "review_mode_counts": {k: int(review_mode_counts[k]) for k in sorted(review_mode_counts)},
            "decision_counts": {k: int(decision_counts[k]) for k in sorted(decision_counts)},
            "owner_target_kind_counts": {k: int(target_kind_counts[k]) for k in sorted(target_kind_counts)},
            "entries_total": len(entries_use),
            "entries_raw_draft": entry_draft,
            "entries_owner_reviewed": len(approved_entries),
            "entries_pending_owner_review": int(counts_by_kind.get("entry", 0)),
            "clauses_total": len(clauses_use),
            "clauses_raw_draft": clause_draft,
            "clauses_owner_reviewed": len(approved_clauses),
            "clauses_pending_owner_review": int(counts_by_kind.get("clause", 0)),
            "session_premise_decision_counts": {k: int(session_counts[k]) for k in sorted(session_counts)},
            "session_premise_outstanding": int(counts_by_kind.get("session_premise", 0)),
            "temporal_gap_ticket_count": int(counts_by_kind.get("temporal_gap", 0)),
            "temporal_gap_layers": gap_layers,
            "note": (
                "Owner decisions are explicit review_mode=owner records; AI/model review is never "
                "relabelled human_expert; no accuracy/hit-rate/learned-weight claim."
            ),
        },
    }


def _parse_session_sources(args: argparse.Namespace) -> list[dict[str, Any]]:
    ids = list(getattr(args, "session_id", None) or [])
    dirs = list(getattr(args, "session_dir", None) or [])
    if dirs and len(dirs) != len(ids):
        if len(dirs) == 1 and len(ids) > 1:
            dirs = dirs * len(ids)
        else:
            raise ReviewWorkflowError("--session-id and --session-dir must be provided pairwise or one dir for all")
    return [
        {"session_id": sid, "session_dir": dirs[idx] if dirs else None}
        for idx, sid in enumerate(ids)
    ]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic review workflow")
    sub = parser.add_subparsers(dest="command", required=True)

    q = sub.add_parser("queue")
    q.add_argument("--kind", action="append", default=None)
    q.add_argument("--work", default=None)
    q.add_argument("--layer", default=None)
    q.add_argument("--reason", default=None)
    q.add_argument("--status", default=None)
    q.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    q.add_argument("--cursor", default=None)
    q.add_argument("--reviews-dir", default=None)
    q.add_argument("--session-review-log", default=None)
    q.add_argument("--session-id", action="append", default=None)
    q.add_argument("--session-dir", action="append", default=None)

    d = sub.add_parser("decide")
    d.add_argument("--kind", required=True, choices=sorted(ALLOWED_KINDS))
    d.add_argument("--target-id", required=True)
    d.add_argument("--content-hash", required=True)
    d.add_argument("--decision", required=True, choices=["approved", "rejected", "needs_review"])
    d.add_argument("--reviewer", required=True)
    d.add_argument("--notes", required=True)
    d.add_argument("--checks", action="append", required=True)
    d.add_argument("--reviewed-at", default=None)
    d.add_argument("--review-id", default=None)
    d.add_argument("--session-id", default=None)
    d.add_argument("--session-dir", default=None)
    d.add_argument("--output-hash", default=None)
    d.add_argument("--reviews-dir", default=None)
    d.add_argument("--session-review-log", default=None)
    d.add_argument("--provenance-note", default=None)

    c = sub.add_parser("coverage")
    c.add_argument("--reviews-dir", default=None)
    c.add_argument("--session-review-log", default=None)
    c.add_argument("--session-id", action="append", default=None)
    c.add_argument("--session-dir", action="append", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "queue":
            doc = queue(
                kind=args.kind,
                work=args.work,
                layer=args.layer,
                reason=args.reason,
                status=args.status,
                limit=args.limit,
                cursor=args.cursor,
                reviews_dir=args.reviews_dir,
                session_review_log=args.session_review_log,
                session_sources=_parse_session_sources(args),
            )
            print(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "decide":
            prov_doc = None
            if args.provenance_note:
                prov_doc = {"actor_type": "owner", "surface": "cli", "note": args.provenance_note}
            result = decide(
                kind=args.kind,
                target_id=args.target_id,
                decision=args.decision,
                content_hash=args.content_hash,
                reviewer=args.reviewer,
                notes=args.notes,
                checks=args.checks,
                reviewed_at=args.reviewed_at,
                review_id=args.review_id,
                session_id=args.session_id,
                session_dir=args.session_dir,
                output_hash=args.output_hash,
                reviews_dir=args.reviews_dir,
                session_review_log=args.session_review_log,
                review_provenance=prov_doc,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "coverage":
            doc = coverage_summary(
                reviews_dir=args.reviews_dir,
                session_review_log=args.session_review_log,
                session_sources=_parse_session_sources(args),
            )
            print(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
    except ReviewWorkflowError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
