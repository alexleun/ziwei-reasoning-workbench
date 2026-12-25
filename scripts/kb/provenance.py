"""Canonical JSON, deterministic hashing, provenance and version helpers (Project 2.0 v0).

This module is dependency-light and is shared by the v0 agent tool contract
(`scripts.kb.agent_tools`) and its tests.  It deliberately contains no
randomness, timestamps or mutable global caches so hashes are reproducible
across processes and machines.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOL_SCHEMA_VERSION = "2.0.0"
SPEC_VERSION = "2.0.0-draft"
CHART_SCHEMA_VERSION = "1.0"
SUMMARY_PATH = ROOT / "docs/kb/index/summary.json"
ANSHING_MANIFEST_PATH = ROOT / "docs/kb/rules/anshing/manifest.yaml"

# Structured CLI error codes and their deterministic process exit codes.
EXIT_CODES: dict[str, int] = {
    "internal_error": 1,
    "index_unavailable": 1,
    "invalid_input": 2,
    "invalid_json": 2,
    "invalid_cursor": 2,
    "cursor_out_of_range": 2,
    "budget_exceeded": 2,
    "query_too_long": 2,
    "layer_unavailable": 3,
    "not_found": 4,
    "quarantined": 5,
    "validation_failed": 6,
    "session_integrity_error": 7,
    "missing_evidence": 7,
    "version_mismatch": 8,
    "replay_mismatch": 9,
    "session_budget_exceeded": 10,
    "invalid_handle": 2,
}


class ToolError(Exception):
    """A structured, agent-readable tool failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: Any = None,
        exit_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.exit_code = exit_code if exit_code is not None else EXIT_CODES.get(code, 1)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            payload["details"] = self.details
        return payload


def require_absolute_chart_file(path_val: Any) -> Path:
    """Validate a chart_file request path before any filesystem lookup.

    Relative paths are rejected deterministically so a failed call cannot later
    change outcome when a file appears under the current working directory.
    """
    if not isinstance(path_val, str) or not path_val.strip():
        raise ToolError("invalid_input", "chart_file must be a non-empty path string")
    path = Path(path_val)
    if not path.is_absolute():
        raise ToolError(
            "invalid_input",
            f"chart_file must be an absolute path for deterministic replay: {path_val!r}; "
            "save chart JSON to an absolute path and retry",
            details={"chart_file": path_val, "requires_absolute_path": True},
        )
    return path


def _validate_json_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite float not allowed in canonical JSON at {path}")
        return
    if isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _validate_json_value(item, f"{path}[{idx}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"non-string dict key not allowed in canonical JSON at {path}: {key!r}")
            _validate_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"unsupported type for canonical JSON at {path}: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    """Return canonical JSON: UTF-8, sorted keys, compact separators, no NaN/Inf."""
    _validate_json_value(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def canonical_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def sha256_domain(domain: str, value: Any) -> str:
    """Hash a canonical JSON value with a domain separator.

    Format: ``sha256:<domain>:<hex>``.
    """
    if not isinstance(domain, str) or not domain.strip():
        raise ValueError("hash domain must be a non-empty string")
    digest = hashlib.sha256(canonical_bytes(value)).hexdigest()
    return f"sha256:{domain}:{digest}"


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request_hash(request: Any) -> str:
    return sha256_domain("request", request)


def version_hash(version: dict[str, Any]) -> str:
    return sha256_domain("version", version)


def result_hash(tool: str, result: Any, version: dict[str, Any]) -> str:
    return sha256_domain(
        "result",
        {"tool": tool, "result": result, "version_hash": version_hash(version)},
    )


def make_evidence_id(kind: str, payload: Any, version: dict[str, Any]) -> str:
    """Create a deterministic, tool-owned evidence identifier."""
    digest = sha256_domain(
        f"evidence-{kind}",
        {"kind": kind, "payload": payload, "version_hash": version_hash(version)},
    )
    return f"evidence:{kind}:{digest.split(':')[-1]}"


def _load_summary() -> dict[str, Any]:
    if not SUMMARY_PATH.exists():
        return {}
    try:
        data = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def _load_anshing_version() -> str | None:
    if not ANSHING_MANIFEST_PATH.exists():
        return None
    try:
        data = yaml.safe_load(ANSHING_MANIFEST_PATH.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return None
    val = data.get("ruleset_version") if isinstance(data, dict) else None
    return str(val) if val is not None else None


@lru_cache(maxsize=1)
def _source_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        commit = proc.stdout.strip()
        if proc.returncode == 0 and len(commit) == 40 and all(c in "0123456789abcdef" for c in commit):
            return commit
    except Exception:  # noqa: BLE001
        pass
    return "unknown"


@lru_cache(maxsize=1)
def _source_content_hash() -> str:
    """Hash deterministic source files so replay detects code changes even without git."""
    paths: list[Path] = []
    for pattern in (
        "scripts/kb/*.py",
        "scripts/inference/*.py",
        "zwds/*.py",
        "scripts/check.py",
        ".opencode/skills/*/SKILL.md",
        "docs/TOOL_CONTRACT.md",
    ):
        paths.extend(ROOT.glob(pattern))
    # Also include the current module itself even if called from elsewhere.
    paths.append(Path(__file__).resolve())
    existing = sorted({p.resolve() for p in paths if p.exists()}, key=lambda p: str(p.relative_to(ROOT)).replace("\\", "/"))
    digest = hashlib.sha256()
    for path in existing:
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\n")
    return f"sha256:source:{digest.hexdigest()}"


def version_metadata() -> dict[str, Any]:
    """Return the canonical version tuple for chart/knowledge/session outputs."""
    import zwds

    summary = _load_summary()
    return {
        "engine_version": str(getattr(zwds, "__version__", "unknown")),
        "source_commit": _source_commit(),
        "source_content_hash": _source_content_hash(),
        "tool_schema_version": TOOL_SCHEMA_VERSION,
        "spec_version": SPEC_VERSION,
        "chart_schema_version": CHART_SCHEMA_VERSION,
        "anshing_ruleset_version": _load_anshing_version(),
        "knowledge_version": summary.get("knowledge_version"),
        "assertion_version": summary.get("assertion_version"),
        "inference_ruleset_version": summary.get("ruleset_version"),
        "knowledge_index_schema_version": summary.get("schema_version"),
        "knowledge_index_version": summary.get("index_version"),
        "index_hash": summary.get("content_hash"),
    }
