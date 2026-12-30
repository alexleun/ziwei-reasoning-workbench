"""Classical clause decomposition layer: schema, validation, coverage and packet.

Clauses are a derived, draft analytical layer over exact public-domain source
claims.  They never replace source texts, claims, entries, assertions or rules.
Every clause quote must be an exact (whitespace-normalized) substring of its
referenced claim, and every line anchor must match that claim.
"""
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

from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_MODALITIES,
    collect_predicates,
    fact_domain,
    validate_condition,
)
from scripts.kb.common import ROOT, normalize_text

CLAUSES_DIR = ROOT / "docs/kb/clauses"
DEFAULT_KB_DIR = ROOT / "docs/kb"
DEFAULT_REVIEWS_DIR = ROOT / "docs/kb/reviews"
COVERAGE_PATH = CLAUSES_DIR / "coverage.json"

SCHEMA_VERSION = 1
ALLOWED_CLAUSE_KEYS = {
    "clause_id", "work", "section_id", "claim_id", "quote",
    "line_start", "line_end", "source_url", "source_revision",
    "subject", "condition_text", "condition_expr", "outcome_text",
    "outcome_tags", "modality", "polarity", "caveats", "notes",
    "review_status", "semantic_review", "assertion_ids", "rule_ids",
    "review_record_id",
}
REQUIRED_CLAUSE_KEYS = ALLOWED_CLAUSE_KEYS - {
    "assertion_ids", "rule_ids", "review_record_id",
}
OPTIONAL_CLAUSE_KEYS = {"assertion_ids", "rule_ids", "review_record_id"}
SUBJECT_KEYS = {"stars", "palaces", "sihua", "layer_scope"}
SIHUA_TYPES = {"化祿", "化權", "化科", "化忌"}
CLAUSE_REVIEW_STATUSES = {"draft", "needs_review", "reviewed", "rejected"}
ALLOWED_POLARITIES = {"positive", "negative", "neutral", "caveat", "mixed"}
ALLOWED_SEMANTIC_REVIEW_STATUSES = {"accepted", "rejected", "needs_review"}
ALLOWED_REVIEWER_TYPES = {"agent", "human", "owner"}
FORBIDDEN_CLAUSE_KEYS = {
    "verdict", "destiny", "exact_prediction", "prediction_accuracy",
    "accuracy", "hit_rate", "fixed_destiny", "learned_weights",
}
FORBIDDEN_CLAUSE_TEXT = (
    "prediction accuracy", "hit rate", "hit-rate", "fixed destiny",
    "learned weights", "命中率", "固定宿命", "必然宿命", "預測準確率",
)
CORE_CLAUSE_FIELDS = (
    "clause_id", "work", "section_id", "claim_id", "quote",
    "line_start", "line_end", "source_url", "source_revision",
    "subject", "condition_text", "condition_expr", "outcome_text",
    "outcome_tags", "modality", "polarity", "caveats", "notes",
)
URL_RE = re.compile(r"^https?://\S+$")


class ClauseError(RuntimeError):
    """Raised for malformed clause data or clause-layer operations."""


class ClauseValidationError(ClauseError):
    """Raised when clause records fail deterministic validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__(f"classical clause validation failed ({len(errors)} error(s)): " + "; ".join(errors[:8]))


def canonical_hash(obj: Any) -> str:
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clause_core(clause: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(clause.get(key)) for key in CORE_CLAUSE_FIELDS if key in clause}


def clause_content_hash(clause: dict[str, Any]) -> str:
    return canonical_hash(clause_core(clause))


def _read_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _clauses_root(directory: Path | str | None = None) -> Path:
    return Path(directory) if directory is not None else CLAUSES_DIR


def load_clause_manifest(directory: Path | str | None = None) -> dict[str, Any]:
    root = _clauses_root(directory)
    path = root / "manifest.yaml"
    if not path.exists():
        return {"version": 1, "schema_version": SCHEMA_VERSION, "files": []}
    doc = _read_yaml(path)
    if not isinstance(doc, dict):
        raise ClauseError("clause manifest must be a mapping")
    return doc


def load_clauses(directory: Path | str | None = None) -> list[dict[str, Any]]:
    """Load all clause records from manifest-listed files, sorted by clause_id."""
    root = _clauses_root(directory)
    manifest = load_clause_manifest(root)
    files = manifest.get("files")
    if files is None:
        raise ClauseError("clause manifest: files must be a list")
    if not isinstance(files, list):
        raise ClauseError("clause manifest: files must be a list")
    clauses: list[dict[str, Any]] = []
    for rel in files:
        path = root / str(rel)
        if not path.exists():
            raise ClauseError(f"clause file not found: {path}")
        doc = _read_yaml(path)
        if not isinstance(doc, dict) or not isinstance(doc.get("clauses"), list):
            raise ClauseError(f"{rel}: expected mapping with clauses list")
        for item in doc["clauses"]:
            if not isinstance(item, dict):
                raise ClauseError(f"{rel}: each clause must be a mapping")
            clauses.append(copy.deepcopy(item))
    clauses.sort(key=lambda c: str(c.get("clause_id") or ""))
    return clauses


def _canonical_lists(clause: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(clause)
    if isinstance(out.get("subject"), dict):
        for key in ("stars", "palaces", "sihua", "layer_scope"):
            if isinstance(out["subject"].get(key), list):
                out["subject"][key] = sorted({str(x) for x in out["subject"][key] if str(x)})
    for key in ("outcome_tags", "caveats", "assertion_ids", "rule_ids"):
        if isinstance(out.get(key), list):
            deduped = sorted({str(x) for x in out[key] if str(x)})
            out[key] = deduped
    return out


def dump_clauses_yaml(clauses: list[dict[str, Any]], *, work_id: str | None = None) -> str:
    """Serialize clause records deterministically (sorted by clause_id)."""
    records = [_canonical_lists(c) for c in sorted(clauses, key=lambda c: str(c.get("clause_id") or ""))]
    doc: dict[str, Any] = {"version": SCHEMA_VERSION}
    if work_id:
        doc["work_id"] = work_id
    doc["clauses"] = records
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000)


def write_clauses(path: Path | str, clauses: list[dict[str, Any]], *, work_id: str | None = None) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump_clauses_yaml(clauses, work_id=work_id), encoding="utf-8")


# ---------------------------------------------------------------------------
# Validation context and rules
# ---------------------------------------------------------------------------


def _load_claims_by_id(kb_dir: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    claims: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    claims_dir = kb_dir / "claims"
    if not claims_dir.exists():
        return claims, [f"claims directory not found: {claims_dir}"]
    for path in sorted(claims_dir.glob("*.jsonl")):
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path.name}:{line_no}: invalid JSON: {exc}")
                continue
            if not isinstance(rec, dict) or not rec.get("claim_id"):
                errors.append(f"{path.name}:{line_no}: claim missing claim_id")
                continue
            cid = str(rec["claim_id"])
            if cid in claims:
                errors.append(f"duplicate claim_id across claim files: {cid}")
                continue
            claims[cid] = rec
    return claims, errors


def _load_sections(kb_dir: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    path = kb_dir / "section_tree.yaml"
    if not path.exists():
        return {}, [f"section tree not found: {path}"]
    tree = _read_yaml(path)
    if not isinstance(tree, dict):
        return {}, ["section_tree.yaml must be a mapping"]
    sections: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for work in tree.get("works") or []:
        if not isinstance(work, dict):
            continue
        wid = str(work.get("work_id") or "")
        for node in work.get("nodes") or []:
            if not isinstance(node, dict) or not node.get("section_id"):
                continue
            sid = str(node["section_id"])
            if sid in sections:
                errors.append(f"duplicate section_id in section_tree.yaml: {sid}")
                continue
            sections[sid] = {
                "work": wid,
                "title": str(node.get("title") or ""),
                "line_start": str(node.get("line_start")),
                "line_end": str(node.get("line_end")),
            }
    return sections, errors


def _load_source_meta(kb_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    sources_dir = kb_dir / "sources"
    if not sources_dir.exists():
        return out
    for path in sorted(sources_dir.glob("*.meta.yaml")):
        doc = _read_yaml(path)
        if isinstance(doc, dict):
            wid = doc.get("work_id") or path.name.replace(".meta.yaml", "")
            out[str(wid)] = doc
    return out


def _load_target_ids(kb_dir: Path) -> tuple[set[str], set[str]]:
    assertion_ids: set[str] = set()
    rule_ids: set[str] = set()
    adir = kb_dir / "knowledge/assertions"
    amanifest = adir / "manifest.yaml"
    if amanifest.exists():
        doc = _read_yaml(amanifest)
        for rel in (doc.get("files") or []) if isinstance(doc, dict) else []:
            path = adir / str(rel)
            if not path.exists():
                continue
            data = _read_yaml(path)
            if isinstance(data, dict):
                for item in data.get("assertions") or []:
                    if isinstance(item, dict) and item.get("assertion_id"):
                        assertion_ids.add(str(item["assertion_id"]))
    rdir = kb_dir / "rules/inference"
    for path in sorted(rdir.glob("*.yaml")) if rdir.exists() else []:
        if path.name in {"sources.yaml"}:
            continue
        data = _read_yaml(path)
        if isinstance(data, dict):
            for item in data.get("rules") or []:
                if isinstance(item, dict) and item.get("rule_id"):
                    rule_ids.add(str(item["rule_id"]))
    return assertion_ids, rule_ids


def _load_review_records(reviews_dir: Path | None) -> list[dict[str, Any]]:
    if reviews_dir is None or not reviews_dir.exists():
        return []
    from scripts.kb import review as review_mod

    try:
        return review_mod.load_review_records(str(reviews_dir))
    except Exception:  # noqa: BLE001
        return []


def _approved_clause_reviews(
    clause_id: str,
    content_hash: str,
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    approved: list[dict[str, Any]] = []
    errors: list[str] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        for target in rec.get("targets") or []:
            if not isinstance(target, dict):
                continue
            if str(target.get("kind")) != "clause" or str(target.get("id")) != clause_id:
                continue
            if str(target.get("content_hash")) != content_hash:
                continue
            if rec.get("decision") != "approved":
                errors.append(
                    f"{clause_id}: review {rec.get('review_id')} is not approved"
                )
                continue
            reviewer = rec.get("reviewer")
            reviewer_type = rec.get("reviewer_type")
            if not isinstance(reviewer, str) or not reviewer.strip():
                errors.append(f"{clause_id}: review {rec.get('review_id')} missing reviewer")
                continue
            if reviewer_type not in ALLOWED_REVIEWER_TYPES:
                errors.append(
                    f"{clause_id}: review {rec.get('review_id')} reviewer_type must be one of "
                    f"{sorted(ALLOWED_REVIEWER_TYPES)}"
                )
                continue
            if reviewer_type not in {"human", "owner"}:
                errors.append(
                    f"{clause_id}: review {rec.get('review_id')} reviewer_type={reviewer_type!r} "
                    "cannot mark a clause reviewed; human or owner review is required"
                )
                continue
            approved.append(rec)
    return approved, errors


def _validate_source_meta(
    clause: dict[str, Any],
    meta: dict[str, Any] | None,
    errors: list[str],
) -> None:
    cid = str(clause.get("clause_id") or "clause")
    url = clause.get("source_url")
    if not isinstance(url, str) or not URL_RE.match(url.strip()):
        errors.append(f"{cid}: source_url must be a non-empty http(s) URL")
    elif isinstance(meta, dict):
        pages = meta.get("source_pages")
        if isinstance(pages, list) and pages and url not in {str(p) for p in pages}:
            errors.append(f"{cid}: source_url is not listed in source metadata source_pages")
    rev = clause.get("source_revision")
    if not isinstance(rev, str) and not isinstance(rev, int):
        errors.append(f"{cid}: source_revision must be a non-empty string/integer")
        return
    if isinstance(rev, bool) or str(rev).strip() == "":
        errors.append(f"{cid}: source_revision must be non-empty")
        return
    if isinstance(meta, dict):
        revisions = meta.get("source_revisions")
        if isinstance(revisions, dict) and revisions:
            allowed_revs = {str(v) for v in revisions.values()}
            if str(rev) not in allowed_revs:
                errors.append(f"{cid}: source_revision {rev!r} is not listed in source metadata")
            sid = str(clause.get("section_id") or "")
            volume_key = {"V1": "卷一", "V2": "卷二", "V3": "卷三"}.get(sid[:2])
            if volume_key and volume_key in revisions and str(revisions[volume_key]) != str(rev):
                errors.append(
                    f"{cid}: source_revision {rev!r} does not match {volume_key} revision "
                    f"{revisions[volume_key]!r}"
                )
        elif isinstance(revisions, list) and revisions:
            if str(rev) not in {str(v) for v in revisions}:
                errors.append(f"{cid}: source_revision {rev!r} is not listed in source metadata")


def _validate_string_list(
    value: Any,
    *,
    label: str,
    field: str,
    errors: list[str],
    allow_empty: bool = False,
    allowed: set[str] | None = None,
) -> list[str]:
    if not isinstance(value, list):
        errors.append(f"{label}: {field} must be a list")
        return []
    if not allow_empty and not value:
        errors.append(f"{label}: {field} must be non-empty")
    out: list[str] = []
    for idx, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{label}: {field}[{idx}] must be a non-empty string")
            continue
        if allowed is not None and item not in allowed:
            errors.append(f"{label}: {field}[{idx}] invalid value {item!r}")
            continue
        out.append(item)
    if len(out) != len(set(out)):
        errors.append(f"{label}: {field} contains duplicates")
    return out


def validate_clause_record(
    clause: Any,
    *,
    claims_by_id: dict[str, dict[str, Any]],
    sections: dict[str, dict[str, str]],
    source_meta: dict[str, dict[str, Any]],
    assertion_ids: set[str],
    rule_ids: set[str],
    review_records: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    if not isinstance(clause, dict):
        return ["clause must be a mapping"]
    cid = str(clause.get("clause_id") or "clause")
    for key in sorted(FORBIDDEN_CLAUSE_KEYS):
        if key in clause:
            errors.append(f"{cid}: forbidden fixed-prediction/expert-claim field {key!r}")
    extra = sorted(set(clause) - ALLOWED_CLAUSE_KEYS)
    if extra:
        errors.append(f"{cid}: unknown keys {extra}")
    for key in sorted(REQUIRED_CLAUSE_KEYS):
        if key not in clause:
            errors.append(f"{cid}: missing required field {key}")
            continue
        val = clause.get(key)
        if key in {"condition_expr", "condition_text", "outcome_text"}:
            if key != "condition_expr" and (not isinstance(val, str) or not val.strip()):
                errors.append(f"{cid}: {key} must be a non-empty string")
        elif key == "caveats":
            continue
        elif val in (None, "", []):
            errors.append(f"{cid}: missing/empty required field {key}")

    if not isinstance(clause.get("clause_id"), str) or not clause["clause_id"].strip():
        errors.append(f"{cid}: clause_id must be a non-empty string")
        return errors
    clause_id = clause["clause_id"]
    if not clause_id.startswith("CL-"):
        errors.append(f"{clause_id}: clause_id must start with 'CL-'")
    if not isinstance(clause.get("work"), str) or not clause["work"].strip():
        errors.append(f"{clause_id}: work must be non-empty")
        return errors
    work = clause["work"]
    section_id = clause.get("section_id")
    claim_id = clause.get("claim_id")
    if not isinstance(section_id, str) or not section_id.strip():
        errors.append(f"{clause_id}: section_id must be non-empty")
        return errors
    if not isinstance(claim_id, str) or not claim_id.strip():
        errors.append(f"{clause_id}: claim_id must be non-empty")
        return errors
    section = sections.get(section_id)
    if section is None:
        errors.append(f"{clause_id}: section_id not found in section_tree.yaml: {section_id}")
    elif section["work"] != work:
        errors.append(f"{clause_id}: section {section_id} belongs to work {section['work']}, not {work}")
    claim = claims_by_id.get(claim_id)
    if claim is None:
        errors.append(f"{clause_id}: claim_id not found: {claim_id}")
    else:
        if str(claim.get("work") or "") != work:
            errors.append(f"{clause_id}: claim {claim_id} belongs to work {claim.get('work')!r}, not {work!r}")
        if str(claim.get("section_id") or "") != section_id:
            errors.append(
                f"{clause_id}: claim {claim_id} belongs to section {claim.get('section_id')!r}, not {section_id!r}"
            )
        quote = clause.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"{clause_id}: quote must be a non-empty exact substring of the claim")
        elif normalize_text(quote) not in normalize_text(str(claim.get("raw_text") or "")):
            errors.append(f"{clause_id}: quote is not an exact substring of claim {claim_id}")
        ls, le = clause.get("line_start"), clause.get("line_end")
        if (
            isinstance(ls, bool) or isinstance(le, bool)
            or not isinstance(ls, int) or not isinstance(le, int)
            or ls < 1 or le < ls
        ):
            errors.append(f"{clause_id}: invalid line anchors {ls!r}-{le!r}")
        elif ls != claim.get("line_start") or le != claim.get("line_end"):
            errors.append(
                f"{clause_id}: line anchors {ls}-{le} do not match claim {claim_id} "
                f"lines {claim.get('line_start')}-{claim.get('line_end')}"
            )
    _validate_source_meta(clause, source_meta.get(work), errors)

    subject = clause.get("subject")
    if not isinstance(subject, dict):
        errors.append(f"{clause_id}: subject must be a mapping")
    else:
        extra_s = sorted(set(subject) - SUBJECT_KEYS)
        missing_s = sorted(SUBJECT_KEYS - set(subject))
        if extra_s:
            errors.append(f"{clause_id}: subject unknown keys {extra_s}")
        if missing_s:
            errors.append(f"{clause_id}: subject missing keys {missing_s}")
        from scripts.kb.entries import CANONICAL_PALACES, canonical_star_names

        stars_allowed = set(canonical_star_names()) - SIHUA_TYPES
        _validate_string_list(
            subject.get("stars"), label=clause_id, field="subject.stars",
            errors=errors, allow_empty=True, allowed=stars_allowed,
        )
        _validate_string_list(
            subject.get("palaces"), label=clause_id, field="subject.palaces",
            errors=errors, allow_empty=True, allowed=set(CANONICAL_PALACES),
        )
        _validate_string_list(
            subject.get("sihua"), label=clause_id, field="subject.sihua",
            errors=errors, allow_empty=True, allowed=SIHUA_TYPES,
        )
        layers = _validate_string_list(
            subject.get("layer_scope"), label=clause_id, field="subject.layer_scope",
            errors=errors, allow_empty=False, allowed=set(ALLOWED_LAYER_SCOPES),
        )
        if not layers and isinstance(subject.get("layer_scope"), list):
            errors.append(f"{clause_id}: subject.layer_scope must contain at least one allowed layer")

    condition_expr = clause.get("condition_expr")
    if condition_expr is not None:
        cond_errors = validate_condition(condition_expr)
        for err in cond_errors:
            errors.append(f"{clause_id}: condition_expr {err}")
        for pred in collect_predicates(condition_expr):
            if isinstance(pred, dict) and fact_domain(pred.get("fact")) is None:
                errors.append(f"{clause_id}: condition_expr uses unknown fact path {pred.get('fact')!r}")

    if clause.get("modality") not in ALLOWED_MODALITIES:
        errors.append(f"{clause_id}: invalid modality {clause.get('modality')!r}")
    if clause.get("polarity") not in ALLOWED_POLARITIES:
        errors.append(f"{clause_id}: invalid polarity {clause.get('polarity')!r}")
    _validate_string_list(
        clause.get("outcome_tags"), label=clause_id, field="outcome_tags",
        errors=errors, allow_empty=False,
    )
    _validate_string_list(
        clause.get("caveats"), label=clause_id, field="caveats",
        errors=errors, allow_empty=True,
    )

    outcome_text = clause.get("outcome_text")
    notes = clause.get("notes")
    if isinstance(notes, str) and not notes.strip():
        errors.append(f"{clause_id}: notes must be non-empty")
    for field in ("condition_text", "outcome_text", "notes"):
        text = clause.get(field)
        if isinstance(text, str):
            lowered = text.lower()
            for term in FORBIDDEN_CLAUSE_TEXT:
                if term in lowered:
                    errors.append(f"{clause_id}: {field} contains forbidden claim term {term!r}")

    review_status = clause.get("review_status")
    if review_status not in CLAUSE_REVIEW_STATUSES:
        errors.append(f"{clause_id}: invalid review_status {review_status!r}")
    semantic_review = clause.get("semantic_review")
    if not isinstance(semantic_review, dict):
        errors.append(f"{clause_id}: semantic_review must be a mapping")
    else:
        extra_sr = sorted(set(semantic_review) - {"status", "note", "reviewer_type"})
        if extra_sr:
            errors.append(f"{clause_id}: semantic_review unknown keys {extra_sr}")
        sr_status = semantic_review.get("status")
        if sr_status not in ALLOWED_SEMANTIC_REVIEW_STATUSES:
            errors.append(
                f"{clause_id}: semantic_review.status invalid {sr_status!r}; "
                f"expected one of {sorted(ALLOWED_SEMANTIC_REVIEW_STATUSES)}"
            )
        if not isinstance(semantic_review.get("note"), str) or not semantic_review["note"].strip():
            errors.append(f"{clause_id}: semantic_review.note must be non-empty")
        if "reviewer_type" in semantic_review and semantic_review["reviewer_type"] not in ALLOWED_REVIEWER_TYPES:
            errors.append(f"{clause_id}: semantic_review.reviewer_type invalid")
        if review_status == "reviewed" and sr_status != "accepted":
            errors.append(f"{clause_id}: review_status=reviewed requires semantic_review.status=accepted")
        if review_status == "rejected" and sr_status != "rejected":
            errors.append(f"{clause_id}: review_status=rejected requires semantic_review.status=rejected")

    clause_assertions = _validate_string_list(
        clause.get("assertion_ids", []), label=clause_id, field="assertion_ids",
        errors=errors, allow_empty=True,
    )
    clause_rules = _validate_string_list(
        clause.get("rule_ids", []), label=clause_id, field="rule_ids",
        errors=errors, allow_empty=True,
    )
    for aid in clause_assertions:
        if aid not in assertion_ids:
            errors.append(f"{clause_id}: assertion_ids references unknown assertion {aid}")
    for rid in clause_rules:
        if rid not in rule_ids:
            errors.append(f"{clause_id}: rule_ids references unknown rule {rid}")

    review_record_id = clause.get("review_record_id")
    if review_record_id is not None:
        if not isinstance(review_record_id, str) or not review_record_id.strip():
            errors.append(f"{clause_id}: review_record_id must be a non-empty string when provided")
    if review_status == "reviewed":
        approved, review_errors = _approved_clause_reviews(
            clause_id, clause_content_hash(clause), review_records,
        )
        errors.extend(review_errors)
        if not approved:
            errors.append(
                f"{clause_id}: reviewed status requires an approved hash-bound review record "
                "with matching content_hash and reviewer_type human/owner"
            )
        elif isinstance(review_record_id, str) and review_record_id.strip():
            approved_ids = {str(rec.get("review_id")) for rec in approved}
            if review_record_id not in approved_ids:
                errors.append(
                    f"{clause_id}: review_record_id {review_record_id!r} is not an approved "
                    "matching clause review record"
                )
        elif len(approved) and not review_record_id:
            errors.append(f"{clause_id}: reviewed status requires review_record_id")
    if review_status == "rejected" or (
        isinstance(semantic_review, dict) and semantic_review.get("status") == "rejected"
    ):
        if clause_assertions or clause_rules:
            errors.append(f"{clause_id}: rejected clause must not be linked as positive support in assertion_ids/rule_ids")
    return errors


def _context(
    *,
    kb_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    review_records: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    base = Path(kb_dir) if kb_dir is not None else DEFAULT_KB_DIR
    claims, claim_errors = _load_claims_by_id(base)
    sections, section_errors = _load_sections(base)
    assertion_ids, rule_ids = _load_target_ids(base)
    source_meta = _load_source_meta(base)
    records = (
        list(review_records)
        if review_records is not None
        else _load_review_records(Path(reviews_dir) if reviews_dir is not None else base / "reviews")
    )
    return {
        "claims_by_id": claims,
        "sections": sections,
        "source_meta": source_meta,
        "assertion_ids": assertion_ids,
        "rule_ids": rule_ids,
        "review_records": records,
        "kb_dir": base,
    }, claim_errors + section_errors


def validate_clauses(
    clauses: list[dict[str, Any]] | None = None,
    *,
    clause_dir: Path | str | None = None,
    kb_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    review_records: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    try:
        records = list(clauses) if clauses is not None else load_clauses(clause_dir)
    except Exception as exc:  # noqa: BLE001
        return [f"cannot load clauses: {exc}"]
    if not records:
        return ["clauses: no clause records found"]
    ctx, ctx_errors = _context(
        kb_dir=kb_dir, reviews_dir=reviews_dir, review_records=review_records,
    )
    errors.extend(ctx_errors)
    seen_ids: set[str] = set()
    for idx, clause in enumerate(records):
        if isinstance(clause, dict):
            cid = str(clause.get("clause_id") or f"clauses[{idx}]")
            if cid in seen_ids:
                errors.append(f"{cid}: duplicate clause_id")
            seen_ids.add(cid)
        errors.extend(validate_clause_record(
            clause,
            claims_by_id=ctx["claims_by_id"],
            sections=ctx["sections"],
            source_meta=ctx["source_meta"],
            assertion_ids=ctx["assertion_ids"],
            rule_ids=ctx["rule_ids"],
            review_records=ctx["review_records"],
        ))
    return errors


# ---------------------------------------------------------------------------
# Coverage and review packet
# ---------------------------------------------------------------------------


def build_coverage(
    clauses: list[dict[str, Any]] | None = None,
    *,
    clause_dir: Path | str | None = None,
    kb_dir: Path | str | None = None,
) -> dict[str, Any]:
    records = list(clauses) if clauses is not None else load_clauses(clause_dir)
    base = Path(kb_dir) if kb_dir is not None else DEFAULT_KB_DIR
    claims, _ = _load_claims_by_id(base)
    sections, _ = _load_sections(base)
    assertion_ids, rule_ids = _load_target_ids(base)

    claims_by_section: Counter[str] = Counter()
    claims_by_work: Counter[str] = Counter()
    for claim in claims.values():
        sid = str(claim.get("section_id") or "")
        wid = str(claim.get("work") or "")
        claims_by_section[sid] += 1
        claims_by_work[wid] += 1
    clauses_by_section: Counter[str] = Counter()
    clauses_by_work: Counter[str] = Counter()
    status_by_section: dict[str, Counter[str]] = {}
    status_by_work: dict[str, Counter[str]] = {}
    section_linked_assertions: dict[str, set[str]] = {}
    section_linked_rules: dict[str, set[str]] = {}
    orphan_links: list[dict[str, str]] = []
    semantic_status: Counter[str] = Counter()
    condition_expr_count = 0
    linked_clause_count = 0
    work_condition_counts: Counter[str] = Counter()
    work_linked_counts: Counter[str] = Counter()
    work_orphan_counts: Counter[str] = Counter()
    for clause in records:
        if not isinstance(clause, dict):
            continue
        sid = str(clause.get("section_id") or "")
        wid = str(clause.get("work") or "")
        status = str(clause.get("review_status") or "draft")
        clauses_by_section[sid] += 1
        clauses_by_work[wid] += 1
        status_by_section.setdefault(sid, Counter())[status] += 1
        status_by_work.setdefault(wid, Counter())[status] += 1
        sr = clause.get("semantic_review") if isinstance(clause.get("semantic_review"), dict) else {}
        semantic_status[str(sr.get("status") or "unknown")] += 1
        if clause.get("condition_expr") is not None:
            condition_expr_count += 1
            work_condition_counts[wid] += 1
        linked_a = [str(x) for x in (clause.get("assertion_ids") or [])]
        linked_r = [str(x) for x in (clause.get("rule_ids") or [])]
        if linked_a or linked_r:
            linked_clause_count += 1
            work_linked_counts[wid] += 1
        for aid in linked_a:
            section_linked_assertions.setdefault(sid, set()).add(aid)
            if aid not in assertion_ids:
                orphan_links.append({
                    "clause_id": str(clause.get("clause_id")), "kind": "assertion", "id": aid,
                })
                work_orphan_counts[wid] += 1
        for rid in linked_r:
            section_linked_rules.setdefault(sid, set()).add(rid)
            if rid not in rule_ids:
                orphan_links.append({
                    "clause_id": str(clause.get("clause_id")), "kind": "rule", "id": rid,
                })
                work_orphan_counts[wid] += 1

    source_meta = _load_source_meta(base)
    public_domain_works = {
        wid for wid, meta in source_meta.items()
        if meta.get("public_domain") is True
        or "public domain" in str(meta.get("license") or "").lower()
    }
    clause_scope_works = set(clauses_by_work) | public_domain_works
    by_work: dict[str, Any] = {}
    works = sorted({w for w in claims_by_work} | {w for w in clauses_by_work} | public_domain_works)
    for wid in works:
        sec_ids = sorted(
            sid for sid, meta in sections.items() if meta.get("work") == wid
        )
        uncovered_ids = [sid for sid in sec_ids if clauses_by_section.get(sid, 0) == 0]
        covered_count = len(sec_ids) - len(uncovered_ids)
        by_work[wid] = {
            "claims_total": int(claims_by_work.get(wid, 0)),
            "clauses": int(clauses_by_work.get(wid, 0)),
            "sections_total": len(sec_ids),
            "sections_covered": covered_count,
            "sections_covered_ratio": round(covered_count / len(sec_ids), 4) if sec_ids else 0.0,
            "uncovered_sections": uncovered_ids,
            "condition_expr_count": int(work_condition_counts.get(wid, 0)),
            "linked_clause_count": int(work_linked_counts.get(wid, 0)),
            "unlinked_clause_count": int(clauses_by_work.get(wid, 0)) - int(work_linked_counts.get(wid, 0)),
            "orphan_link_count": int(work_orphan_counts.get(wid, 0)),
            "by_review_status": {k: int(v) for k, v in sorted(status_by_work.get(wid, Counter()).items())},
        }
    by_section: dict[str, Any] = {}
    sections_without_clauses: list[dict[str, Any]] = []
    for sid in sorted(sections):
        meta = sections[sid]
        count = int(clauses_by_section.get(sid, 0))
        entry = {
            "work": meta["work"],
            "title": meta["title"],
            "claims_total": int(claims_by_section.get(sid, 0)),
            "clauses": count,
            "by_review_status": {k: int(v) for k, v in sorted(status_by_section.get(sid, Counter()).items())},
            "linked_assertion_ids": sorted(section_linked_assertions.get(sid, set())),
            "linked_rule_ids": sorted(section_linked_rules.get(sid, set())),
        }
        by_section[sid] = entry
        if count == 0 and meta.get("work") in clause_scope_works:
            sections_without_clauses.append({
                "work": meta["work"], "section_id": sid, "title": meta["title"],
                "claims_total": int(claims_by_section.get(sid, 0)),
            })
    scope_section_ids = [
        sid for sid, meta in sections.items()
        if meta.get("work") in clause_scope_works
    ]
    covered_scope_sections = sum(1 for sid in scope_section_ids if clauses_by_section.get(sid, 0) > 0)
    return {
        "schema_version": SCHEMA_VERSION,
        "total_clauses": len(records),
        "by_work": by_work,
        "by_section": by_section,
        "review_status_counts": {
            k: int(v) for k, v in sorted(Counter(
                str(c.get("review_status") or "draft") for c in records if isinstance(c, dict)
            ).items())
        },
        "semantic_review_status_counts": {k: int(v) for k, v in sorted(semantic_status.items())},
        "condition_expr_count": condition_expr_count,
        "linked_clause_count": linked_clause_count,
        "unlinked_clause_count": len(records) - linked_clause_count,
        "orphan_links": sorted(orphan_links, key=lambda x: (x["clause_id"], x["kind"], x["id"])),
        "sections_without_clauses": sections_without_clauses,
        "uncovered_section_count": len(sections_without_clauses),
        "section_coverage_ratio": (
            round(covered_scope_sections / len(scope_section_ids), 4) if scope_section_ids else 0.0
        ),
        "policy": (
            "Coverage visibility only; draft clauses are not reviewed evidence or expert truth, "
            "and unlinked/uncovered sections are source gaps rather than absence of classical relevance."
        ),
    }


def write_coverage(
    path: Path | str | None = None,
    *,
    clauses: list[dict[str, Any]] | None = None,
    clause_dir: Path | str | None = None,
    kb_dir: Path | str | None = None,
) -> dict[str, Any]:
    coverage = build_coverage(clauses, clause_dir=clause_dir, kb_dir=kb_dir)
    target = Path(path) if path is not None else COVERAGE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return coverage


def build_review_packet(
    *,
    clause_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    write: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    clauses = load_clauses(clause_dir)
    targets: list[dict[str, Any]] = []
    for clause in sorted(clauses, key=lambda c: str(c.get("clause_id") or "")):
        targets.append({
            "kind": "clause",
            "id": clause.get("clause_id"),
            "work": clause.get("work"),
            "section_id": clause.get("section_id"),
            "claim_id": clause.get("claim_id"),
            "content_hash": clause_content_hash(clause),
            "clause": clause_core(clause),
            "source_anchor": {
                k: clause.get(k) for k in (
                    "claim_id", "line_start", "line_end", "source_url", "source_revision",
                )
            },
            "linked_assertion_ids": sorted(str(x) for x in (clause.get("assertion_ids") or [])),
            "linked_rule_ids": sorted(str(x) for x in (clause.get("rule_ids") or [])),
            "checklist": [
                "quote 必須逐字存在於 claim 原文，不能改寫或捏造",
                "line_start/line_end 與 claim/source 行號一致",
                "condition_text/outcome_text 區分原文與 paraphrase，caveats 保留古說限制",
                "condition_expr（如有）fact path/operator 與原文條件一致",
                "subject 星曜/宮位/四化/layer_scope 與原文段落一致",
                "semantic_review、source attribution 與 draft/reviewed 狀態一致",
            ],
            "review_status": clause.get("review_status", "draft"),
        })
    records = _load_review_records(Path(reviews_dir) if reviews_dir is not None else DEFAULT_REVIEWS_DIR)
    relevant = [
        rec for rec in records
        if isinstance(rec, dict)
        and any(
            isinstance(t, dict) and t.get("kind") == "clause"
            for t in (rec.get("targets") or [])
        )
    ]
    target_hashes = {str(t["id"]): str(t["content_hash"]) for t in targets}
    approved: set[str] = set()
    rejected: set[str] = set()
    for rec in relevant:
        for target in rec.get("targets") or []:
            if not isinstance(target, dict) or target.get("kind") != "clause":
                continue
            tid = str(target.get("id"))
            if tid not in target_hashes or str(target.get("content_hash")) != target_hashes[tid]:
                continue
            if rec.get("decision") == "approved":
                approved.add(tid)
            elif rec.get("decision") == "rejected":
                rejected.add(tid)
    status_counts = Counter(str(c.get("review_status") or "draft") for c in clauses)
    packet = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "targets": targets,
    }
    summary = {
        "schema_version": 1,
        "packet_version": "0.1.0",
        "target_count": len(targets),
        "record_count": len(relevant),
        "approved_record_count": sum(1 for r in relevant if r.get("decision") == "approved"),
        "rejected_record_count": sum(1 for r in relevant if r.get("decision") == "rejected"),
        "approved_target_count": len(approved),
        "rejected_target_count": len(rejected),
        "pending_target_count": len(target_hashes) - len(approved | rejected),
        "reviewed_target_count": sum(1 for c in clauses if c.get("review_status") == "reviewed"),
        "review_status_counts": {k: int(status_counts[k]) for k in sorted(status_counts)},
        "packet_hash": canonical_hash(packet),
    }
    if write:
        root = Path(reviews_dir) if reviews_dir is not None else DEFAULT_REVIEWS_DIR
        manifest = _read_yaml(root / "manifest.yaml") if (root / "manifest.yaml").exists() else {}
        packet_name = str((manifest or {}).get("clause_packet") or "clause-packet.json")
        summary_name = str((manifest or {}).get("clause_summary") or "clause-summary.json")
        root.mkdir(parents=True, exist_ok=True)
        (root / packet_name).write_text(
            json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        (root / summary_name).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return packet, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classical clause decomposition layer")
    sub = parser.add_subparsers(dest="command", required=True)
    p_val = sub.add_parser("validate")
    p_val.add_argument("--clauses-dir", default=None)
    p_sum = sub.add_parser("coverage")
    p_sum.add_argument("--clauses-dir", default=None)
    p_sum.add_argument("--write", action="store_true")
    p_sum.add_argument("--output", default=None)
    p_pkt = sub.add_parser("packet")
    p_pkt.add_argument("--clauses-dir", default=None)
    p_pkt.add_argument("--reviews-dir", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            errors = validate_clauses(clause_dir=args.clauses_dir)
            if errors:
                print(f"classical clauses invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors[:40]:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("classical clauses valid")
            return 0
        if args.command == "coverage":
            if args.write or args.output:
                cov = write_coverage(args.output, clause_dir=args.clauses_dir)
            else:
                cov = build_coverage(clause_dir=args.clauses_dir)
            print(json.dumps(cov, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "packet":
            _packet, summary = build_review_packet(
                clause_dir=args.clauses_dir, reviews_dir=args.reviews_dir, write=True,
            )
            print("clause review packet built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
