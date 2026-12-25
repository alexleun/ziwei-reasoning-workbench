"""Shared helpers for the knowledge-base skeleton build."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "docs"
MD_DIR = DOCS_DIR / "md"
KB_DIR = DOCS_DIR / "kb"
REGISTRY_PATH = KB_DIR / "source_registry.yaml"
OVERRIDES_PATH = KB_DIR / "overrides.yaml"
JIANGYI_OUTLINE_PATH = KB_DIR / "jiangyi_outline.yaml"
PAGES_DIR = KB_DIR / "pages"
CLAIMS_DIR = KB_DIR / "claims"
REPORTS_DIR = KB_DIR / "reports"
SECTION_TREE_PATH = KB_DIR / "section_tree.yaml"
ISSUES_PATH = KB_DIR / "ISSUES.md"

ALLOWED_SOURCE_STATUSES = {
    "clean_text",
    "ocr_unverified",
    "image_table",
    "needs_vision",
    "manual_transcription",
}
ALLOWED_CLAIM_TYPES = {
    "definition",
    "attribute",
    "relation",
    "conditional_rule",
    "pattern",
    "procedure",
    "meta_principle",
    "table_entry",
    "case",
    "example",
    "unclassified",
}
ALLOWED_BLOCK_TYPES = {
    "paragraph",
    "bullet",
    "verse",
    "table_row",
    "case_block",
    "page_placeholder",
}


def relpath(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def dump_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(
            data,
            fh,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=1000,
        )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=False))
            fh.write("\n")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")


def normalize_text(text: str) -> str:
    """Remove all whitespace for robust matching against PDF text layers."""
    return re.sub(r"\s+", "", text or "")


def load_source_lines(work_id: str = "JY") -> list[str]:
    """Load an original line-addressed text source without modifying it."""
    from .sources import load_registry

    data = load_registry()
    work = next((w for w in data.get("works", []) if w.get("work_id") == work_id), None)
    if not work:
        raise ValueError(f"來源註冊檔找不到工作：{work_id}")
    if work.get("format") != "utf8-text-copy":
        raise ValueError(f"{work_id}: 不是行號定位文字本來源")
    path = ROOT / work["source_file"]
    if not path.exists():
        raise ValueError(f"{work_id}: 來源檔案不存在：{path}")
    return path.read_text(encoding="utf-8").splitlines()


def page_number_line(line: str) -> bool:
    return bool(re.fullmatch(r"\d{1,3}", line.strip()))


def is_sz_header_or_footer(line: str) -> bool:
    stripped = line.strip()
    return stripped == "紫微斗數紫微斗数深造讲义" or page_number_line(stripped)


def clean_body_lines(page_text: str) -> list[tuple[int, str]]:
    """Return (zero-based line index, raw line) for non-empty SZ body lines."""
    cleaned: list[tuple[int, str]] = []
    for idx, line in enumerate(page_text.split("\n")):
        if not line.strip():
            continue
        if is_sz_header_or_footer(line):
            continue
        cleaned.append((idx, line))
    return cleaned
