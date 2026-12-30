"""BYO (bring-your-own) source importer for the knowledge base.

The importer only accepts source material for which the caller explicitly confirms
rights/licensing. It writes project-owned/imported source lines, claims, section
metadata, entries and optional assertions into docs/kb/ and optionally rebuilds the
deterministic index. It never downloads or copies third-party works by itself.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.schema import ALLOWED_MODALITIES, ALLOWED_REASONING_MOVES, ALLOWED_REVIEW_STATUSES
from scripts.kb import clauses as clauses_mod
from scripts.kb import index as index_mod
from scripts.kb.entries import ALLOWED_DOMAINS, CANONICAL_PALACES, canonical_star_names

ROOT = Path(__file__).resolve().parents[2]
WORK_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,15}$")
ENTRY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,127}$")
URL_RE = re.compile(r"^https?://\S+$")
PUBLIC_DOMAIN_PROVENANCE_FIELDS = (
    "source_url", "source_reference", "source_revision", "source_edition",
    "attribution", "retrieved_at", "public_domain_basis",
)
IMPORT_CLAUSE_FIELDS = {
    "clause_id", "work", "section_id", "claim_id", "quote", "line_start", "line_end",
    "source_url", "source_revision", "subject", "condition_text", "condition_expr",
    "outcome_text", "outcome_tags", "modality", "polarity", "caveats", "notes",
    "review_status", "semantic_review", "assertion_ids", "rule_ids", "review_record_id",
}


class SourceImportError(RuntimeError):
    """Raised when a BYO import request is invalid or unsafe."""


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _write_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000),
        encoding="utf-8",
    )


def _nonempty_text(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _section_offsets(sections: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, int]]:
    offsets: dict[str, int] = {}
    line_counts: dict[str, int] = {}
    total = 0
    for section in sections:
        if not isinstance(section, dict):
            continue
        sid = str(section.get("section_id") or "")
        lines = section.get("lines") if isinstance(section.get("lines"), list) else []
        offsets[sid] = total
        line_counts[sid] = len(lines)
        total += len(lines)
    return offsets, line_counts


def _normalize_imported_clauses(
    raw_clauses: Any,
    *,
    req: dict[str, Any],
    root: Path,
    work_id: str,
    sections: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if raw_clauses is None:
        return [], []
    if not isinstance(raw_clauses, list):
        return [], ["clauses must be a list when provided"]
    if not raw_clauses:
        return [], []
    source_url = _nonempty_text(req.get("source_url"))
    source_revision = _nonempty_text(req.get("source_revision"))
    if not source_url or not URL_RE.match(source_url):
        errors.append("clauses import requires source_url (http(s) URL)")
    if not source_revision:
        errors.append("clauses import requires non-empty source_revision")
    offsets, line_counts = _section_offsets(sections)
    section_lines = {
        str(sec.get("section_id") or ""): list(sec.get("lines") or [])
        for sec in sections if isinstance(sec, dict)
    }
    section_meta = {
        str(sec.get("section_id") or ""): {
            "work": work_id,
            "title": str(sec.get("title") or ""),
            "line_start": str(offsets.get(str(sec.get("section_id") or ""), 0) + 1),
            "line_end": str(offsets.get(str(sec.get("section_id") or ""), 0) + max(1, len(sec.get("lines") or []))),
        }
        for sec in sections if isinstance(sec, dict)
    }
    claims_by_id: dict[str, dict[str, Any]] = {}
    for sid, lines in section_lines.items():
        for local_line, text in enumerate(lines, 1):
            abs_line = offsets.get(sid, 0) + local_line
            cid = f"{work_id}-{sid}-{local_line:04d}"
            claims_by_id[cid] = {
                "claim_id": cid,
                "work": work_id,
                "section_id": sid,
                "raw_text": text,
                "line_start": abs_line,
                "line_end": abs_line,
            }
    imported_assertion_ids = {
        str(a.get("assertion_id"))
        for a in (req.get("assertions") or [])
        if isinstance(a, dict) and a.get("assertion_id")
    }
    needs_existing_ids = any(
        isinstance(raw, dict) and (raw.get("assertion_ids") or raw.get("rule_ids"))
        for raw in raw_clauses
    )
    if needs_existing_ids:
        try:
            existing_assertion_ids, existing_rule_ids = clauses_mod._load_target_ids(root / "docs/kb")
        except Exception:  # noqa: BLE001
            existing_assertion_ids, existing_rule_ids = set(), set()
    else:
        existing_assertion_ids, existing_rule_ids = set(), set()
    allowed_assertions = set(existing_assertion_ids) | imported_assertion_ids
    allowed_rules = set(existing_rule_ids)
    source_meta = {
        work_id: {
            "work_id": work_id,
            "source_url": source_url,
            "source_revision": source_revision,
            "source_pages": [source_url] if source_url else [],
            "source_revisions": {"import": source_revision} if source_revision else {},
        }
    }
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, raw in enumerate(raw_clauses):
        label = f"clauses[{idx}]"
        if not isinstance(raw, dict):
            errors.append(f"{label} must be an object")
            continue
        extra = sorted(set(raw) - IMPORT_CLAUSE_FIELDS)
        if extra:
            errors.append(f"{label} unknown field(s): {extra}")
        cid = raw.get("clause_id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"{label}.clause_id must be a non-empty string")
            cid = f"CL-{work_id}-INVALID-{idx + 1:02d}"
        cid = cid.strip()
        if cid in seen_ids:
            errors.append(f"{label}: duplicate clause_id: {cid}")
        seen_ids.add(cid)
        sid = raw.get("section_id")
        if not isinstance(sid, str) or sid not in line_counts:
            errors.append(f"{label}.section_id must reference an imported section")
            sid = str(sid or "")
        n_lines = line_counts.get(sid, 0)
        ls_raw, le_raw = raw.get("line_start"), raw.get("line_end")
        local_line = None
        if (
            isinstance(ls_raw, bool) or isinstance(le_raw, bool)
            or not isinstance(ls_raw, int) or not isinstance(le_raw, int)
        ):
            errors.append(f"{label}.line_start/line_end must be integers")
        elif ls_raw != le_raw:
            errors.append(f"{label}: imported batch clauses must reference a single source line (line_start == line_end)")
        elif n_lines and not (1 <= ls_raw <= n_lines):
            errors.append(f"{label}.line_start out of range 1..{n_lines} for section {sid}")
        else:
            local_line = ls_raw
        expected_claim_id = f"{work_id}-{sid}-{local_line:04d}" if sid in line_counts and local_line is not None else None
        abs_line = offsets.get(sid) + local_line if sid in offsets and local_line is not None else None
        if raw.get("claim_id") is not None and expected_claim_id is not None and str(raw.get("claim_id")) != expected_claim_id:
            errors.append(f"{label}.claim_id must be {expected_claim_id} when provided")
        if raw.get("work") is not None and str(raw.get("work")) != work_id:
            errors.append(f"{label}.work must match imported work_id {work_id}")
        quote = raw.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"{label}.quote must be a non-empty string")
            quote = ""
        subject_raw = raw.get("subject")
        if subject_raw is None:
            subject = {"stars": [], "palaces": [], "sihua": [], "layer_scope": ["natal"]}
        elif isinstance(subject_raw, dict):
            subject = dict(subject_raw)
            subject.setdefault("stars", [])
            subject.setdefault("palaces", [])
            subject.setdefault("sihua", [])
            subject.setdefault("layer_scope", ["natal"])
        else:
            errors.append(f"{label}.subject must be an object when provided")
            subject = {"stars": [], "palaces": [], "sihua": [], "layer_scope": ["natal"]}
        review_status = raw.get("review_status", "draft")
        if review_status not in {"draft", "needs_review"}:
            errors.append(f"{label}.review_status must be draft or needs_review for imported clauses")
        semantic_review_raw = raw.get("semantic_review")
        if semantic_review_raw is None:
            semantic_review = {
                "status": "needs_review",
                "note": "匯入來源草稿條文；語意審核待完成。",
                "reviewer_type": "agent",
            }
        elif isinstance(semantic_review_raw, dict):
            semantic_review = dict(semantic_review_raw)
            if semantic_review.get("status") not in (None, "needs_review"):
                errors.append(f"{label}.semantic_review.status must be needs_review for imported clauses")
            semantic_review["status"] = "needs_review"
            if not isinstance(semantic_review.get("note"), str) or not semantic_review["note"].strip():
                semantic_review["note"] = "匯入來源草稿條文；語意審核待完成。"
            semantic_review.setdefault("reviewer_type", "agent")
        else:
            errors.append(f"{label}.semantic_review must be an object when provided")
            semantic_review = {
                "status": "needs_review",
                "note": "匯入來源草稿條文；語意審核待完成。",
                "reviewer_type": "agent",
            }
        record = {
            "clause_id": cid,
            "work": work_id,
            "section_id": sid,
            "claim_id": expected_claim_id or "",
            "quote": quote,
            "line_start": abs_line if abs_line is not None else ls_raw,
            "line_end": abs_line if abs_line is not None else le_raw,
            "source_url": source_url or "",
            "source_revision": source_revision or "",
            "subject": subject,
            "condition_text": raw.get("condition_text") if isinstance(raw.get("condition_text"), str) and raw.get("condition_text").strip() else quote,
            "condition_expr": raw.get("condition_expr"),
            "outcome_text": raw.get("outcome_text") if isinstance(raw.get("outcome_text"), str) and raw.get("outcome_text").strip() else quote,
            "outcome_tags": raw.get("outcome_tags") if isinstance(raw.get("outcome_tags"), list) else ["imported_source_clause", "conditional", "draft"],
            "modality": raw.get("modality", "原則"),
            "polarity": raw.get("polarity", "neutral"),
            "caveats": raw.get("caveats") if isinstance(raw.get("caveats"), list) else ["匯入來源原文草稿；語意、版本與現代適用性待審核。"],
            "notes": raw.get("notes") if isinstance(raw.get("notes"), str) and raw.get("notes").strip() else f"Imported draft clause from {expected_claim_id or 'unknown claim'}; semantic review pending.",
            "review_status": review_status,
            "semantic_review": semantic_review,
            "assertion_ids": list(raw.get("assertion_ids") or []) if isinstance(raw.get("assertion_ids"), list) else [],
            "rule_ids": list(raw.get("rule_ids") or []) if isinstance(raw.get("rule_ids"), list) else [],
            "review_record_id": raw.get("review_record_id"),
        }
        if expected_claim_id and abs_line is not None:
            errors.extend(
                f"{label}: {err}" for err in clauses_mod.validate_clause_record(
                    record,
                    claims_by_id=claims_by_id,
                    sections=section_meta,
                    source_meta=source_meta,
                    assertion_ids=allowed_assertions,
                    rule_ids=allowed_rules,
                    review_records=[],
                )
            )
        records.append(record)
    return records, errors


def validate_import_request(req: Any, *, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    if not isinstance(req, dict):
        return ["request must be a JSON object"]
    allowed = {
        "rights_confirmed", "license", "work_id", "title", "author", "source_file",
        "sections", "entries", "assertions", "overwrite", "public_domain", "clauses",
        *PUBLIC_DOMAIN_PROVENANCE_FIELDS,
    }
    extra = sorted(set(req) - allowed)
    if extra:
        errors.append(f"unknown field(s): {extra}")
    if req.get("rights_confirmed") is not True:
        errors.append("rights_confirmed must be true: confirm you have the right to use/import this source")
    if not isinstance(req.get("license"), str) or not req["license"].strip():
        errors.append("license must be a non-empty string (e.g. own work, CC0, permission reference)")
    work_id = req.get("work_id")
    if not isinstance(work_id, str) or not WORK_ID_RE.fullmatch(work_id):
        errors.append("work_id must match ^[A-Z][A-Z0-9_]{1,15}$")
        work_id = "INVALID"
    else:
        existing = {w.get("work_id") for w in (_load_yaml(root / "docs/kb/section_tree.yaml").get("works") or [])}
        if work_id in existing and not req.get("overwrite", False):
            errors.append(f"work_id already exists: {work_id}; set overwrite=true to replace")
    for field in ("title", "author"):
        if not isinstance(req.get(field), str) or not req[field].strip():
            errors.append(f"{field} must be a non-empty string")
    if "public_domain" in req and not isinstance(req.get("public_domain"), bool):
        errors.append("public_domain must be a boolean when provided")
    for field in PUBLIC_DOMAIN_PROVENANCE_FIELDS:
        if field not in req or req.get(field) in (None, ""):
            continue
        if field == "source_revision" and isinstance(req.get(field), int) and not isinstance(req.get(field), bool):
            continue
        if not isinstance(req.get(field), str) or not req[field].strip():
            errors.append(f"{field} must be a non-empty string when provided")
        elif field == "source_url" and not URL_RE.match(req[field].strip()):
            errors.append("source_url must be a valid http(s) URL")
    if req.get("public_domain") is True:
        if not _nonempty_text(req.get("public_domain_basis")):
            errors.append("public_domain_basis is required when public_domain is true")
        if not (_nonempty_text(req.get("source_url")) or _nonempty_text(req.get("source_reference"))):
            errors.append("source_url or source_reference is required when public_domain is true")
        if not (_nonempty_text(req.get("source_edition")) or _nonempty_text(req.get("source_revision"))):
            errors.append("source_edition or source_revision is required when public_domain is true")
    sections = req.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append("sections must be a non-empty list")
        sections = []
    section_ids: set[str] = set()
    section_lines: dict[str, list[str]] = {}
    for idx, section in enumerate(sections):
        label = f"sections[{idx}]"
        if not isinstance(section, dict):
            errors.append(f"{label} must be an object")
            continue
        extra_s = sorted(set(section) - {"section_id", "title", "lines"})
        if extra_s:
            errors.append(f"{label} unknown field(s): {extra_s}")
        sid = section.get("section_id")
        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"{label}.section_id must be non-empty")
        elif sid in section_ids:
            errors.append(f"duplicate section_id: {sid}")
        else:
            section_ids.add(sid)
        if not isinstance(section.get("title"), str) or not section["title"].strip():
            errors.append(f"{label}.title must be non-empty")
        lines = section.get("lines")
        if not isinstance(lines, list) or not lines or any(not isinstance(x, str) for x in lines):
            errors.append(f"{label}.lines must be a non-empty list of strings")
            lines = []
        elif any("\n" in x or "\r" in x for x in lines):
            errors.append(f"{label}.lines entries must be single-line strings")
        if isinstance(sid, str):
            section_lines[sid] = lines
    entries = req.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("entries must be a non-empty list")
        entries = []
    entry_ids: set[str] = set()
    entry_sections: dict[str, str] = {}
    stars_allowed = canonical_star_names()
    for idx, entry in enumerate(entries):
        label = f"entries[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        extra_e = sorted(set(entry) - {
            "entry_id", "section_id", "domain", "title", "subjects", "modality",
            "reasoning_moves", "review_status", "chart_facts", "line_spans", "quote",
            "related_entries",
        })
        if extra_e:
            errors.append(f"{label} unknown field(s): {extra_e}")
        eid = entry.get("entry_id")
        if not isinstance(eid, str) or not ENTRY_ID_RE.fullmatch(eid):
            errors.append(f"{label}.entry_id must be a non-empty safe ID")
        elif eid in entry_ids:
            errors.append(f"duplicate entry_id: {eid}")
        else:
            entry_ids.add(eid)
        sid = entry.get("section_id")
        if sid not in section_ids:
            errors.append(f"{label}.section_id must reference a section in this import")
        elif isinstance(eid, str):
            entry_sections[eid] = sid
        if entry.get("domain") not in ALLOWED_DOMAINS:
            errors.append(f"{label}.domain must be one of {sorted(ALLOWED_DOMAINS)}")
        if not isinstance(entry.get("title"), str) or not entry["title"].strip():
            errors.append(f"{label}.title must be non-empty")
        subjects = entry.get("subjects")
        if not isinstance(subjects, dict) or set(subjects) != {"stars", "palaces", "branches", "galaxy_group"}:
            errors.append(f"{label}.subjects must contain stars/palaces/branches/galaxy_group")
        else:
            for key, allowed_vals in (
                ("stars", stars_allowed), ("palaces", set(CANONICAL_PALACES)),
                ("branches", set("子丑寅卯辰巳午未申酉戌亥")),
            ):
                vals = subjects.get(key)
                if not isinstance(vals, list) or any(not isinstance(v, str) or v not in allowed_vals for v in vals):
                    errors.append(f"{label}.subjects.{key} contains invalid value(s)")
        if entry.get("modality") not in ALLOWED_MODALITIES:
            errors.append(f"{label}.modality invalid")
        moves = entry.get("reasoning_moves")
        if not isinstance(moves, list) or not moves or any(m not in ALLOWED_REASONING_MOVES for m in moves):
            errors.append(f"{label}.reasoning_moves invalid")
        if entry.get("review_status") not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{label}.review_status invalid")
        if not isinstance(entry.get("chart_facts"), list) or not entry["chart_facts"]:
            errors.append(f"{label}.chart_facts must be a non-empty list")
        spans = entry.get("line_spans")
        if not isinstance(spans, list) or not spans:
            errors.append(f"{label}.line_spans must be a non-empty list")
        else:
            n_lines = len(section_lines.get(str(sid), []))
            for sidx, span in enumerate(spans):
                if not isinstance(span, dict) or set(span) != {"line_start", "line_end"}:
                    errors.append(f"{label}.line_spans[{sidx}] expected {{line_start,line_end}}")
                    continue
                ls, le = span.get("line_start"), span.get("line_end")
                if not isinstance(ls, int) or not isinstance(le, int) or ls < 1 or le < ls or le > n_lines:
                    errors.append(f"{label}.line_spans[{sidx}] out of range 1..{n_lines}")
        if "quote" in entry and (not isinstance(entry["quote"], str) or not entry["quote"].strip()):
            errors.append(f"{label}.quote must be non-empty when provided")
        if "related_entries" in entry and (
            not isinstance(entry["related_entries"], list)
            or any(not isinstance(x, str) or not x.strip() for x in entry["related_entries"])
        ):
            errors.append(f"{label}.related_entries must be a list of strings")
    assertions = req.get("assertions", [])
    if not isinstance(assertions, list):
        errors.append("assertions must be a list when provided")
        assertions = []
    assertion_ids: set[str] = set()
    for idx, assertion in enumerate(assertions):
        label = f"assertions[{idx}]"
        if not isinstance(assertion, dict):
            errors.append(f"{label} must be an object")
            continue
        extra_a = sorted(set(assertion) - {
            "assertion_id", "entry_id", "claim_ids", "quote", "layer_scope", "conditions",
            "outcome", "modality", "review_status",
        })
        if extra_a:
            errors.append(f"{label} unknown field(s): {extra_a}")
        aid = assertion.get("assertion_id")
        if not isinstance(aid, str) or not aid.strip():
            errors.append(f"{label}.assertion_id must be non-empty")
        elif aid in assertion_ids:
            errors.append(f"duplicate assertion_id: {aid}")
        else:
            assertion_ids.add(aid)
        eid = assertion.get("entry_id")
        if eid not in entry_ids:
            errors.append(f"{label}.entry_id must reference an imported entry")
        if not isinstance(assertion.get("claim_ids"), list) or not assertion["claim_ids"]:
            errors.append(f"{label}.claim_ids must be a non-empty list")
        if not isinstance(assertion.get("quote"), str) or not assertion["quote"].strip():
            errors.append(f"{label}.quote must be non-empty")
        if not isinstance(assertion.get("layer_scope"), list) or not assertion["layer_scope"]:
            errors.append(f"{label}.layer_scope must be non-empty list")
        if not isinstance(assertion.get("conditions"), dict) or not assertion["conditions"]:
            errors.append(f"{label}.conditions must be non-empty object")
        if not isinstance(assertion.get("outcome"), dict) or not assertion["outcome"]:
            errors.append(f"{label}.outcome must be non-empty object")
        if assertion.get("modality") not in ALLOWED_MODALITIES:
            errors.append(f"{label}.modality invalid")
        if assertion.get("review_status") not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{label}.review_status invalid")
    clauses = req.get("clauses")
    if clauses is not None:
        _records, clause_errors = _normalize_imported_clauses(
            clauses, req=req, root=root, work_id=work_id, sections=sections,
        )
        errors.extend(clause_errors)
    return errors


def import_source(req: dict[str, Any], *, root: Path = ROOT, build: bool = False) -> dict[str, Any]:
    errors = validate_import_request(req, root=root)
    if errors:
        raise SourceImportError("source import validation failed: " + "; ".join(errors[:8]))
    work_id = str(req["work_id"])
    title = str(req["title"])
    author = str(req["author"])
    sections = list(req["sections"])
    entries = list(req["entries"])
    assertions = list(req.get("assertions") or [])
    kb = root / "docs/kb"
    source_rel = f"docs/kb/sources/{work_id}.txt"
    source_path = root / source_rel
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_lines: list[str] = []
    section_meta: list[dict[str, Any]] = []
    claims: list[dict[str, Any]] = []
    section_offsets: dict[str, int] = {}
    for section in sections:
        sid = str(section["section_id"])
        start_line = len(source_lines) + 1
        section_offsets[sid] = start_line - 1
        lines = list(section["lines"])
        for offset, line in enumerate(lines, 1):
            source_lines.append(line)
            claim_id = f"{work_id}-{sid}-{offset:04d}"
            claims.append({
                "claim_id": claim_id,
                "work": work_id,
                "section_id": sid,
                "block_type": "paragraph",
                "line_start": start_line + offset - 1,
                "line_end": start_line + offset - 1,
                "raw_text": line,
                "source_lines": [start_line + offset - 1],
                "source_status": "clean_text",
                "review_status": "draft",
            })
        section_meta.append({
            "section_id": sid,
            "parent_id": None,
            "title": str(section["title"]),
            "line_start": start_line,
            "line_end": start_line + len(lines) - 1,
        })
    source_path.write_text("\n".join(source_lines) + "\n", encoding="utf-8")
    meta_path = kb / "sources" / f"{work_id}.meta.yaml"
    meta_doc: dict[str, Any] = {
        "work_id": work_id,
        "title": title,
        "author": author,
        "license": str(req["license"]).strip(),
        "rights_confirmed": True,
        "source_file": source_rel,
        "notes": "BYO source imported by scripts.kb.import_source; caller confirmed rights/license.",
    }
    if "public_domain" in req:
        meta_doc["public_domain"] = bool(req["public_domain"])
    for field in PUBLIC_DOMAIN_PROVENANCE_FIELDS:
        if req.get(field) not in (None, ""):
            meta_doc[field] = req[field]
    _write_yaml(meta_path, meta_doc)
    # section tree
    tree_path = kb / "section_tree.yaml"
    tree = _load_yaml(tree_path)
    works = [w for w in (tree.get("works") or []) if w.get("work_id") != work_id]
    works.append({
        "work_id": work_id,
        "title": title,
        "author": author,
        "source_file": source_rel,
        "nodes": section_meta,
    })
    tree["schema_version"] = 1
    tree["works"] = works
    _write_yaml(tree_path, tree)
    # claims
    claims_path = kb / "claims" / f"{work_id.lower()}_claims.jsonl"
    claims_path.write_text(
        "".join(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n" for c in claims),
        encoding="utf-8",
    )
    # entries
    entry_docs = []
    for entry in entries:
        item = {
            "entry_id": entry["entry_id"],
            "work": work_id,
            "section_id": entry["section_id"],
            "domain": entry["domain"],
            "title": entry["title"],
            "subjects": entry["subjects"],
            "modality": entry["modality"],
            "reasoning_moves": entry["reasoning_moves"],
            "review_status": entry["review_status"],
            "chart_facts": entry["chart_facts"],
            "related_entries": entry.get("related_entries") or [],
            "line_spans": [
                {
                    "line_start": int(s["line_start"]) + section_offsets[str(entry["section_id"])],
                    "line_end": int(s["line_end"]) + section_offsets[str(entry["section_id"])],
                }
                for s in entry["line_spans"]
            ],
        }
        if entry.get("quote") is not None:
            item["quote"] = entry["quote"]
        entry_docs.append(item)
    entry_rel = f"entries/imported_{work_id.lower()}.yaml"
    _write_yaml(kb / "knowledge" / entry_rel, {"version": 1, "entries": entry_docs})
    manifest_path = kb / "knowledge" / "manifest.yaml"
    manifest = _load_yaml(manifest_path)
    files = list(manifest.get("files") or [])
    if entry_rel not in files:
        files.append(entry_rel)
    manifest["files"] = files
    _write_yaml(manifest_path, manifest)
    assertion_count = 0
    if assertions:
        assertion_docs = []
        for assertion in assertions:
            assertion_docs.append({
                "assertion_id": assertion["assertion_id"],
                "entry_id": assertion["entry_id"],
                "claim_ids": assertion["claim_ids"],
                "quote": assertion["quote"],
                "layer_scope": assertion["layer_scope"],
                "conditions": assertion["conditions"],
                "outcome": assertion["outcome"],
                "modality": assertion["modality"],
                "review_status": assertion["review_status"],
            })
        a_rel = f"entries/imported_{work_id.lower()}.yaml"
        _write_yaml(kb / "knowledge" / "assertions" / a_rel, {"version": 1, "assertions": assertion_docs})
        a_manifest_path = kb / "knowledge" / "assertions" / "manifest.yaml"
        a_manifest = _load_yaml(a_manifest_path)
        a_files = list(a_manifest.get("files") or [])
        if a_rel not in a_files:
            a_files.append(a_rel)
        a_manifest["files"] = a_files
        _write_yaml(a_manifest_path, a_manifest)
        assertion_count = len(assertion_docs)
    clause_count = 0
    raw_clauses = req.get("clauses")
    if raw_clauses:
        clause_records, clause_errors = _normalize_imported_clauses(
            raw_clauses, req=req, root=root, work_id=work_id, sections=sections,
        )
        if clause_errors:
            raise SourceImportError("source import validation failed: " + "; ".join(clause_errors[:8]))
        clauses_dir = kb / "clauses"
        clauses_dir.mkdir(parents=True, exist_ok=True)
        clause_rel = f"{work_id.lower()}.yaml"
        clauses_mod.write_clauses(clauses_dir / clause_rel, clause_records, work_id=work_id)
        clause_manifest_path = clauses_dir / "manifest.yaml"
        clause_manifest = _load_yaml(clause_manifest_path)
        clause_files = list(clause_manifest.get("files") or [])
        if clause_rel not in clause_files:
            clause_files.append(clause_rel)
        clause_manifest.setdefault("version", 1)
        clause_manifest.setdefault("name", "classical-clauses")
        clause_manifest.setdefault("schema_version", 1)
        clause_manifest["files"] = clause_files
        _write_yaml(clause_manifest_path, clause_manifest)
        clause_count = len(clause_records)
    built = False
    if build and root.resolve() == ROOT.resolve():
        index_mod.build_index()
        built = True
    return {
        "work_id": work_id,
        "source_file": source_rel,
        "claims": len(claims),
        "sections": len(sections),
        "entries": len(entry_docs),
        "assertions": assertion_count,
        "clauses": clause_count,
        "index_built": built,
        "license": str(req["license"]).strip(),
        "rights_confirmed": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import BYO licensed/own source into the knowledge base")
    parser.add_argument("--input-file", default=None)
    parser.add_argument("--input-json", default=None)
    parser.add_argument("--no-build", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.input_file:
            req = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
        elif args.input_json:
            req = json.loads(args.input_json)
        else:
            req = json.loads(sys.stdin.read())
        result = import_source(req, build=not args.no_build)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
