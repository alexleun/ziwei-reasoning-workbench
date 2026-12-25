"""Load, query and validate the traceable inference-rule dataset."""
from __future__ import annotations

import copy
import json
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_REVIEW_STATUSES,
    REQUIRED_RULE_FIELDS,
    REQUIRED_SEED_LAYER_SCOPES,
    collect_predicates,
    condition_fact_domains,
    is_vacuous_condition,
    validate_condition,
    validate_condition_topics,
    validate_rule_metadata,
)
from scripts.kb.common import JIANGYI_OUTLINE_PATH, clean_body_lines, normalize_text

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RULESET_DIR = ROOT / "docs/kb/rules/inference"
PHYSIOGNOMY_TOPIC_PATH = ROOT / "docs/kb/topics/physiognomy.yaml"


class InferenceRuleError(RuntimeError):
    """Base error for the inference-rule dataset."""


class InferenceRuleNotFoundError(InferenceRuleError):
    """Raised when a rule_id cannot be resolved."""


@dataclass
class InferenceRuleset:
    directory: Path
    manifest: dict[str, Any]
    sources: dict[str, dict[str, Any]]
    document: dict[str, Any]
    rules: list[dict[str, Any]]
    rule_documents: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return {r.get("rule_id"): r for r in self.rules if isinstance(r, dict)}

    def get(self, rule_id: str) -> dict[str, Any]:
        rule = self.by_id.get(rule_id)
        if rule is None:
            raise InferenceRuleNotFoundError(f"Inference rule not found: {rule_id}")
        return copy.deepcopy(rule)

    def rules_for_scope(self, scope: str) -> list[dict[str, Any]]:
        return [
            copy.deepcopy(r)
            for r in self.rules
            if isinstance(r, dict) and scope in (r.get("layer_scope") or [])
        ]

    def rules_for_topic(self, topic: str) -> list[dict[str, Any]]:
        return [
            copy.deepcopy(r)
            for r in self.rules
            if isinstance(r, dict) and r.get("topic") == topic
        ]

    def summary(self) -> dict[str, Any]:
        rules = [r for r in self.rules if isinstance(r, dict)]
        scope_counts = Counter(
            str(scope) for r in rules for scope in (r.get("layer_scope") or [])
        )
        review_counts = Counter(str(r.get("review_status", "<missing>")) for r in rules)
        topic_counts = Counter(str(r.get("topic", "<missing>")) for r in rules)
        modality_counts = Counter(str(r.get("modality", "<missing>")) for r in rules)
        move_counts = Counter(
            str(move)
            for r in rules
            for move in (r.get("reasoning_moves") or [])
        )
        source_counts = Counter(
            str(item.get("work", "<missing>"))
            for r in rules
            for item in (r.get("source") or [])
            if isinstance(item, dict)
        )
        kind_counts = Counter(str(r.get("rule_kind", "inference")) for r in rules)
        compiled_rules = [r for r in rules if r.get("knowledge_refs")]
        family_ids = {
            str(ref.get("assertion_id"))
            for r in compiled_rules
            for ref in (r.get("knowledge_refs") or [])
            if isinstance(ref, dict) and ref.get("assertion_id")
        }
        return {
            "ruleset_version": self.manifest.get("ruleset_version", "unknown"),
            "source_count": len(self.sources),
            "rule_count": len(rules),
            "layer_scope_counts": {k: int(scope_counts[k]) for k in sorted(scope_counts)},
            "topic_counts": {k: int(topic_counts[k]) for k in sorted(topic_counts)},
            "modality_counts": {k: int(modality_counts[k]) for k in sorted(modality_counts)},
            "reasoning_move_counts": {k: int(move_counts[k]) for k in sorted(move_counts)},
            "review_status_counts": {k: int(review_counts[k]) for k in sorted(review_counts)},
            "source_work_counts": {k: int(source_counts[k]) for k in sorted(source_counts)},
            "rule_kind_counts": {k: int(kind_counts[k]) for k in sorted(kind_counts)},
            "assertion_family_count": len(family_ids),
            "expanded_rule_count": len(compiled_rules),
        }


def _load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_ruleset(directory: Path | str | None = None) -> InferenceRuleset:
    root = Path(directory or DEFAULT_RULESET_DIR)
    if not root.exists():
        raise InferenceRuleError(f"Inference ruleset directory not found: {root}")
    manifest_path = root / "manifest.yaml"
    if not manifest_path.exists():
        raise InferenceRuleError(f"Missing manifest: {manifest_path}")
    manifest = _load_yaml(manifest_path)
    files = manifest.get("files") or ["sources.yaml", "rules.yaml"]
    docs: dict[str, Any] = {}
    for name in files:
        path = root / name
        if not path.exists():
            raise InferenceRuleError(f"Missing ruleset file: {path}")
        docs[name] = _load_yaml(path)
    sources_doc = docs.get("sources.yaml") or _load_yaml(root / "sources.yaml")
    sources = sources_doc.get("sources") if isinstance(sources_doc, dict) else None
    if not isinstance(sources, dict):
        sources = {}
    rule_documents: dict[str, dict[str, Any]] = {}
    rules: list[dict[str, Any]] = []
    for name in files:
        doc = docs.get(name)
        if isinstance(doc, dict) and isinstance(doc.get("rules"), list):
            rule_documents[name] = doc
            rules.extend(doc["rules"])
    if not rule_documents:
        fallback = _load_yaml(root / "rules.yaml")
        if isinstance(fallback, dict) and isinstance(fallback.get("rules"), list):
            rule_documents["rules.yaml"] = fallback
            rules.extend(fallback["rules"])
    seen: set[str] = set()
    for rule in rules:
        if isinstance(rule, dict):
            rid = rule.get("rule_id")
            if rid in seen:
                raise InferenceRuleError(f"Duplicate rule_id: {rid}")
            seen.add(str(rid))
    document = rule_documents.get("rules.yaml") or next(iter(rule_documents.values()), {})
    return InferenceRuleset(
        root, manifest, sources, document, rules, rule_documents
    )


def _source_lines(sources: dict[str, Any], cache: dict[str, list[str]], work: str) -> list[str] | None:
    if work in cache:
        return cache[work]
    meta = sources.get(work)
    if not isinstance(meta, dict) or not meta.get("file"):
        return None
    path = ROOT / meta["file"]
    if not path.exists():
        return None
    cache[work] = path.read_text(encoding="utf-8").splitlines()
    return cache[work]


def _source_pages(
    sources: dict[str, Any], cache: dict[str, dict[int, str]], work: str
) -> dict[int, str] | None:
    if work in cache:
        return cache[work]
    meta = sources.get(work)
    if not isinstance(meta, dict) or not meta.get("file"):
        return None
    path = ROOT / meta["file"]
    if not path.exists():
        return None
    pages: dict[int, str] = {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                record = json.loads(line)
                if isinstance(record, dict) and isinstance(record.get("page"), int):
                    raw_text = str(record.get("text") or "")
                    cleaned = "\n".join(line for _, line in clean_body_lines(raw_text))
                    pages[record["page"]] = cleaned
    except Exception:  # noqa: BLE001
        return None
    cache[work] = pages
    return pages


def _outline_palace_ranges(outline_path: Path | None = None) -> list[dict[str, Any]]:
    path = outline_path or JIANGYI_OUTLINE_PATH
    outline = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [
        node
        for node in (outline.get("nodes") or [])
        if isinstance(node, dict) and node.get("parent_id") == "JY-U4-PALACES"
    ]


def validate_physiognomy_stub(
    path: Path | None = None,
    *,
    outline_path: Path | None = None,
) -> list[str]:
    stub_path = path or PHYSIOGNOMY_TOPIC_PATH
    errors: list[str] = []
    if not stub_path.exists():
        return [f"physiognomy topic stub missing: {stub_path}"]
    try:
        stub = yaml.safe_load(stub_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        return [f"physiognomy topic stub unreadable: {exc}"]
    if not isinstance(stub, dict):
        return ["physiognomy topic stub must be a mapping"]
    if stub.get("topic_id") != "physiognomy":
        errors.append("physiognomy stub: topic_id must be 'physiognomy'")
    if stub.get("status") not in {"reserved_future_research", "active"}:
        errors.append("physiognomy stub: status must be 'reserved_future_research' or 'active'")
    if stub.get("status") == "active":
        schema_path = ROOT / str(stub.get("observation_schema") or "docs/kb/physiognomy/observations.yaml")
        if not schema_path.exists():
            errors.append(f"physiognomy stub: observation schema missing: {schema_path}")
    if stub.get("rule_id_prefix") != "PHY-":
        errors.append("physiognomy stub: rule_id_prefix must be 'PHY-'")
    if stub.get("fact_domain") != "observation":
        errors.append("physiognomy stub: fact_domain must be 'observation'")
    if "JY" not in (stub.get("source_works") or []):
        errors.append("physiognomy stub: source_works must include 'JY'")
    if not str(stub.get("notes", "")).strip():
        errors.append("physiognomy stub: notes must be non-empty")
    try:
        outline = yaml.safe_load((outline_path or JIANGYI_OUTLINE_PATH).read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        return errors + [f"unable to load Jiangyi outline: {exc}"]
    outline_nodes = {
        n.get("section_id"): n for n in (outline.get("nodes") or []) if isinstance(n, dict)
    }
    expected = {"JY-XINGXING-A": (40, 107), "JY-XINGXING-B": (108, 273)}
    sections = stub.get("source_sections")
    if not isinstance(sections, list) or not sections:
        errors.append("physiognomy stub: source_sections must be a non-empty list")
    else:
        seen: set[str] = set()
        for idx, item in enumerate(sections):
            if not isinstance(item, dict):
                errors.append(f"physiognomy stub: source_sections[{idx}] must be mapping")
                continue
            sid = item.get("section_id")
            seen.add(str(sid))
            if sid not in expected:
                errors.append(f"physiognomy stub: unexpected section {sid!r}")
                continue
            node = outline_nodes.get(sid)
            if node is None:
                errors.append(f"physiognomy stub: section {sid} missing from Jiangyi outline")
                continue
            ls, le = item.get("line_start"), item.get("line_end")
            if (ls, le) != expected[sid]:
                errors.append(
                    f"physiognomy stub: {sid} lines must be {expected[sid][0]}-{expected[sid][1]}"
                )
            if (ls, le) != (node.get("line_start"), node.get("line_end")):
                errors.append(
                    f"physiognomy stub: {sid} lines {ls}-{le} do not match outline "
                    f"{node.get('line_start')}-{node.get('line_end')}"
                )
        missing = set(expected) - seen
        if missing:
            errors.append(f"physiognomy stub: missing source sections {sorted(missing)}")
    return errors


@lru_cache(maxsize=2)
def _knowledge_ref_index_for_key(_key: tuple[str, int, int]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    from scripts.kb import index as index_mod

    entries = index_mod.load_entries_catalog()
    assertions = index_mod.load_assertions_catalog()
    return (
        {str(a["assertion_id"]): a for a in assertions if isinstance(a, dict) and a.get("assertion_id")},
        {str(e["entry_id"]): e for e in entries if isinstance(e, dict) and e.get("entry_id")},
    )


@lru_cache(maxsize=1)
def _knowledge_ref_index() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    from scripts.kb import index as index_mod

    try:
        key = index_mod.index_cache_key()
    except Exception:  # noqa: BLE001
        return {}, {}
    return _knowledge_ref_index_for_key(key)


def _validate_knowledge_refs(rid: str, rule: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    refs = rule.get("knowledge_refs")
    if refs is None:
        refs = []
    if not isinstance(refs, list):
        return [f"{rid}: knowledge_refs must be a list"]
    if str(rule.get("rule_id", "")).startswith("INF-KN-") and not refs:
        errors.append(f"{rid}: compiled rules require non-empty knowledge_refs")
    if not refs:
        return errors
    try:
        assertions, entries = _knowledge_ref_index()
    except Exception as exc:  # noqa: BLE001
        return errors + [f"{rid}: knowledge_refs cannot be validated: {exc}"]
    for idx, ref in enumerate(refs):
        label = f"{rid}: knowledge_refs[{idx}]"
        if not isinstance(ref, dict):
            errors.append(f"{label}: must be a mapping")
            continue
        extra = sorted(set(ref) - {"assertion_id", "entry_id", "claim_ids"})
        if extra:
            errors.append(f"{label}: unknown keys {extra}")
        aid = ref.get("assertion_id")
        eid = ref.get("entry_id")
        if not isinstance(aid, str) or not aid.strip():
            errors.append(f"{label}: assertion_id must be non-empty")
            continue
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"{label}: entry_id must be non-empty")
            continue
        assertion = assertions.get(aid)
        if assertion is None:
            errors.append(f"{label}: unknown assertion_id {aid!r}")
            continue
        if assertion.get("entry_id") != eid:
            errors.append(f"{label}: entry_id {eid!r} does not match assertion entry")
        if eid not in entries:
            errors.append(f"{label}: unknown entry_id {eid!r}")
        claim_ids = ref.get("claim_ids")
        if claim_ids is not None:
            if not isinstance(claim_ids, list) or any(not isinstance(c, str) or not c for c in claim_ids):
                errors.append(f"{label}: claim_ids must be a list of strings")
            else:
                assertion_claims = set(assertion.get("claim_ids") or [])
                bad = sorted(c for c in claim_ids if c not in assertion_claims)
                if bad:
                    errors.append(f"{label}: claim_ids not in assertion: {bad}")
    return errors


def validate_ruleset(
    ruleset: InferenceRuleset | Path | str | None = None,
    *,
    review_records: list[dict[str, Any]] | None = None,
    check_coverage: bool = True,
) -> list[str]:
    if not isinstance(ruleset, InferenceRuleset):
        try:
            ruleset = load_ruleset(ruleset)
        except Exception as exc:  # noqa: BLE001
            return [str(exc)]
    errors: list[str] = []
    manifest = ruleset.manifest
    if not manifest.get("version"):
        errors.append("manifest: missing version")
    if not manifest.get("ruleset_version"):
        errors.append("manifest: missing ruleset_version")
    try:
        from scripts.kb import review as _review_mod
        _review_records = review_records if review_records is not None else _review_mod.load_review_records()
        _review_lookup = _review_mod.build_review_lookup(_review_records)
    except Exception:
        _review_records = review_records
        _review_lookup = None
    docs_to_check = ruleset.rule_documents or {"rules.yaml": ruleset.document}
    for doc_name, doc in docs_to_check.items():
        if doc.get("schema_version") != 2:
            errors.append(f"{doc_name}: schema_version must be 2")
        if doc.get("ruleset_version") != manifest.get("ruleset_version"):
            errors.append(f"{doc_name}: ruleset_version does not match manifest")
    if not ruleset.sources:
        errors.append("sources: no sources defined")
    line_cache: dict[str, list[str]] = {}
    page_cache: dict[str, dict[int, str]] = {}
    for work, src in ruleset.sources.items():
        if not isinstance(src, dict):
            errors.append(f"sources[{work}]: must be mapping")
            continue
        if src.get("format") == "ax_transcription":
            tdir = ROOT / str(src.get("directory") or "docs/kb/transcriptions")
            if not tdir.exists():
                errors.append(f"sources[{work}]: transcription directory not found: {tdir}")
            continue
        if src.get("format") == "sz_page_jsonl":
            for field_name in ("work", "file"):
                if src.get(field_name) in (None, ""):
                    errors.append(f"sources[{work}]: missing {field_name}")
            ps, pe = src.get("page_start"), src.get("page_end")
            if not isinstance(ps, int) or not isinstance(pe, int):
                errors.append(f"sources[{work}]: page_start/page_end must be integers")
                continue
            pages = _source_pages({work: src}, page_cache, work)
            if pages is None:
                errors.append(f"sources[{work}]: page source file not found: {src.get('file')}")
                continue
            if not (1 <= ps <= pe and all(p in pages for p in range(ps, pe + 1))):
                errors.append(f"sources[{work}]: invalid page range {ps}-{pe}")
            continue
        for field_name in ("work", "file", "line_start", "line_end"):
            if src.get(field_name) in (None, ""):
                errors.append(f"sources[{work}]: missing {field_name}")
        ls, le = src.get("line_start"), src.get("line_end")
        if not isinstance(ls, int) or not isinstance(le, int):
            errors.append(f"sources[{work}]: line_start/line_end must be integers")
            continue
        lines = _source_lines({work: src}, line_cache, work)
        if lines is None:
            errors.append(f"sources[{work}]: source file not found: {src.get('file')}")
            continue
        if not (1 <= ls <= le <= len(lines)):
            errors.append(f"sources[{work}]: invalid line range {ls}-{le} (file has {len(lines)} lines)")

    if not ruleset.rules:
        errors.append("rules: no rules defined")
    seen_ids: set[str] = set()
    covered_scopes: set[str] = set()
    palace_sources: list[tuple[str, int, int]] = []
    for idx, rule in enumerate(ruleset.rules):
        if not isinstance(rule, dict):
            errors.append(f"rules[{idx}]: rule must be mapping")
            continue
        rid = str(rule.get("rule_id") or f"rules[{idx}]")
        for field in REQUIRED_RULE_FIELDS:
            if field not in rule or rule[field] in (None, "", []):
                errors.append(f"{rid}: missing {field}")
        if not isinstance(rule.get("rule_id"), str) or not rule.get("rule_id", "").strip():
            errors.append(f"{rid}: rule_id must be a non-empty string")
        if rule.get("rule_id") in seen_ids:
            errors.append(f"{rid}: duplicate rule_id")
        seen_ids.add(str(rule.get("rule_id")))
        if not isinstance(rule.get("description"), str) or not rule.get("description", "").strip():
            errors.append(f"{rid}: description must be non-empty")
        scopes = rule.get("layer_scope")
        if not isinstance(scopes, list) or not scopes:
            errors.append(f"{rid}: layer_scope must be a non-empty list")
        else:
            if len(scopes) != len(set(str(s) for s in scopes)):
                errors.append(f"{rid}: duplicated layer_scope value")
            for scope in scopes:
                if scope not in ALLOWED_LAYER_SCOPES:
                    errors.append(f"{rid}: invalid layer_scope {scope!r}")
                else:
                    covered_scopes.add(scope)
        if "condition" in rule:
            for err in validate_condition(rule.get("condition")):
                errors.append(f"{rid}: {err}")
        for err in validate_rule_metadata(rule):
            errors.append(f"{rid}: {err}")
        if rule.get("rule_kind", "inference") == "inference" and is_vacuous_condition(rule.get("condition")):
            errors.append(
                f"{rid}: inference rule condition is vacuous; use rule_kind procedure or add substantive chart facts"
            )
        for err in validate_condition_topics(rule):
            errors.append(f"{rid}: {err}")
        conclusion = rule.get("conclusion")
        if "conclusion" in rule:
            if not isinstance(conclusion, dict) or not conclusion:
                errors.append(f"{rid}: conclusion must be a non-empty mapping")
            else:
                if not isinstance(conclusion.get("summary"), str) or not conclusion.get("summary", "").strip():
                    errors.append(f"{rid}: conclusion.summary must be non-empty")
                tags = conclusion.get("tags")
                if tags is not None and not (
                    isinstance(tags, list) and all(isinstance(t, str) and t for t in tags)
                ):
                    errors.append(f"{rid}: conclusion.tags must be a list of strings")
        review = rule.get("review_status")
        if review not in ALLOWED_REVIEW_STATUSES:
            errors.append(f"{rid}: invalid review_status {review!r}")
        elif review == "reviewed":
            try:
                from scripts.kb.review import validate_reviewed_item

                for rec_err in validate_reviewed_item(
                    "rule", rule, review_records=_review_records, review_lookup=_review_lookup
                ):
                    errors.append(f"{rid}: {rec_err}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{rid}: review validation unavailable: {exc}")
        errors.extend(_validate_knowledge_refs(rid, rule))
        sources = rule.get("source")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{rid}: source must be a non-empty list")
        else:
            for sidx, anchor in enumerate(sources):
                if not isinstance(anchor, dict):
                    errors.append(f"{rid}: source[{sidx}] must be mapping")
                    continue
                work = anchor.get("work")
                quote = anchor.get("quote")
                if work not in ruleset.sources:
                    errors.append(f"{rid}: source[{sidx}] unknown work {work!r}")
                    continue
                src_meta = ruleset.sources[work]
                if src_meta.get("format") == "ax_transcription":
                    tfile = anchor.get("transcription_file")
                    tls = anchor.get("transcription_line_start")
                    tle = anchor.get("transcription_line_end")
                    if not isinstance(tfile, str) or not isinstance(tls, int) or not isinstance(tle, int):
                        errors.append(f"{rid}: source[{sidx}] AX anchor requires transcription file/line range")
                    elif not isinstance(quote, str) or not quote.strip():
                        errors.append(f"{rid}: source[{sidx}] AX quote must be non-empty")
                    else:
                        tpath = ROOT / tfile
                        if not tpath.exists():
                            errors.append(f"{rid}: source[{sidx}] AX transcription missing: {tfile}")
                        else:
                            tlines = tpath.read_text(encoding="utf-8").splitlines()
                            if not (1 <= tls <= tle <= len(tlines)):
                                errors.append(f"{rid}: source[{sidx}] AX transcription lines out of range")
                            else:
                                joined = normalize_text("".join(tlines[tls - 1 : tle]))
                                if normalize_text(quote) not in joined:
                                    errors.append(f"{rid}: source[{sidx}] AX quote not found in transcription lines {tls}-{tle}")
                    continue
                if src_meta.get("format") == "sz_page_jsonl":
                    ps, pe = anchor.get("page_start"), anchor.get("page_end")
                    if "line_start" in anchor or "line_end" in anchor:
                        errors.append(f"{rid}: source[{sidx}] SZ anchor must use page_start/page_end")
                    if not isinstance(ps, int) or not isinstance(pe, int):
                        errors.append(f"{rid}: source[{sidx}] page_start/page_end must be integers")
                        continue
                    range_start = src_meta.get("page_start", 1)
                    range_end = src_meta.get("page_end", 10**9)
                    if not (range_start <= ps <= pe <= range_end):
                        errors.append(f"{rid}: source[{sidx}] out-of-range pages {ps}-{pe} for work {work}")
                        continue
                    if not isinstance(quote, str) or not quote.strip():
                        errors.append(f"{rid}: source[{sidx}] quote must be non-empty")
                        continue
                    pages = _source_pages(ruleset.sources, page_cache, work)
                    if pages is None:
                        errors.append(f"{rid}: source[{sidx}] page source not found for work {work}")
                        continue
                    missing_pages = [p for p in range(ps, pe + 1) if p not in pages]
                    if missing_pages:
                        errors.append(f"{rid}: source[{sidx}] pages not found {missing_pages}")
                        continue
                    expected = normalize_text("".join(pages[p] for p in range(ps, pe + 1)))
                    if normalize_text(quote) not in expected:
                        errors.append(f"{rid}: source[{sidx}] quote not found in pages {ps}-{pe}")
                    continue
                ls, le = anchor.get("line_start"), anchor.get("line_end")
                if not isinstance(ls, int) or not isinstance(le, int):
                    errors.append(f"{rid}: source[{sidx}] line_start/line_end must be integers")
                    continue
                work_start = src_meta.get("line_start", 1)
                work_end = src_meta.get("line_end")
                if not (work_start <= ls <= le <= (work_end if isinstance(work_end, int) else 10**9)):
                    errors.append(
                        f"{rid}: source[{sidx}] out-of-range lines {ls}-{le} for work {work}"
                    )
                    continue
                lines = _source_lines(ruleset.sources, line_cache, work)
                if lines is None:
                    errors.append(f"{rid}: source[{sidx}] source file not found for work {work}")
                    continue
                if not (1 <= ls <= le <= len(lines)):
                    errors.append(f"{rid}: source[{sidx}] out-of-range lines {ls}-{le}")
                    continue
                if not isinstance(quote, str) or not quote.strip():
                    errors.append(f"{rid}: source[{sidx}] quote must be non-empty")
                    continue
                expected = normalize_text("".join(lines[ls - 1 : le]))
                if normalize_text(quote) not in expected:
                    errors.append(f"{rid}: source[{sidx}] quote not found in lines {ls}-{le}")
                if rule.get("topic") == "core_inference" and work == "JY":
                    palace_sources.append((str(rule.get("rule_id")), ls, le))
    if check_coverage:
        missing_scopes = sorted(REQUIRED_SEED_LAYER_SCOPES - covered_scopes)
        if missing_scopes:
            errors.append(f"seed rules missing required layer scopes: {', '.join(missing_scopes)}")
        for palace in _outline_palace_ranges():
            p_start, p_end = int(palace["line_start"]), int(palace["line_end"])
            if not any(ls <= p_end and le >= p_start for _rid, ls, le in palace_sources):
                errors.append(
                    f"seed rules missing palace coverage: {palace['section_id']} ({palace['title']})"
                )
        errors.extend(validate_physiognomy_stub())
    return errors


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Validate or summarize the inference-rule dataset")
    parser.add_argument("command", choices=["validate", "summary"], nargs="?", default="validate")
    parser.add_argument("--ruleset", default=None, help="Inference ruleset directory")
    args = parser.parse_args(argv)
    try:
        ruleset = load_ruleset(Path(args.ruleset) if args.ruleset else None)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    errors = validate_ruleset(ruleset)
    if errors:
        print(f"inference ruleset invalid: {len(errors)} error(s)", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    if args.command == "summary":
        print(json.dumps(ruleset.summary(), ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(
            "inference ruleset valid: "
            + json.dumps(ruleset.summary(), ensure_ascii=False, sort_keys=True)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
