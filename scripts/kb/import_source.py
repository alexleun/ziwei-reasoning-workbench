"""BYO (bring-your-own) source importer for the clean-room knowledge base.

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
from scripts.kb import index as index_mod
from scripts.kb.entries import ALLOWED_DOMAINS, CANONICAL_PALACES, canonical_star_names

ROOT = Path(__file__).resolve().parents[2]
WORK_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,15}$")
ENTRY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,127}$")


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


def validate_import_request(req: Any, *, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    if not isinstance(req, dict):
        return ["request must be a JSON object"]
    allowed = {
        "rights_confirmed", "license", "work_id", "title", "author", "source_file",
        "sections", "entries", "assertions", "overwrite",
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
    _write_yaml(meta_path, {
        "work_id": work_id,
        "title": title,
        "author": author,
        "license": str(req["license"]).strip(),
        "rights_confirmed": True,
        "source_file": source_rel,
        "notes": "BYO source imported by scripts.kb.import_source; caller confirmed rights/license.",
    })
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
        "index_built": built,
        "license": str(req["license"]).strip(),
        "rights_confirmed": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import BYO licensed/own source into the clean-room KB")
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
