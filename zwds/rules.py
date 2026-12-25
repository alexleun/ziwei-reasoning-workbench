"""Load and validate the versioned Ansheng ruleset YAML files."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .errors import RuleNotFoundError, RuleValidationError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULESET_DIR = ROOT / "docs/kb/rules/anshing"

BRIGHTNESS_VALUES = {"廟", "旺", "平", "閑", "陷", "—"}
BRIGHTNESS_REQUIRED_TABLES = {
    "brightness.fourteen_main",
    "brightness.stem_stars",
    "brightness.branch_stars",
    "brightness.month_stars",
    "brightness.hour_stars",
    "brightness.misc_stars",
}
BRIGHTNESS_STAR_COLUMNS = {
    "brightness.fourteen_main": {"紫微", "天機", "太陽", "武曲", "天同", "廉貞", "天府", "太陰", "貪狼", "巨門", "天相", "天梁", "七殺", "破軍"},
    "brightness.stem_stars": {"截空", "化忌", "化科", "化權", "化祿", "天福", "天官", "陀羅", "擎羊", "祿存", "天鉞", "天魁"},
    "brightness.branch_stars": {"鈴星", "火星", "破碎", "大耗", "天空", "天馬", "咸池", "劫煞", "華蓋", "孤辰", "寡宿", "天虛", "天哭", "解神", "天德", "鳳閣", "龍池", "天喜", "紅鸞"},
    "brightness.month_stars": {"天月", "陰煞", "天巫", "天姚", "天刑", "右弼", "左輔"},
    "brightness.hour_stars": {"封誥", "台輔", "地劫", "地空", "文曲", "文昌"},
    "brightness.misc_stars": {"天壽", "天才", "天使", "天傷", "天貴", "恩光", "八座", "三台", "旬空"},
}
BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]


def _load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Ruleset:
    directory: Path
    manifest: dict[str, Any]
    sources: dict[str, Any]
    documents: dict[str, Any]
    tables: dict[str, dict[str, Any]]
    parameters: dict[str, dict[str, Any]]

    def get(self, rule_id: str) -> dict[str, Any]:
        if rule_id in self.tables:
            return self.tables[rule_id]
        if rule_id in self.parameters:
            return self.parameters[rule_id]
        raise RuleNotFoundError(f"Rule not found: {rule_id}")

    def table(self, rule_id: str) -> dict[str, Any]:
        try:
            return self.tables[rule_id]
        except KeyError as exc:
            raise RuleNotFoundError(f"Table not found: {rule_id}") from exc

    def param(self, rule_id: str) -> dict[str, Any]:
        try:
            return self.parameters[rule_id]
        except KeyError as exc:
            raise RuleNotFoundError(f"Parameter rule not found: {rule_id}") from exc

    def summary(self) -> dict[str, Any]:
        return {
            "ruleset_version": self.manifest.get("ruleset_version", "unknown"),
            "source_count": len(self.sources),
            "table_count": len(self.tables),
            "parameter_count": len(self.parameters),
            "brightness_table_count": sum(1 for k in self.tables if k.startswith("brightness.")),
        }


def load_ruleset(directory: Path | None = None) -> Ruleset:
    root = Path(directory or DEFAULT_RULESET_DIR)
    manifest = _load_yaml(root / "manifest.yaml")
    files = manifest.get("files", [])
    docs: dict[str, Any] = {}
    for name in files:
        docs[name] = _load_yaml(root / name)
    sources_doc = docs.get("sources.yaml") or _load_yaml(root / "sources.yaml")
    sources = sources_doc.get("sources", {}) or {}
    tables: dict[str, dict[str, Any]] = {}
    parameters: dict[str, dict[str, Any]] = {}
    for name, doc in docs.items():
        if name == "sources.yaml":
            continue
        for rid, val in (doc.get("tables") or {}).items():
            if rid in tables or rid in parameters:
                raise RuleValidationError(f"Duplicate rule id: {rid}")
            tables[rid] = val
        for rid, val in (doc.get("parameters") or {}).items():
            if rid in tables or rid in parameters:
                raise RuleValidationError(f"Duplicate rule id: {rid}")
            parameters[rid] = val
    return Ruleset(root, manifest, sources, docs, tables, parameters)


def validate_ruleset(rules: Ruleset | Path | None = None) -> list[str]:
    if rules is None or isinstance(rules, Path):
        try:
            rules = load_ruleset(rules if isinstance(rules, Path) else None)
        except Exception as exc:  # noqa: BLE001
            return [str(exc)]
    errors: list[str] = []
    manifest = rules.manifest
    if not manifest.get("version"):
        errors.append("manifest: missing version")
    if not manifest.get("ruleset_version"):
        errors.append("manifest: missing ruleset_version")
    root = rules.directory
    for name in manifest.get("files", []):
        if not (root / name).exists():
            errors.append(f"manifest: missing file {name}")
    if not rules.sources:
        errors.append("sources: no sources defined")
    for sid, src in rules.sources.items():
        if not isinstance(src, dict):
            errors.append(f"sources[{sid}]: must be mapping")
            continue
        for field in ("work", "printed_page", "transcription", "file", "section", "lines"):
            if field in src and src[field] in (None, ""):
                errors.append(f"sources[{sid}]: empty field {field}")
    seen: set[str] = set()
    for kind, entries in (("table", rules.tables), ("parameter", rules.parameters)):
        for rid, val in entries.items():
            if rid in seen:
                errors.append(f"{rid}: duplicate id")
            seen.add(rid)
            if not isinstance(val, dict):
                errors.append(f"{rid}: {kind} entry must be mapping")
                continue
            if not isinstance(val.get("description"), str) or not val["description"].strip():
                errors.append(f"{rid}: missing description")
            srcs = val.get("source")
            if not isinstance(srcs, list) or not srcs:
                errors.append(f"{rid}: missing source list")
            else:
                for sid in srcs:
                    if sid not in rules.sources:
                        errors.append(f"{rid}: unknown source reference {sid}")
            if kind == "table":
                rows = val.get("rows")
                if rows is None:
                    errors.append(f"{rid}: missing rows")
                    continue
                if isinstance(rows, list):
                    if not rows:
                        errors.append(f"{rid}: empty rows")
                    columns = val.get("columns")
                    if columns:
                        for idx, row in enumerate(rows):
                            if not isinstance(row, dict):
                                errors.append(f"{rid}: row {idx} must be mapping")
                                continue
                            missing = [c for c in columns if c not in row]
                            if missing:
                                errors.append(f"{rid}: row {idx} missing columns {missing}")
                elif isinstance(rows, dict):
                    if not rows:
                        errors.append(f"{rid}: empty rows")
                    columns = val.get("columns")
                    for rkey, row in rows.items():
                        if not isinstance(row, dict):
                            errors.append(f"{rid}: row {rkey} must be mapping")
                            continue
                        if columns:
                            missing = [c for c in columns if c not in row]
                            if missing:
                                errors.append(f"{rid}: row {rkey} missing columns {missing}")
                else:
                    errors.append(f"{rid}: rows must be list or mapping")
                allowed = val.get("allowed_values")
                if allowed:
                    allowed_set = set(allowed)
                    if isinstance(rows, list):
                        for idx, row in enumerate(rows):
                            if isinstance(row, dict):
                                for k, v in row.items():
                                    if k in ("aliases",):
                                        continue
                                    if not isinstance(v, (list, dict)) and v not in allowed_set:
                                        errors.append(f"{rid}: row {idx} {k}={v!r} not in allowed values")
                    elif isinstance(rows, dict):
                        for rkey, row in rows.items():
                            if isinstance(row, dict):
                                for k, v in row.items():
                                    if not isinstance(v, (list, dict)) and v not in allowed_set:
                                        errors.append(f"{rid}: row {rkey} {k}={v!r} not in allowed values")
            else:
                if "value" not in val and "method" not in val and "order" not in val and "direction" not in val and "month_start_branch" not in val:
                    # parameters may contain arbitrary structured keys; only require non-empty payload beyond metadata
                    if len(set(val) - {"description", "source"}) == 0:
                        errors.append(f"{rid}: parameter has no data fields")

    # Brightness table strict checks
    for rid in BRIGHTNESS_REQUIRED_TABLES:
        if rid not in rules.tables:
            errors.append(f"{rid}: required brightness table missing")
            continue
        tbl = rules.tables[rid]
        if tbl.get("conflicts"):
            errors.append(f"{rid}: unresolved conflicts: {tbl.get('conflicts')}")
        rows = tbl.get("rows")
        columns = tbl.get("columns") or []
        if set(columns) != BRIGHTNESS_STAR_COLUMNS[rid]:
            errors.append(f"{rid}: column set mismatch: {set(columns) ^ BRIGHTNESS_STAR_COLUMNS[rid]}")
        if not isinstance(rows, dict) or set(rows) != set(BRANCHES):
            errors.append(f"{rid}: rows must cover exactly twelve branches")
            continue
        for br in BRANCHES:
            row = rows[br]
            for star in BRIGHTNESS_STAR_COLUMNS[rid]:
                if star not in row:
                    errors.append(f"{rid}: missing cell {br}/{star}")
                elif row[star] not in BRIGHTNESS_VALUES:
                    errors.append(f"{rid}: invalid brightness {br}/{star}={row[star]!r}")
    return errors


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(description="Validate the Ansheng ruleset")
    parser.add_argument("command", choices=["validate", "summary"], nargs="?", default="validate")
    parser.add_argument("--ruleset", default=None, help="Ruleset directory")
    args = parser.parse_args(argv)
    path = Path(args.ruleset) if args.ruleset else DEFAULT_RULESET_DIR
    try:
        rules = load_ruleset(path)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.command == "summary":
        print(json.dumps(rules.summary(), ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    errors = validate_ruleset(rules)
    if errors:
        print(f"ruleset invalid: {len(errors)} error(s)", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"ruleset valid: {json.dumps(rules.summary(), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
