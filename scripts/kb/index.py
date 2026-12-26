"""Normalized deterministic SQLite derived index for curated knowledge and rules."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
INDEX_DIR = ROOT / "docs/kb/index"
DB_PATH = INDEX_DIR / "knowledge.sqlite"
SUMMARY_PATH = INDEX_DIR / "summary.json"
SCHEMA_VERSION = 4
INDEX_VERSION = "2.2.0"
RETIRED_JSONL_BYTES = {
    "knowledge/catalog.jsonl": 6061599,
    "knowledge/assertions/catalog.jsonl": 267544,
    "total": 6329143,
}
RETIRED_CATALOG_PATHS = (
    ROOT / "docs/kb/knowledge/catalog.jsonl",
    ROOT / "docs/kb/knowledge/assertions/catalog.jsonl",
)


class KnowledgeIndexError(RuntimeError):
    """Raised for missing, corrupt, stale or invalid knowledge index operation."""


TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "claims": (
        "claim_id", "work", "section_id", "block_type", "page_start", "page_end",
        "line_start", "line_end", "raw_text", "source_lines_json", "source_status",
        "review_status", "transcription_file", "transcription_line_start",
        "transcription_line_end", "printed_page_start", "printed_page_end",
    ),
    "entries": (
        "entry_id", "work", "section_id", "domain", "title", "modality",
        "reasoning_moves_json", "review_status", "chart_facts_json",
        "line_spans_json", "quote", "subjects_json", "provenance_json",
        "observation_descriptors_json",
    ),
    "entry_claims": ("entry_id", "claim_id", "ordinal"),
    "entry_subjects": ("entry_id", "kind", "value"),
    "entry_relations": ("entry_id", "related_entry_id"),
    "assertions": (
        "assertion_id", "entry_id", "layer_scope_json", "conditions_json",
        "outcome_json", "modality", "review_status", "quote", "provenance_json",
        "observation_expectations_json",
    ),
    "assertion_claims": ("assertion_id", "claim_id", "ordinal"),
    "rules": (
        "rule_id", "description", "topic", "rule_kind", "layer_scope_json",
        "reasoning_moves_json", "modality", "condition_json", "conclusion_json",
        "source_json", "knowledge_refs_json", "review_status",
    ),
    "rule_assertions": ("rule_id", "assertion_id"),
    "clauses": (
        "clause_id", "work", "section_id", "claim_id", "quote", "line_start",
        "line_end", "source_url", "source_revision", "subject_json",
        "condition_text", "condition_expr_json", "outcome_text",
        "outcome_tags_json", "modality", "polarity", "caveats_json", "notes",
        "review_status", "semantic_review_json", "assertion_ids_json",
        "rule_ids_json", "review_record_id",
    ),
    "clause_claims": ("clause_id", "claim_id"),
    "clause_assertions": ("clause_id", "assertion_id"),
    "clause_rules": ("clause_id", "rule_id"),
    "review_records": (
        "review_id", "reviewer", "reviewed_at", "decision", "notes",
        "checks_json", "review_mode", "review_provenance_json",
    ),
    "review_targets": ("review_id", "kind", "target_id", "content_hash"),
}
TABLE_ORDER = tuple(TABLE_COLUMNS)
PRIMARY_ORDER: dict[str, tuple[str, ...]] = {
    "claims": ("claim_id",),
    "entries": ("entry_id",),
    "entry_claims": ("entry_id", "claim_id"),
    "entry_subjects": ("entry_id", "kind", "value"),
    "entry_relations": ("entry_id", "related_entry_id"),
    "assertions": ("assertion_id",),
    "assertion_claims": ("assertion_id", "claim_id"),
    "rules": ("rule_id",),
    "rule_assertions": ("rule_id", "assertion_id"),
    "clauses": (
        "clause_id", "work", "section_id", "claim_id", "quote", "line_start",
        "line_end", "source_url", "source_revision", "subject_json",
        "condition_text", "condition_expr_json", "outcome_text",
        "outcome_tags_json", "modality", "polarity", "caveats_json", "notes",
        "review_status", "semantic_review_json", "assertion_ids_json",
        "rule_ids_json", "review_record_id",
    ),
    "clause_claims": ("clause_id", "claim_id"),
    "clause_assertions": ("clause_id", "assertion_id"),
    "clause_rules": ("clause_id", "rule_id"),
    "review_records": ("review_id",),
    "review_targets": ("review_id", "kind", "target_id"),
}

SCHEMA_SQL = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY,
    work TEXT NOT NULL,
    section_id TEXT NOT NULL,
    block_type TEXT,
    page_start INTEGER,
    page_end INTEGER,
    line_start INTEGER,
    line_end INTEGER,
    raw_text TEXT NOT NULL,
    source_lines_json TEXT NOT NULL,
    source_status TEXT,
    review_status TEXT,
    transcription_file TEXT,
    transcription_line_start INTEGER,
    transcription_line_end INTEGER,
    printed_page_start INTEGER,
    printed_page_end INTEGER
);
CREATE TABLE entries (
    entry_id TEXT PRIMARY KEY,
    work TEXT NOT NULL,
    section_id TEXT NOT NULL,
    domain TEXT NOT NULL,
    title TEXT NOT NULL,
    modality TEXT,
    reasoning_moves_json TEXT NOT NULL,
    review_status TEXT NOT NULL,
    chart_facts_json TEXT NOT NULL,
    line_spans_json TEXT,
    quote TEXT,
    subjects_json TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    observation_descriptors_json TEXT
);
CREATE TABLE entry_claims (
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    PRIMARY KEY (entry_id, claim_id)
) WITHOUT ROWID;
CREATE TABLE entry_subjects (
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (entry_id, kind, value)
) WITHOUT ROWID;
CREATE TABLE entry_relations (
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    related_entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    PRIMARY KEY (entry_id, related_entry_id)
) WITHOUT ROWID;
CREATE TABLE assertions (
    assertion_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    layer_scope_json TEXT NOT NULL,
    conditions_json TEXT NOT NULL,
    outcome_json TEXT NOT NULL,
    modality TEXT,
    review_status TEXT NOT NULL,
    quote TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    observation_expectations_json TEXT
);
CREATE TABLE assertion_claims (
    assertion_id TEXT NOT NULL REFERENCES assertions(assertion_id) ON DELETE CASCADE,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    PRIMARY KEY (assertion_id, claim_id)
) WITHOUT ROWID;
CREATE TABLE rules (
    rule_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    topic TEXT NOT NULL,
    rule_kind TEXT,
    layer_scope_json TEXT NOT NULL,
    reasoning_moves_json TEXT NOT NULL,
    modality TEXT,
    condition_json TEXT NOT NULL,
    conclusion_json TEXT NOT NULL,
    source_json TEXT NOT NULL,
    knowledge_refs_json TEXT,
    review_status TEXT NOT NULL
);
CREATE TABLE rule_assertions (
    rule_id TEXT NOT NULL REFERENCES rules(rule_id) ON DELETE CASCADE,
    assertion_id TEXT NOT NULL REFERENCES assertions(assertion_id) ON DELETE CASCADE,
    PRIMARY KEY (rule_id, assertion_id)
) WITHOUT ROWID;
CREATE TABLE clauses (
    clause_id TEXT PRIMARY KEY,
    work TEXT NOT NULL,
    section_id TEXT NOT NULL,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    quote TEXT NOT NULL,
    line_start INTEGER,
    line_end INTEGER,
    source_url TEXT,
    source_revision TEXT,
    subject_json TEXT NOT NULL,
    condition_text TEXT,
    condition_expr_json TEXT,
    outcome_text TEXT NOT NULL,
    outcome_tags_json TEXT NOT NULL,
    modality TEXT,
    polarity TEXT,
    caveats_json TEXT NOT NULL,
    notes TEXT,
    review_status TEXT NOT NULL,
    semantic_review_json TEXT NOT NULL,
    assertion_ids_json TEXT NOT NULL,
    rule_ids_json TEXT NOT NULL,
    review_record_id TEXT
);
CREATE TABLE clause_claims (
    clause_id TEXT NOT NULL REFERENCES clauses(clause_id) ON DELETE CASCADE,
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    PRIMARY KEY (clause_id, claim_id)
) WITHOUT ROWID;
CREATE TABLE clause_assertions (
    clause_id TEXT NOT NULL REFERENCES clauses(clause_id) ON DELETE CASCADE,
    assertion_id TEXT NOT NULL REFERENCES assertions(assertion_id) ON DELETE CASCADE,
    PRIMARY KEY (clause_id, assertion_id)
) WITHOUT ROWID;
CREATE TABLE clause_rules (
    clause_id TEXT NOT NULL REFERENCES clauses(clause_id) ON DELETE CASCADE,
    rule_id TEXT NOT NULL REFERENCES rules(rule_id) ON DELETE CASCADE,
    PRIMARY KEY (clause_id, rule_id)
) WITHOUT ROWID;
CREATE TABLE review_records (
    review_id TEXT PRIMARY KEY,
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    decision TEXT NOT NULL,
    notes TEXT NOT NULL,
    checks_json TEXT NOT NULL,
    review_mode TEXT,
    review_provenance_json TEXT
);
CREATE TABLE review_targets (
    review_id TEXT NOT NULL REFERENCES review_records(review_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    PRIMARY KEY (review_id, kind, target_id)
) WITHOUT ROWID;
CREATE INDEX idx_entries_work ON entries(work);
CREATE INDEX idx_entries_section ON entries(section_id);
CREATE INDEX idx_entries_domain ON entries(domain);
CREATE INDEX idx_entry_subjects_kind_value ON entry_subjects(kind, value);
CREATE INDEX idx_assertions_entry ON assertions(entry_id);
CREATE INDEX idx_rule_assertions_assertion ON rule_assertions(assertion_id);
CREATE INDEX idx_review_targets_target ON review_targets(kind, target_id);
CREATE INDEX idx_clauses_work ON clauses(work);
CREATE INDEX idx_clauses_section ON clauses(section_id);
CREATE INDEX idx_clauses_claim ON clauses(claim_id);
CREATE INDEX idx_clause_assertions_assertion ON clause_assertions(assertion_id);
CREATE INDEX idx_clause_rules_rule ON clause_rules(rule_id);
CREATE VIEW related_entries AS
SELECT entry_id, related_entry_id FROM entry_relations;
"""
REQUIRED_INDEXES = {
    "idx_entries_work", "idx_entries_section", "idx_entries_domain",
    "idx_entry_subjects_kind_value", "idx_assertions_entry",
    "idx_rule_assertions_assertion", "idx_review_targets_target",
    "idx_clauses_work", "idx_clauses_section", "idx_clauses_claim",
    "idx_clause_assertions_assertion", "idx_clause_rules_rule",
}


def _j(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve()))
    except Exception:  # noqa: BLE001
        return str(path)


def _hash_files(paths: list[Path]) -> str:
    existing = sorted({p.resolve() for p in paths if p.exists()}, key=_rel)
    digest = hashlib.sha256()
    for path in existing:
        digest.update(_rel(path).encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _manifest_files(directory: Path, manifest_name: str, subfield: str) -> list[Path]:
    manifest_path = directory / manifest_name
    paths = [manifest_path]
    if manifest_path.exists():
        try:
            doc = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001
            doc = {}
        if isinstance(doc, dict) and isinstance(doc.get(subfield), list):
            for rel in doc[subfield]:
                paths.append(directory / str(rel))
    return paths


def _source_file_groups(
    *,
    knowledge_dir: Path | str | None = None,
    assertions_dir: Path | str | None = None,
    ruleset_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    clauses_dir: Path | str | None = None,
) -> dict[str, list[Path]]:
    kdir = Path(knowledge_dir) if knowledge_dir is not None else ROOT / "docs/kb/knowledge"
    adir = Path(assertions_dir) if assertions_dir is not None else ROOT / "docs/kb/knowledge/assertions"
    rdir = Path(ruleset_dir) if ruleset_dir is not None else ROOT / "docs/kb/rules/inference"
    vdir = Path(reviews_dir) if reviews_dir is not None else ROOT / "docs/kb/reviews"
    cdir = Path(clauses_dir) if clauses_dir is not None else ROOT / "docs/kb/clauses"
    claims_paths = sorted((ROOT / "docs/kb/claims").glob("*.jsonl"))
    section_paths = [ROOT / "docs/kb/section_tree.yaml"]
    entry_paths = _manifest_files(kdir, "manifest.yaml", "files")
    assertion_paths = _manifest_files(adir, "manifest.yaml", "files")
    rules_paths = _manifest_files(rdir, "manifest.yaml", "files")
    clause_paths = _manifest_files(cdir, "manifest.yaml", "files")
    rules_paths.append(rdir / "manifest.yaml")
    review_manifest = vdir / "manifest.yaml"
    review_paths = [review_manifest]
    if review_manifest.exists():
        try:
            rdoc = yaml.safe_load(review_manifest.read_text(encoding="utf-8")) or {}
            rec_dir = vdir / str((rdoc or {}).get("records_dir") or "records")
        except Exception:  # noqa: BLE001
            rec_dir = vdir / "records"
    else:
        rec_dir = vdir / "records"
    if rec_dir.exists():
        review_paths.extend(sorted(rec_dir.glob("*.yaml")))
    review_paths.append(vdir / "remediation-notes.yaml")
    return {
        "section_tree": section_paths,
        "claims": claims_paths,
        "entries": entry_paths,
        "assertions": assertion_paths,
        "rules": rules_paths,
        "clauses": clause_paths,
        "reviews": review_paths,
    }


def compute_source_hashes(
    *,
    knowledge_dir: Path | str | None = None,
    assertions_dir: Path | str | None = None,
    ruleset_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    clauses_dir: Path | str | None = None,
) -> dict[str, str]:
    groups = _source_file_groups(
        knowledge_dir=knowledge_dir, assertions_dir=assertions_dir,
        ruleset_dir=ruleset_dir, reviews_dir=reviews_dir, clauses_dir=clauses_dir,
    )
    return {name: _hash_files(paths) for name, paths in groups.items()}


def _collect_data(
    *,
    knowledge_dir: Path | str | None = None,
    assertions_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    ruleset_dir: Path | str | None = None,
    clauses_dir: Path | str | None = None,
) -> dict[str, Any]:
    from scripts.inference import ruleset as ruleset_mod
    from scripts.kb import assertions as assertions_mod
    from scripts.kb import clauses as clauses_mod
    from scripts.kb import entries as entries_mod
    from scripts.kb import review as review_mod

    manifest, entries_list, _coverage = entries_mod.load_curated(knowledge_dir)
    entries_catalog, errors = entries_mod._build_entry_records(entries_list, manifest)
    if errors:
        raise KnowledgeIndexError("curated entry build failed: " + "; ".join(errors[:5]))
    entries_by_id = {str(e["entry_id"]): e for e in entries_catalog}

    claims_by_id: dict[str, dict[str, Any]] = {}
    for work in entries_mod.allowed_works():
        for claim in entries_mod.load_work_claims(work):
            if isinstance(claim, dict) and claim.get("claim_id"):
                claims_by_id[str(claim["claim_id"])] = claim
    for entry in entries_catalog:
        for passage in entry.get("passages") or []:
            cid = str(passage.get("claim_id"))
            if cid not in claims_by_id:
                claims_by_id[cid] = {
                    "claim_id": cid,
                    "work": entry.get("work"),
                    "section_id": entry.get("section_id"),
                    "block_type": passage.get("block_type"),
                    "page_start": passage.get("page_start"),
                    "page_end": passage.get("page_end"),
                    "line_start": passage.get("line_start"),
                    "line_end": passage.get("line_end"),
                    "raw_text": passage.get("raw_text"),
                    "source_lines": passage.get("source_lines"),
                    "source_status": passage.get("source_status"),
                    "review_status": passage.get("review_status"),
                    **{k: passage.get(k) for k in (
                        "transcription_file", "transcription_line_start", "transcription_line_end",
                        "printed_page_start", "printed_page_end",
                    ) if k in passage},
                }

    a_manifest, assertions_list = assertions_mod.load_curated_assertions(assertions_dir)
    assertions_catalog = assertions_mod.build_assertion_catalog(
        assertions_list, entries_by_id, a_manifest
    )
    try:
        ruleset = ruleset_mod.load_ruleset(ruleset_dir)
        rules = [r for r in ruleset.rules if isinstance(r, dict)]
        ruleset_version = ruleset.manifest.get("ruleset_version")
    except Exception as exc:  # noqa: BLE001
        rdir = Path(ruleset_dir) if ruleset_dir is not None else ROOT / "docs/kb/rules/inference"
        if "compiled_rules.yaml" in str(exc) and not (rdir / "compiled_rules.yaml").exists():
            # Clean-output bootstrap before `assertions compile` regenerates compiled_rules.yaml.
            manifest_doc = yaml.safe_load((rdir / "manifest.yaml").read_text(encoding="utf-8")) or {}
            seed_doc = yaml.safe_load((rdir / "rules.yaml").read_text(encoding="utf-8")) or {}
            rules = [r for r in (seed_doc.get("rules") or []) if isinstance(r, dict)]
            ruleset_version = manifest_doc.get("ruleset_version")
        else:
            raise
    records = review_mod.load_review_records(reviews_dir)
    clause_records = clauses_mod.load_clauses(clauses_dir)
    clause_errors = clauses_mod.validate_clauses(clause_records)
    if clause_errors:
        raise KnowledgeIndexError("classical clause validation failed: " + "; ".join(clause_errors[:5]))

    rows: dict[str, list[tuple[Any, ...]]] = {name: [] for name in TABLE_ORDER}
    for cid in sorted(claims_by_id):
        c = claims_by_id[cid]
        rows["claims"].append((
            cid, str(c.get("work") or ""), str(c.get("section_id") or ""),
            c.get("block_type"), c.get("page_start"), c.get("page_end"),
            c.get("line_start"), c.get("line_end"), str(c.get("raw_text") or ""),
            _j(c.get("source_lines")), c.get("source_status"), c.get("review_status"),
            c.get("transcription_file"), c.get("transcription_line_start"),
            c.get("transcription_line_end"), c.get("printed_page_start"),
            c.get("printed_page_end"),
        ))
    for entry in sorted(entries_catalog, key=lambda e: str(e.get("entry_id"))):
        eid = str(entry["entry_id"])
        rows["entries"].append((
            eid, str(entry.get("work") or ""), str(entry.get("section_id") or ""),
            str(entry.get("domain") or ""), str(entry.get("title") or ""),
            entry.get("modality"), _j(entry.get("reasoning_moves") or []),
            str(entry.get("review_status") or "draft"), _j(entry.get("chart_facts") or []),
            _j(entry["line_spans"]) if "line_spans" in entry else None,
            entry.get("quote"), _j(entry.get("subjects") or {}),
            _j(entry.get("provenance") or {}),
            _j(entry["observation_descriptors"]) if "observation_descriptors" in entry else None,
        ))
        for ordinal, passage in enumerate(entry.get("passages") or [], 1):
            cid = str(passage.get("claim_id"))
            rows["entry_claims"].append((eid, cid, ordinal))
        subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
        for group, kind in (("stars", "star"), ("palaces", "palace"), ("branches", "branch")):
            for value in sorted({str(v) for v in (subjects.get(group) or []) if str(v)}):
                rows["entry_subjects"].append((eid, kind, value))
        for related in sorted({str(v) for v in (entry.get("related_entries") or []) if str(v)}):
            rows["entry_relations"].append((eid, related))
    for record in sorted(assertions_catalog, key=lambda r: str(r.get("assertion_id"))):
        aid = str(record["assertion_id"])
        rows["assertions"].append((
            aid, str(record.get("entry_id") or ""), _j(record.get("layer_scope") or []),
            _j(record.get("conditions")), _j(record.get("outcome")),
            record.get("modality"), str(record.get("review_status") or "draft"),
            str(record.get("quote") or ""), _j(record.get("provenance") or {}),
            _j(record["observation_expectations"]) if "observation_expectations" in record else None,
        ))
        for ordinal, cid in enumerate(record.get("claim_ids") or [], 1):
            rows["assertion_claims"].append((aid, str(cid), ordinal))
    for rule in sorted(rules, key=lambda r: str(r.get("rule_id"))):
        rid = str(rule["rule_id"])
        rows["rules"].append((
            rid, str(rule.get("description") or ""), str(rule.get("topic") or ""),
            rule.get("rule_kind"), _j(rule.get("layer_scope") or []),
            _j(rule.get("reasoning_moves") or []), rule.get("modality"),
            _j(rule.get("condition")), _j(rule.get("conclusion")),
            _j(rule.get("source") or []),
            _j(rule["knowledge_refs"]) if "knowledge_refs" in rule else None,
            str(rule.get("review_status") or "draft"),
        ))
        for ref in rule.get("knowledge_refs") or []:
            if isinstance(ref, dict) and ref.get("assertion_id"):
                rows["rule_assertions"].append((rid, str(ref["assertion_id"])))
    for clause in sorted(clause_records, key=lambda c: str(c.get("clause_id"))):
        cid = str(clause.get("clause_id"))
        rows["clauses"].append((
            cid, str(clause.get("work") or ""), str(clause.get("section_id") or ""),
            str(clause.get("claim_id") or ""), str(clause.get("quote") or ""),
            clause.get("line_start"), clause.get("line_end"),
            clause.get("source_url"), str(clause.get("source_revision")),
            _j(clause.get("subject") or {}), clause.get("condition_text"),
            _j(clause["condition_expr"]) if clause.get("condition_expr") is not None else None,
            str(clause.get("outcome_text") or ""), _j(clause.get("outcome_tags") or []),
            clause.get("modality"), clause.get("polarity"),
            _j(clause.get("caveats") or []), clause.get("notes"),
            str(clause.get("review_status") or "draft"),
            _j(clause.get("semantic_review") or {}),
            _j(clause.get("assertion_ids") or []), _j(clause.get("rule_ids") or []),
            clause.get("review_record_id"),
        ))
        rows["clause_claims"].append((cid, str(clause.get("claim_id") or "")))
        for aid in sorted({str(x) for x in (clause.get("assertion_ids") or []) if str(x)}):
            rows["clause_assertions"].append((cid, aid))
        for rid in sorted({str(x) for x in (clause.get("rule_ids") or []) if str(x)}):
            rows["clause_rules"].append((cid, rid))
    for rec in sorted(records, key=lambda r: str(r.get("review_id"))):
        rid = str(rec.get("review_id"))
        rows["review_records"].append((
            rid, str(rec.get("reviewer") or ""), str(rec.get("reviewed_at") or ""),
            str(rec.get("decision") or ""), str(rec.get("notes") or ""),
            _j(rec.get("checks") or []),
            rec.get("review_mode") if isinstance(rec.get("review_mode"), str) else None,
            _j(rec.get("review_provenance")) if rec.get("review_provenance") is not None else None,
        ))
        for target in sorted(
            [t for t in (rec.get("targets") or []) if isinstance(t, dict)],
            key=lambda t: (str(t.get("kind") or ""), str(t.get("id") or "")),
        ):
            rows["review_targets"].append((
                rid, str(target.get("kind") or ""), str(target.get("id") or ""),
                str(target.get("content_hash") or ""),
            ))
    for name in rows:
        if name in {"entry_claims", "assertion_claims"}:
            continue
        rows[name].sort()
    rows["entry_claims"].sort(key=lambda r: (r[0], r[2]))
    rows["assertion_claims"].sort(key=lambda r: (r[0], r[2]))
    rows["rule_assertions"] = sorted(set(rows["rule_assertions"]))
    rows["clause_claims"].sort()
    rows["clause_assertions"] = sorted(set(rows["clause_assertions"]))
    rows["clause_rules"] = sorted(set(rows["clause_rules"]))
    meta = {
        "schema_version": str(SCHEMA_VERSION),
        "index_version": INDEX_VERSION,
        "knowledge_schema_version": str(manifest.get("schema_version")),
        "knowledge_version": str(manifest.get("knowledge_version")),
        "assertion_schema_version": str(a_manifest.get("assertion_schema_version")),
        "assertion_version": str(a_manifest.get("assertion_version")),
        "ruleset_version": str(ruleset_version),
        "retired_jsonl_bytes_json": _j(RETIRED_JSONL_BYTES),
    }
    return {"rows": rows, "meta": meta}


def _connect_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _meta_dict(con: sqlite3.Connection) -> dict[str, str]:
    try:
        return {str(k): str(v) for k, v in con.execute("SELECT key, value FROM meta").fetchall()}
    except sqlite3.DatabaseError as exc:
        raise KnowledgeIndexError(f"knowledge index meta unreadable: {exc}") from exc


def _table_rows_for_hash(con: sqlite3.Connection, table: str) -> list[list[Any]]:
    cols = TABLE_COLUMNS[table]
    order = ", ".join(PRIMARY_ORDER[table])
    query = f"SELECT {', '.join(cols)} FROM {table} ORDER BY {order}"
    return [list(row) for row in con.execute(query).fetchall()]


def _logical_content_hash(con: sqlite3.Connection) -> str:
    payload = {table: _table_rows_for_hash(con, table) for table in TABLE_ORDER}
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    return digest.hexdigest()


def _actual_counts(con: sqlite3.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in TABLE_ORDER:
        counts[table] = int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return counts


def _serialize_summary(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _summary_from_parts(meta: dict[str, str], counts: dict[str, int], db_path: Path, db_bytes: int) -> dict[str, Any]:
    try:
        retired = json.loads(meta.get("retired_jsonl_bytes_json") or "{}")
    except Exception:  # noqa: BLE001
        retired = {}
    source_hashes = {
        key.split("source_hash:", 1)[1]: value
        for key, value in meta.items()
        if key.startswith("source_hash:")
    }
    try:
        db_display = str(db_path.resolve().relative_to(ROOT.resolve()))
    except Exception:  # noqa: BLE001
        db_display = str(db_path)
    return {
        "schema_version": int(meta.get("schema_version") or 0),
        "index_version": meta.get("index_version"),
        "db_path": db_display,
        "db_bytes": int(db_bytes),
        "retired_jsonl_bytes": retired,
        "smaller_than_retired_jsonl": bool(retired.get("total") and db_bytes < int(retired["total"])),
        "content_hash": meta.get("content_hash"),
        "source_hashes": {k: source_hashes[k] for k in sorted(source_hashes)},
        "knowledge_version": meta.get("knowledge_version"),
        "assertion_version": meta.get("assertion_version"),
        "ruleset_version": meta.get("ruleset_version"),
        "table_counts": {t: int(counts.get(t, 0)) for t in TABLE_ORDER},
        "counts": {
            "entries": int(counts.get("entries", 0)),
            "claims": int(counts.get("claims", 0)),
            "entry_claims": int(counts.get("entry_claims", 0)),
            "entry_subjects": int(counts.get("entry_subjects", 0)),
            "entry_relations": int(counts.get("entry_relations", 0)),
            "assertions": int(counts.get("assertions", 0)),
            "assertion_claims": int(counts.get("assertion_claims", 0)),
            "rules": int(counts.get("rules", 0)),
            "rule_assertions": int(counts.get("rule_assertions", 0)),
            "clauses": int(counts.get("clauses", 0)),
            "clause_claims": int(counts.get("clause_claims", 0)),
            "clause_assertions": int(counts.get("clause_assertions", 0)),
            "clause_rules": int(counts.get("clause_rules", 0)),
            "review_records": int(counts.get("review_records", 0)),
            "review_targets": int(counts.get("review_targets", 0)),
        },
    }


def build_index(
    *,
    db_path: Path | str | None = None,
    summary_path: Path | str | None = None,
    knowledge_dir: Path | str | None = None,
    assertions_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    ruleset_dir: Path | str | None = None,
    clauses_dir: Path | str | None = None,
) -> dict[str, Any]:
    default_db = db_path is None
    db = Path(db_path) if db_path is not None else DB_PATH
    summary_file = Path(summary_path) if summary_path is not None else (SUMMARY_PATH if default_db else db.with_name("summary.json"))
    db.parent.mkdir(parents=True, exist_ok=True)
    summary_file.parent.mkdir(parents=True, exist_ok=True)
    data = _collect_data(
        knowledge_dir=knowledge_dir, assertions_dir=assertions_dir,
        reviews_dir=reviews_dir, ruleset_dir=ruleset_dir, clauses_dir=clauses_dir,
    )
    rows = data["rows"]
    meta = dict(data["meta"])
    source_hashes = compute_source_hashes(
        knowledge_dir=knowledge_dir, assertions_dir=assertions_dir,
        ruleset_dir=ruleset_dir, reviews_dir=reviews_dir, clauses_dir=clauses_dir,
    )
    for key, value in source_hashes.items():
        meta[f"source_hash:{key}"] = value

    tmp = db.with_name(db.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    try:
        con.execute("PRAGMA page_size=4096")
        con.execute("PRAGMA auto_vacuum=NONE")
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA synchronous=OFF")
        con.execute("PRAGMA temp_store=MEMORY")
        con.executescript(SCHEMA_SQL)
        con.execute("BEGIN IMMEDIATE")
        for table in TABLE_ORDER:
            cols = TABLE_COLUMNS[table]
            placeholders = ", ".join("?" for _ in cols)
            sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
            con.executemany(sql, rows[table])
        counts = _actual_counts(con)
        meta["counts_json"] = _j(counts)
        meta["content_hash"] = _logical_content_hash(con)
        for key in sorted(meta):
            con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (key, meta[key]))
        con.commit()
        final_meta = _meta_dict(con)
    finally:
        con.close()
    os.replace(tmp, db)
    journal = tmp.with_name(tmp.name + "-journal")
    if journal.exists():
        journal.unlink()
    db_bytes = db.stat().st_size
    summary = _summary_from_parts(final_meta, counts, db, db_bytes)
    summary_file.write_text(_serialize_summary(summary), encoding="utf-8")
    _clear_loader_caches()
    return summary


def validate_index(
    db_path: Path | str | None = None,
    *,
    summary_path: Path | str | None = None,
    check_summary: bool = True,
    check_sources: bool = True,
    knowledge_dir: Path | str | None = None,
    assertions_dir: Path | str | None = None,
    reviews_dir: Path | str | None = None,
    ruleset_dir: Path | str | None = None,
    clauses_dir: Path | str | None = None,
) -> list[str]:
    default_db = db_path is None
    db = Path(db_path) if db_path is not None else DB_PATH
    summary_file = Path(summary_path) if summary_path is not None else (SUMMARY_PATH if default_db else db.with_name("summary.json"))
    if not db.exists():
        return [f"knowledge index missing: {db}"]
    errors: list[str] = []
    try:
        con = _connect_readonly(db)
    except Exception as exc:  # noqa: BLE001
        return [f"knowledge index cannot be opened: {db}: {exc}"]
    try:
        try:
            meta = _meta_dict(con)
        except KnowledgeIndexError as exc:
            return [str(exc)]
        if meta.get("schema_version") != str(SCHEMA_VERSION):
            errors.append(
                f"knowledge index schema_version mismatch: expected {SCHEMA_VERSION}, got {meta.get('schema_version')!r}"
            )
        if meta.get("index_version") != INDEX_VERSION:
            errors.append(
                f"knowledge index index_version mismatch: expected {INDEX_VERSION}, got {meta.get('index_version')!r}"
            )
        objects = {
            str(row[0])
            for row in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','index','view')").fetchall()
        }
        missing_tables = sorted((set(TABLE_ORDER) | {"meta"}) - objects)
        if missing_tables:
            errors.append(f"knowledge index missing tables/views: {missing_tables}")
            return errors
        if "related_entries" not in objects:
            errors.append("knowledge index missing related_entries view")
        missing_indexes = sorted(REQUIRED_INDEXES - objects)
        if missing_indexes:
            errors.append(f"knowledge index missing indexes: {missing_indexes}")
        try:
            fk_rows = con.execute("PRAGMA foreign_key_check").fetchall()
        except sqlite3.DatabaseError as exc:
            errors.append(f"knowledge index foreign_key_check failed: {exc}")
            fk_rows = []
        for row in fk_rows:
            errors.append(f"knowledge index foreign key violation: table={row[0]} rowid={row[1]} parent={row[2]} fkid={row[3]}")
        try:
            counts = _actual_counts(con)
            for table in TABLE_ORDER:
                stored = json.loads(meta.get("counts_json") or "{}").get(table)
                if stored != counts[table]:
                    errors.append(
                        f"knowledge index table count mismatch: {table} meta={stored} actual={counts[table]}"
                    )
            claim_rows = int(con.execute("SELECT COUNT(*) FROM claims").fetchone()[0])
            distinct_claim_ids = int(con.execute("SELECT COUNT(DISTINCT claim_id) FROM claims").fetchone()[0])
            if claim_rows != distinct_claim_ids:
                errors.append(
                    f"knowledge index claims duplicate claim_id rows: total={claim_rows} distinct={distinct_claim_ids}"
                )
            actual_hash = _logical_content_hash(con)
        except sqlite3.DatabaseError as exc:
            errors.append(f"knowledge index integrity query failed: {exc}")
            actual_hash = None
        if actual_hash is not None and meta.get("content_hash") != actual_hash:
            errors.append(
                f"knowledge index content_hash mismatch: meta={meta.get('content_hash')} actual={actual_hash}"
            )
        if check_sources:
            current = compute_source_hashes(
                knowledge_dir=knowledge_dir, assertions_dir=assertions_dir,
                ruleset_dir=ruleset_dir, reviews_dir=reviews_dir, clauses_dir=clauses_dir,
            )
            for key, expected in current.items():
                stored = meta.get(f"source_hash:{key}")
                if stored != expected:
                    errors.append(
                        f"knowledge index stale source hash: {key} meta={stored} current={expected}"
                    )
        if check_summary:
            if not summary_file.exists():
                errors.append(f"knowledge index summary missing: {summary_file}")
            else:
                try:
                    db_bytes = db.stat().st_size
                    expected_summary = _summary_from_parts(meta, counts, db, db_bytes)
                    actual_summary = json.loads(summary_file.read_text(encoding="utf-8"))
                    if actual_summary != expected_summary:
                        errors.append("knowledge index summary.json is out of date; run scripts.kb.index build")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"knowledge index summary unreadable: {exc}")
    finally:
        con.close()
    return errors


_READY_CACHE: dict[str, tuple[tuple[Any, ...], bool]] = {}


def _source_stat_signature() -> tuple[Any, ...]:
    groups = _source_file_groups()
    items: list[tuple[str, int, int] | tuple[str, None, None]] = []
    for name in sorted(groups):
        for path in sorted(set(groups[name]), key=_rel):
            if path.exists():
                st = path.stat()
                items.append((f"{name}:{_rel(path)}", st.st_mtime_ns, st.st_size))
            else:
                items.append((f"{name}:{_rel(path)}", None, None))
    return tuple(items)


def ensure_index_ready(db_path: Path | str | None = None) -> Path:
    db = Path(db_path) if db_path is not None else DB_PATH
    if not db.exists():
        raise KnowledgeIndexError(f"knowledge index missing: {db}")
    st = db.stat()
    cache_key = str(db.resolve())
    signature = (
        (st.st_mtime_ns, st.st_size),
        _source_stat_signature() if db_path is None else (),
    )
    cached = _READY_CACHE.get(cache_key)
    if cached and cached[0] == signature and cached[1]:
        return db
    errors = validate_index(db_path=db, check_summary=False, check_sources=True)
    if errors:
        _READY_CACHE.pop(cache_key, None)
        raise KnowledgeIndexError("; ".join(errors[:5]))
    _READY_CACHE[cache_key] = (signature, True)
    return db


def _clear_loader_caches() -> None:
    _READY_CACHE.clear()
    for attr in ("_INDEX_ENTRIES_CACHE", "_INDEX_ASSERTIONS_CACHE", "_INDEX_RULES_CACHE", "_INDEX_CLAUSES_CACHE"):
        globals().pop(attr, None)
    engine_mod = sys.modules.get("scripts.inference.engine")
    if engine_mod is not None:
        for attr in ("_knowledge_catalogs", "_knowledge_catalogs_for_key"):
            fn = getattr(engine_mod, attr, None)
            if fn is not None and hasattr(fn, "cache_clear"):
                fn.cache_clear()
    ruleset_mod = sys.modules.get("scripts.inference.ruleset")
    if ruleset_mod is not None:
        for attr in ("_knowledge_ref_index", "_knowledge_ref_index_for_key"):
            fn = getattr(ruleset_mod, attr, None)
            if fn is not None and hasattr(fn, "cache_clear"):
                fn.cache_clear()
    consult_mod = sys.modules.get("scripts.kb.consult")
    if consult_mod is not None:
        for attr in ("_load_entries_catalog_for_key", "_load_assertions_catalog_for_key"):
            fn = getattr(consult_mod, attr, None)
            if fn is not None and hasattr(fn, "cache_clear"):
                fn.cache_clear()


def _cached_load(kind: str, loader):
    db = ensure_index_ready()
    st = db.stat()
    key = (str(db.resolve()), st.st_mtime_ns, st.st_size)
    cache_name = f"_INDEX_{kind.upper()}_CACHE"
    cached = globals().get(cache_name)
    if cached and cached[0] == key:
        return cached[1]
    value = loader(db)
    globals()[cache_name] = (key, value)
    return value


def _claim_passage(row: tuple[Any, ...]) -> dict[str, Any]:
    out = {
        "claim_id": row[0],
        "raw_text": row[1],
        "block_type": row[2],
        "page_start": row[3],
        "page_end": row[4],
        "line_start": row[5],
        "line_end": row[6],
        "source_lines": json.loads(row[7]),
        "source_status": row[8],
        "review_status": row[9],
    }
    if len(row) > 14:
        for key, val in (
            ("transcription_file", row[10]),
            ("transcription_line_start", row[11]),
            ("transcription_line_end", row[12]),
            ("printed_page_start", row[13]),
            ("printed_page_end", row[14]),
        ):
            if val is not None:
                out[key] = val
    return out


def _load_entries(db: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(db)
    try:
        meta = _meta_dict(con)
        passages: dict[str, list[dict[str, Any]]] = {}
        rows = con.execute(
            "SELECT ec.entry_id, c.claim_id, c.raw_text, c.block_type, c.page_start, "
            "c.page_end, c.line_start, c.line_end, c.source_lines_json, c.source_status, "
            "c.review_status, c.transcription_file, c.transcription_line_start, "
            "c.transcription_line_end, c.printed_page_start, c.printed_page_end "
            "FROM entry_claims ec JOIN claims c ON c.claim_id = ec.claim_id "
            "ORDER BY ec.entry_id, ec.ordinal"
        ).fetchall()
        for row in rows:
            passages.setdefault(str(row[0]), []).append(_claim_passage(row[1:]))
        relations: dict[str, list[str]] = {}
        for eid, rid in con.execute(
            "SELECT entry_id, related_entry_id FROM entry_relations ORDER BY entry_id, related_entry_id"
        ).fetchall():
            relations.setdefault(str(eid), []).append(str(rid))
        records: list[dict[str, Any]] = []
        for row in con.execute(
            "SELECT entry_id, work, section_id, domain, title, modality, reasoning_moves_json, "
            "review_status, chart_facts_json, line_spans_json, quote, subjects_json, provenance_json, "
            "observation_descriptors_json FROM entries ORDER BY entry_id"
        ).fetchall():
            (eid, work, section_id, domain, title, modality, moves_json, review_status,
             chart_facts_json, line_spans_json, quote, subjects_json, provenance_json,
             observation_descriptors_json) = row
            provenance = json.loads(provenance_json)
            record: dict[str, Any] = {
                "schema_version": int(meta.get("knowledge_schema_version") or 0),
                "knowledge_version": meta.get("knowledge_version"),
                "entry_id": eid,
                "work": work,
                "work_title": provenance.get("work_title"),
                "section_id": section_id,
                "section_title": provenance.get("section_title"),
                "domain": domain,
                "title": title,
                "subjects": json.loads(subjects_json),
                "modality": modality,
                "reasoning_moves": json.loads(moves_json),
                "review_status": review_status,
                "chart_facts": json.loads(chart_facts_json),
                "related_entries": relations.get(str(eid), []),
            }
            record["line_spans"] = json.loads(line_spans_json) if line_spans_json is not None else []
            record["quote"] = quote
            if observation_descriptors_json is not None:
                record["observation_descriptors"] = json.loads(observation_descriptors_json)
            record["provenance"] = provenance
            record["passages"] = passages.get(str(eid), [])
            records.append(record)
        records.sort(key=lambda r: (str(r.get("entry_id")), str(r.get("work"))))
        return records
    finally:
        con.close()


def load_entries_catalog(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    if db_path is not None:
        db = ensure_index_ready(db_path)
        return _load_entries(db)
    return _cached_load("entries", _load_entries)


def _load_assertions(db: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(db)
    try:
        meta = _meta_dict(con)
        claim_ids: dict[str, list[str]] = {}
        for aid, cid in con.execute(
            "SELECT assertion_id, claim_id FROM assertion_claims ORDER BY assertion_id, ordinal"
        ).fetchall():
            claim_ids.setdefault(str(aid), []).append(str(cid))
        passages: dict[str, list[dict[str, Any]]] = {}
        rows = con.execute(
            "SELECT ac.assertion_id, c.claim_id, c.raw_text, c.block_type, c.page_start, "
            "c.page_end, c.line_start, c.line_end, c.source_lines_json, c.source_status, "
            "c.review_status, c.transcription_file, c.transcription_line_start, "
            "c.transcription_line_end, c.printed_page_start, c.printed_page_end "
            "FROM assertions a JOIN assertion_claims ac ON ac.assertion_id = a.assertion_id "
            "JOIN entry_claims ec ON ec.entry_id = a.entry_id AND ec.claim_id = ac.claim_id "
            "JOIN claims c ON c.claim_id = ac.claim_id ORDER BY ac.assertion_id, ec.ordinal"
        ).fetchall()
        for row in rows:
            passages.setdefault(str(row[0]), []).append(_claim_passage(row[1:]))
        records: list[dict[str, Any]] = []
        for row in con.execute(
            "SELECT a.assertion_id, a.entry_id, e.title, e.domain, e.work, e.section_id, "
            "a.layer_scope_json, a.conditions_json, a.outcome_json, a.modality, "
            "a.review_status, a.quote, a.provenance_json, e.subjects_json, "
            "a.observation_expectations_json "
            "FROM assertions a JOIN entries e ON e.entry_id = a.entry_id ORDER BY a.assertion_id"
        ).fetchall():
            (aid, eid, title, domain, work, section_id, scope_json, conditions_json,
             outcome_json, modality, review_status, quote, provenance_json, subjects_json,
             observation_expectations_json) = row
            provenance = json.loads(provenance_json)
            records.append({
                "assertion_schema_version": int(meta.get("assertion_schema_version") or 0),
                "assertion_version": meta.get("assertion_version"),
                "assertion_id": aid,
                "entry_id": eid,
                "entry_title": title,
                "entry_domain": domain,
                "work": work,
                "section_id": section_id,
                "section_title": provenance.get("section_title"),
                "layer_scope": json.loads(scope_json),
                "conditions": json.loads(conditions_json),
                "outcome": json.loads(outcome_json),
                "modality": modality,
                "review_status": review_status,
                "claim_ids": claim_ids.get(str(aid), []),
                "quote": quote,
                "subjects": json.loads(subjects_json),
                "passages": passages.get(str(aid), []),
                "provenance": provenance,
                **({"observation_expectations": json.loads(observation_expectations_json)} if observation_expectations_json is not None else {}),
            })
        records.sort(key=lambda r: (str(r.get("assertion_id")), str(r.get("entry_id"))))
        return records
    finally:
        con.close()


def load_assertions_catalog(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    if db_path is not None:
        db = ensure_index_ready(db_path)
        return _load_assertions(db)
    return _cached_load("assertions", _load_assertions)


def _load_rules(db: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(db)
    try:
        records: list[dict[str, Any]] = []
        for row in con.execute(
            "SELECT rule_id, description, topic, rule_kind, layer_scope_json, "
            "reasoning_moves_json, modality, condition_json, conclusion_json, source_json, "
            "knowledge_refs_json, review_status FROM rules ORDER BY rule_id"
        ).fetchall():
            (rid, description, topic, kind, scope_json, moves_json, modality,
             condition_json, conclusion_json, source_json, refs_json, review_status) = row
            rec: dict[str, Any] = {
                "rule_id": rid,
                "description": description,
                "topic": topic,
                "layer_scope": json.loads(scope_json),
                "condition": json.loads(condition_json),
                "conclusion": json.loads(conclusion_json),
                "source": json.loads(source_json),
                "review_status": review_status,
                "reasoning_moves": json.loads(moves_json),
                "modality": modality,
            }
            if kind is not None:
                rec["rule_kind"] = kind
            if refs_json is not None:
                rec["knowledge_refs"] = json.loads(refs_json)
            records.append(rec)
        return records
    finally:
        con.close()


def load_rules_catalog(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    if db_path is not None:
        db = ensure_index_ready(db_path)
        return _load_rules(db)
    return _cached_load("rules", _load_rules)


def _load_clauses(db: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(db)
    try:
        records: list[dict[str, Any]] = []
        rows = con.execute(
            "SELECT cl.clause_id, cl.work, cl.section_id, cl.claim_id, cl.quote, cl.line_start, "
            "cl.line_end, cl.source_url, cl.source_revision, cl.subject_json, cl.condition_text, "
            "cl.condition_expr_json, cl.outcome_text, cl.outcome_tags_json, cl.modality, cl.polarity, "
            "cl.caveats_json, cl.notes, cl.review_status, cl.semantic_review_json, "
            "cl.assertion_ids_json, cl.rule_ids_json, cl.review_record_id, "
            "c.claim_id, c.raw_text, c.block_type, c.page_start, c.page_end, c.line_start, "
            "c.line_end, c.source_lines_json, c.source_status, c.review_status, "
            "c.transcription_file, c.transcription_line_start, c.transcription_line_end, "
            "c.printed_page_start, c.printed_page_end "
            "FROM clauses cl JOIN claims c ON c.claim_id = cl.claim_id ORDER BY cl.clause_id"
        ).fetchall()
        for row in rows:
            (cid, work, section_id, claim_id, quote, line_start, line_end, source_url,
             source_revision, subject_json, condition_text, condition_expr_json,
             outcome_text, outcome_tags_json, modality, polarity, caveats_json, notes,
             review_status, semantic_review_json, assertion_ids_json, rule_ids_json,
             review_record_id) = row[:23]
            passage = _claim_passage(row[23:])
            passage["work"] = work
            passage["section_id"] = section_id
            records.append({
                "schema_version": 1,
                "clause_schema_version": 1,
                "clause_id": cid,
                "work": work,
                "section_id": section_id,
                "claim_id": claim_id,
                "quote": quote,
                "line_start": line_start,
                "line_end": line_end,
                "source_url": source_url,
                "source_revision": source_revision,
                "subject": json.loads(subject_json),
                "condition_text": condition_text,
                "condition_expr": json.loads(condition_expr_json) if condition_expr_json is not None else None,
                "outcome_text": outcome_text,
                "outcome_tags": json.loads(outcome_tags_json),
                "modality": modality,
                "polarity": polarity,
                "caveats": json.loads(caveats_json),
                "notes": notes,
                "review_status": review_status,
                "semantic_review": json.loads(semantic_review_json),
                "assertion_ids": json.loads(assertion_ids_json),
                "rule_ids": json.loads(rule_ids_json),
                "review_record_id": review_record_id,
                "passage": copy.deepcopy(passage),
                "passages": [copy.deepcopy(passage)],
            })
        return records
    finally:
        con.close()


def load_clauses_catalog(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    if db_path is not None:
        db = ensure_index_ready(db_path)
        return _load_clauses(db)
    return _cached_load("clauses", _load_clauses)


def _load_reviews(db: Path) -> list[dict[str, Any]]:
    con = _connect_readonly(db)
    try:
        target_map: dict[str, list[dict[str, str]]] = {}
        for rid, kind, target_id, chash in con.execute(
            "SELECT review_id, kind, target_id, content_hash FROM review_targets "
            "ORDER BY review_id, kind, target_id"
        ).fetchall():
            target_map.setdefault(str(rid), []).append({
                "kind": kind, "id": target_id, "content_hash": chash,
            })
        records: list[dict[str, Any]] = []
        for rid, reviewer, reviewed_at, decision, notes, checks_json, review_mode, prov_json in con.execute(
            "SELECT review_id, reviewer, reviewed_at, decision, notes, checks_json, "
            "review_mode, review_provenance_json "
            "FROM review_records ORDER BY review_id"
        ).fetchall():
            record = {
                "schema_version": 1,
                "review_id": rid,
                "reviewer": reviewer,
                "reviewed_at": reviewed_at,
                "decision": decision,
                "targets": target_map.get(str(rid), []),
                "notes": notes,
                "checks": json.loads(checks_json),
            }
            if review_mode is not None:
                record["review_mode"] = review_mode
            if prov_json is not None:
                record["review_provenance"] = json.loads(prov_json)
            records.append(record)
        return records
    finally:
        con.close()


def load_review_records_catalog(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    if db_path is not None:
        db = ensure_index_ready(db_path)
        return _load_reviews(db)
    return _cached_load("reviews", _load_reviews)


def load_reference_maps(db_path: Path | str | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    entries = load_entries_catalog(db_path)
    assertions = load_assertions_catalog(db_path)
    return (
        {str(a["assertion_id"]): a for a in assertions},
        {str(e["entry_id"]): e for e in entries},
    )


def load_ruleset_from_index(db_path: Path | str | None = None):
    from scripts.inference.ruleset import InferenceRuleset
    doc_manifest = yaml.safe_load((ROOT / "docs/kb/rules/inference/manifest.yaml").read_text(encoding="utf-8")) or {}
    sources_doc = yaml.safe_load((ROOT / "docs/kb/rules/inference/sources.yaml").read_text(encoding="utf-8")) or {}
    sources = sources_doc.get("sources") if isinstance(sources_doc, dict) else {}
    if not isinstance(sources, dict):
        sources = {}
    rules = load_rules_catalog(db_path)
    document = {
        "schema_version": 2,
        "ruleset_version": doc_manifest.get("ruleset_version"),
        "rules": rules,
    }
    return InferenceRuleset(
        ROOT / "docs/kb/rules/inference", doc_manifest, sources, document, rules,
        {"rules.yaml": document},
    )


def index_cache_key(db_path: Path | str | None = None) -> tuple[str, int, int]:
    db = ensure_index_ready(db_path)
    st = db.stat()
    return (str(db.resolve()), st.st_mtime_ns, st.st_size)


def query_index(
    *,
    work: str | None = None,
    section: str | None = None,
    domain: str | None = None,
    star: str | None = None,
    palace: str | None = None,
    entry_id: str | None = None,
    assertion_id: str | None = None,
    rule_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    from scripts.kb.entries import ALLOWED_DOMAINS, CANONICAL_PALACES, allowed_works, canonical_star_names, load_section_works

    if work is not None and work not in allowed_works():
        raise KnowledgeIndexError(f"Invalid --work filter: {work!r}")
    if domain is not None and domain not in ALLOWED_DOMAINS:
        raise KnowledgeIndexError(f"Invalid --domain filter: {domain!r}")
    if star is not None and star not in canonical_star_names():
        raise KnowledgeIndexError(f"Invalid --star filter: {star!r}")
    if palace is not None and palace not in CANONICAL_PALACES:
        raise KnowledgeIndexError(f"Invalid --palace filter: {palace!r}")
    if section is not None:
        valid_sections = {
            n.get("section_id") for w in load_section_works().values() for n in w.get("nodes", [])
        }
        if section not in valid_sections:
            raise KnowledgeIndexError(f"Invalid --section filter: {section!r}")
    for name, value in (("entry-id", entry_id), ("assertion-id", assertion_id), ("rule-id", rule_id)):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise KnowledgeIndexError(f"Invalid --{name} filter: {value!r}")

    entries = load_entries_catalog(db_path)
    assertions = load_assertions_catalog(db_path)
    rules = load_rules_catalog(db_path)
    entries_by_id = {str(e["entry_id"]): e for e in entries}
    assertions_by_id = {str(a["assertion_id"]): a for a in assertions}
    rules_by_id = {str(r["rule_id"]): r for r in rules}
    if entry_id is not None and entry_id not in entries_by_id:
        raise KnowledgeIndexError(f"Knowledge entry not found: {entry_id}")
    if assertion_id is not None and assertion_id not in assertions_by_id:
        raise KnowledgeIndexError(f"Knowledge assertion not found: {assertion_id}")
    if rule_id is not None and rule_id not in rules_by_id:
        raise KnowledgeIndexError(f"Knowledge rule not found: {rule_id}")

    entry_filters = any(v is not None for v in (work, section, domain, star, palace, entry_id))
    selected_entries: list[dict[str, Any]] = []
    for entry in entries:
        if work is not None and entry.get("work") != work:
            continue
        if section is not None and entry.get("section_id") != section:
            continue
        if domain is not None and entry.get("domain") != domain:
            continue
        if entry_id is not None and entry.get("entry_id") != entry_id:
            continue
        subjects = entry.get("subjects") if isinstance(entry.get("subjects"), dict) else {}
        if star is not None and star not in (subjects.get("stars") or []):
            continue
        if palace is not None:
            entry_palaces = subjects.get("palaces") or []
            if entry_palaces and palace not in entry_palaces:
                continue
        selected_entries.append(entry)
    selected_entry_ids = {str(e["entry_id"]) for e in selected_entries}

    selected_assertions: list[dict[str, Any]] = []
    for assertion in assertions:
        if assertion_id is not None and assertion.get("assertion_id") != assertion_id:
            continue
        if entry_filters and str(assertion.get("entry_id")) not in selected_entry_ids:
            continue
        selected_assertions.append(assertion)
    selected_assertion_ids = {str(a["assertion_id"]) for a in selected_assertions}

    selected_rules: list[dict[str, Any]] = []
    for rule in rules:
        if rule_id is not None and rule.get("rule_id") != rule_id:
            continue
        if rule_id is None and (entry_filters or assertion_id is not None):
            refs = rule.get("knowledge_refs") or []
            linked_entries = {
                str(ref.get("entry_id")) for ref in refs
                if isinstance(ref, dict) and ref.get("entry_id")
            }
            linked_assertions = {
                str(ref.get("assertion_id")) for ref in refs
                if isinstance(ref, dict) and ref.get("assertion_id")
            }
            hit_entry = bool(entry_filters and linked_entries & selected_entry_ids)
            hit_assertion = bool(assertion_id is not None and linked_assertions & selected_assertion_ids)
            if not (hit_entry or hit_assertion):
                continue
        selected_rules.append(rule)

    query = {
        k: v for k, v in {
            "work": work, "section": section, "domain": domain, "star": star,
            "palace": palace, "entry_id": entry_id, "assertion_id": assertion_id,
            "rule_id": rule_id,
        }.items() if v is not None
    }
    return {
        "query": query,
        "entry_count": len(selected_entries),
        "entries": selected_entries,
        "assertion_count": len(selected_assertions),
        "assertions": selected_assertions,
        "rule_count": len(selected_rules),
        "rules": selected_rules,
    }


def show_index(kind: str, target_id: str, *, db_path: Path | str | None = None) -> dict[str, Any]:
    if kind == "entry":
        items = load_entries_catalog(db_path)
        key = "entry_id"
    elif kind == "assertion":
        items = load_assertions_catalog(db_path)
        key = "assertion_id"
    elif kind == "rule":
        items = load_rules_catalog(db_path)
        key = "rule_id"
    else:
        raise KnowledgeIndexError(f"Invalid show kind: {kind!r}")
    for item in items:
        if item.get(key) == target_id:
            return item
    raise KnowledgeIndexError(f"Knowledge {kind} not found: {target_id}")


def export_index(
    output_dir: Path | str,
    *,
    kinds: tuple[str, ...] = ("entries", "assertions", "rules"),
    db_path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    valid = {"entries", "assertions", "rules"}
    bad = sorted(set(kinds) - valid)
    if bad:
        raise KnowledgeIndexError(f"Invalid export kind(s): {bad}")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    loaders = {
        "entries": load_entries_catalog,
        "assertions": load_assertions_catalog,
        "rules": load_rules_catalog,
    }
    result: dict[str, dict[str, Any]] = {}
    for kind in kinds:
        records = loaders[kind](db_path)
        path = out / f"{kind}.jsonl"
        path.write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
            encoding="utf-8",
        )
        result[kind] = {"path": str(path), "record_count": len(records), "bytes": path.stat().st_size}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalized deterministic SQLite knowledge index")
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build")
    p_build.add_argument("--db", default=None)
    p_build.add_argument("--summary", default=None)
    for name in ("validate", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=None)
        p.add_argument("--summary", default=None)
    p_query = sub.add_parser("query")
    p_query.add_argument("--db", default=None)
    for flag in ("work", "section", "domain", "star", "palace", "entry-id", "assertion-id", "rule-id"):
        p_query.add_argument(f"--{flag}", default=None)
    p_show = sub.add_parser("show")
    p_show.add_argument("--db", default=None)
    group = p_show.add_mutually_exclusive_group(required=True)
    group.add_argument("--entry-id", default=None)
    group.add_argument("--assertion-id", default=None)
    group.add_argument("--rule-id", default=None)
    p_export = sub.add_parser("export")
    p_export.add_argument("--db", default=None)
    p_export.add_argument("--output", required=True)
    p_export.add_argument("--kind", choices=["entries", "assertions", "rules", "all"], default="all")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            summary = build_index(db_path=args.db, summary_path=args.summary)
            print("knowledge index built: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "validate":
            errors = validate_index(db_path=args.db, summary_path=args.summary)
            if errors:
                print(f"knowledge index invalid: {len(errors)} error(s)", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1
            print("knowledge index valid")
            return 0
        if args.command == "summary":
            errors = validate_index(db_path=args.db, summary_path=args.summary)
            if errors:
                raise KnowledgeIndexError("; ".join(errors[:5]))
            db = Path(args.db) if args.db is not None else DB_PATH
            summary_file = Path(args.summary) if args.summary is not None else (SUMMARY_PATH if args.db is None else db.with_name("summary.json"))
            print(summary_file.read_text(encoding="utf-8"), end="")
            return 0
        if args.command == "query":
            payload = query_index(
                db_path=args.db, work=args.work, section=args.section, domain=args.domain,
                star=args.star, palace=args.palace, entry_id=args.entry_id,
                assertion_id=args.assertion_id, rule_id=args.rule_id,
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "show":
            if args.entry_id:
                payload = show_index("entry", args.entry_id, db_path=args.db)
            elif args.assertion_id:
                payload = show_index("assertion", args.assertion_id, db_path=args.db)
            else:
                payload = show_index("rule", args.rule_id, db_path=args.db)
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
        if args.command == "export":
            kinds = ("entries", "assertions", "rules") if args.kind == "all" else (args.kind,)
            result = export_index(args.output, kinds=kinds, db_path=args.db)
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
