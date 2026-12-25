"""Load and validate the 24 reasoning-trace fixtures for original examples."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from scripts.inference.engine import _apply_op
from scripts.inference.facts import resolve_fact
from scripts.inference.schema import (
    ALLOWED_LAYER_SCOPES,
    ALLOWED_MODALITIES,
    ALLOWED_REASONING_MOVES,
    fact_domain,
    validate_condition,
)
from zwds.chart import build_chart
from zwds.rules import load_ruleset as load_anshing_rules

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TRACE_DIR = ROOT / "tests/fixtures/inference_cases"
DEFAULT_CHART_DIR = ROOT / "tests/fixtures/anshing_cases"
PALACE_NAMES = {
    "命宮", "兄弟宮", "夫妻宮", "子女宮", "財帛宮", "疾厄宮",
    "遷移宮", "交友宮", "事業宮", "田宅宮", "福德宮", "父母宮",
}
PAN_VALUES = {"heaven", "earth", "human"}


class TraceError(RuntimeError):
    """Base error for reasoning-trace fixtures."""


def load_chart_fixtures(directory: Path | str | None = None) -> dict[str, dict[str, Any]]:
    root = Path(directory or DEFAULT_CHART_DIR)
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
        if isinstance(doc, dict) and doc.get("case_id"):
            out[str(doc["case_id"])] = doc
    return out


def load_traces(directory: Path | str | None = None) -> list[dict[str, Any]]:
    root = Path(directory or DEFAULT_TRACE_DIR)
    if not root.exists():
        raise TraceError(f"Trace fixture directory not found: {root}")
    traces: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
        if not isinstance(doc, dict):
            raise TraceError(f"{path}: trace must be a mapping")
        doc = dict(doc)
        doc["_path"] = str(path)
        traces.append(doc)
    return traces


def _validate_predicate_fields(
    obs: dict[str, Any], path: str, errors: list[str]
) -> bool:
    pred = {k: obs[k] for k in ("fact", "op", "value") if k in obs}
    if set(pred) != {"fact", "op", "value"}:
        errors.append(f"{path}: observation requires fact, op and value")
        return False
    for err in validate_condition({"all": [pred]}):
        errors.append(f"{path}: {err}")
        return False
    if fact_domain(pred["fact"]) != "chart":
        errors.append(f"{path}: trace observations must use chart facts, got {pred['fact']!r}")
        return False
    return True


def _validate_trace(
    trace: dict[str, Any],
    fixture: dict[str, Any],
    *,
    all_case_ids: set[str],
    ansing_ruleset: Any | None,
) -> list[str]:
    errors: list[str] = []
    cid = trace.get("case_id") or "<trace>"
    name = trace.get("name") or cid
    label = f"[{name} / {cid}]"
    if trace.get("schema_version") != 1:
        errors.append(f"{label} schema_version must be 1")
    for field in ("case_id", "name", "chart_fixture", "source_notes"):
        if not isinstance(trace.get(field), str) or not trace.get(field, "").strip():
            errors.append(f"{label}: missing or empty {field}")
    if trace.get("case_id") != fixture.get("case_id"):
        errors.append(f"{label}: case_id does not match chart fixture")
    if trace.get("chart_fixture") != fixture.get("case_id"):
        errors.append(f"{label}: chart_fixture must reference {fixture.get('case_id')}")
    if trace.get("name") != fixture.get("name"):
        errors.append(f"{label}: name does not match chart fixture name {fixture.get('name')!r}")
    focus = trace.get("focus")
    if not isinstance(focus, list) or not focus:
        errors.append(f"{label}: focus must be a non-empty list")
    else:
        for idx, item in enumerate(focus):
            if not isinstance(item, dict):
                errors.append(f"{label}: focus[{idx}] must be a mapping")
                continue
            kind, value = item.get("kind"), item.get("value")
            if kind not in {"palace", "layer", "pan"}:
                errors.append(f"{label}: focus[{idx}] invalid kind {kind!r}")
            elif not isinstance(value, str) or not value.strip():
                errors.append(f"{label}: focus[{idx}] missing value")
            elif kind == "palace" and value not in PALACE_NAMES:
                errors.append(f"{label}: focus[{idx}] invalid palace {value!r}")
            elif kind == "layer" and value not in ALLOWED_LAYER_SCOPES:
                errors.append(f"{label}: focus[{idx}] invalid layer {value!r}")
            elif kind == "pan" and value not in PAN_VALUES:
                errors.append(f"{label}: focus[{idx}] invalid pan {value!r}")
    moves = trace.get("reasoning_moves")
    if not isinstance(moves, list) or not moves:
        errors.append(f"{label}: reasoning_moves must be a non-empty list")
    else:
        if len(moves) != len(set(str(m) for m in moves)):
            errors.append(f"{label}: reasoning_moves contains duplicates")
        for move in moves:
            if move not in ALLOWED_REASONING_MOVES:
                errors.append(f"{label}: invalid reasoning_move {move!r}")
    modality = trace.get("modality")
    if modality not in ALLOWED_MODALITIES:
        errors.append(f"{label}: invalid modality {modality!r}")
    observations = trace.get("observations")
    if not isinstance(observations, list) or not observations:
        errors.append(f"{label}: observations must be a non-empty list")
        observations = []
    contrast_case = trace.get("contrast_case")
    if not isinstance(contrast_case, str) or not contrast_case.strip():
        errors.append(f"{label}: missing contrast_case")
    elif contrast_case == cid:
        errors.append(f"{label}: contrast_case cannot reference itself")
    elif contrast_case not in all_case_ids:
        errors.append(f"{label}: contrast_case not found: {contrast_case}")
    if not isinstance(trace.get("contrast_note"), str) or not trace.get("contrast_note", "").strip():
        errors.append(f"{label}: missing or empty contrast_note")
    pages = trace.get("source_pages")
    if not isinstance(pages, list) or not pages or not all(
        isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in pages
    ):
        errors.append(f"{label}: source_pages must be a non-empty list of positive integers")
    elif isinstance(fixture.get("chart_page"), int) and fixture["chart_page"] not in pages:
        errors.append(f"{label}: source_pages must include chart_page {fixture['chart_page']}")

    mode = fixture.get("mode")
    for idx, obs in enumerate(observations):
        path = f"{label} observations[{idx}]"
        if not isinstance(obs, dict):
            errors.append(f"{path}: must be a mapping")
            continue
        if not isinstance(obs.get("source_page"), int) or isinstance(obs.get("source_page"), bool) or obs.get("source_page") <= 0:
            errors.append(f"{path}: source_page must be a positive integer")
        if mode == "chart_only":
            if not isinstance(obs.get("statement"), str) or not obs.get("statement", "").strip():
                errors.append(f"{path}: chart-only observation requires non-empty statement")
            continue
        if not _validate_predicate_fields(obs, path, errors):
            continue
        scope = obs.get("scope", "natal")
        if scope not in ALLOWED_LAYER_SCOPES:
            errors.append(f"{path}: invalid observation scope {scope!r}")

    if mode == "chart_only":
        limitations = str(fixture.get("limitations") or "")
        if "未印出生年月日時" not in limitations:
            errors.append(f"{label}: chart-only fixture is missing birth-data limitation note")
        if trace.get("query") is not None:
            errors.append(f"{label}: chart-only trace must not provide engine query")
        return errors

    if mode != "engine":
        errors.append(f"{label}: unknown chart fixture mode {mode!r}")
        return errors

    if trace.get("query") is not None and not isinstance(trace.get("query"), dict):
        errors.append(f"{label}: query must be a mapping when present")
        return errors
    try:
        ruleset = ansing_ruleset or load_anshing_rules()
        chart = build_chart(
            fixture.get("input"),
            ruleset=ruleset,
            pan_type=fixture.get("pan_type", "heaven"),
            query=trace.get("query"),
        )
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{label}: failed to build chart from fixture: {exc}")
        return errors

    palace_names = {p["palace"] for p in chart.get("palaces", [])}
    if isinstance(focus, list):
        for idx, item in enumerate(focus):
            if not isinstance(item, dict):
                continue
            kind, value = item.get("kind"), item.get("value")
            if kind == "palace" and value in PALACE_NAMES and value not in palace_names:
                errors.append(f"{label}: focus[{idx}] palace not found in chart: {value}")
            elif kind == "layer" and value in ALLOWED_LAYER_SCOPES:
                if value not in {"natal", "pan_variant"} and value not in (chart.get("layers") or {}):
                    errors.append(f"{label}: focus[{idx}] layer not available: {value}")
            elif kind == "pan" and value in PAN_VALUES and value != chart.get("pan_type"):
                errors.append(
                    f"{label}: focus[{idx}] pan {value!r} does not match chart pan {chart.get('pan_type')!r}"
                )

    if mode == "engine":
        for idx, obs in enumerate(observations):
            if not isinstance(obs, dict):
                continue
            path = f"{label} observations[{idx}]"
            if "statement" in obs and not {"fact", "op", "value"} <= set(obs):
                errors.append(f"{path}: engine observation requires executable fact/op/value")
                continue
            if not {"fact", "op", "value"} <= set(obs):
                errors.append(f"{path}: engine observation requires executable fact/op/value")
                continue
            scope = obs.get("scope", "natal")
            if scope not in ALLOWED_LAYER_SCOPES:
                continue
            fact = obs["fact"]
            try:
                result = resolve_fact(chart, fact, scope)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path}: fact query failed: {exc}")
                continue
            if not result.found:
                errors.append(
                    f"{path}: observation fact not found: {fact} ({result.reason or 'missing_fact'})"
                )
                continue
            truth = _apply_op(obs["op"], result.value, obs["value"])
            if truth is not True:
                errors.append(
                    f"{path}: observation not true: {fact} {obs['op']} {obs['value']!r}, "
                    f"actual={result.value!r}"
                )
    return errors


def validate_traces(
    trace_dir: Path | str | None = None,
    fixture_dir: Path | str | None = None,
    *,
    traces: list[dict[str, Any]] | None = None,
    ansing_ruleset: Any | None = None,
) -> list[str]:
    try:
        fixtures = load_chart_fixtures(fixture_dir)
    except Exception as exc:  # noqa: BLE001
        return [f"Unable to load chart fixtures: {exc}"]
    if traces is None:
        try:
            traces = load_traces(trace_dir)
        except Exception as exc:  # noqa: BLE001
            return [f"Unable to load traces: {exc}"]
    errors: list[str] = []
    if len(traces) != 24:
        errors.append(f"trace count {len(traces)} != 24")
    ids = [t.get("case_id") for t in traces if isinstance(t, dict)]
    if len(ids) != len(set(ids)):
        errors.append("duplicate case_id in reasoning traces")
    expected_ids = set(fixtures)
    if set(ids) != expected_ids:
        missing = sorted(expected_ids - set(ids))
        extra = sorted(str(x) for x in (set(ids) - expected_ids))
        if missing:
            errors.append(f"missing traces for cases: {missing}")
        if extra:
            errors.append(f"unknown trace case ids: {extra}")
    for trace in traces:
        if not isinstance(trace, dict):
            errors.append("trace must be a mapping")
            continue
        cid = trace.get("case_id")
        fixture = fixtures.get(str(cid))
        if fixture is None:
            continue
        errors.extend(
            _validate_trace(
                trace,
                fixture,
                all_case_ids=expected_ids,
                ansing_ruleset=ansing_ruleset,
            )
        )
    return errors


def summary(traces: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    traces = traces if traces is not None else load_traces()
    fixtures = load_chart_fixtures()
    moves = Counter(
        str(move)
        for trace in traces
        for move in (trace.get("reasoning_moves") or [])
    )
    modalities = Counter(str(t.get("modality")) for t in traces)
    modes = Counter(
        str(fixtures.get(str(t.get("case_id")), {}).get("mode", "<unknown>")) for t in traces
    )
    focus_kinds = Counter(
        str(item.get("kind"))
        for trace in traces
        for item in (trace.get("focus") or [])
        if isinstance(item, dict)
    )
    return {
        "trace_count": len(traces),
        "mode_counts": {k: int(modes[k]) for k in sorted(modes)},
        "focus_kind_counts": {k: int(focus_kinds[k]) for k in sorted(focus_kinds)},
        "reasoning_move_counts": {k: int(moves[k]) for k in sorted(moves)},
        "modality_counts": {k: int(modalities[k]) for k in sorted(modalities)},
        "observation_count": sum(len(t.get("observations") or []) for t in traces),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Validate or summarize 24 reasoning trace fixtures")
    parser.add_argument("command", choices=["validate", "summary"], nargs="?", default="validate")
    parser.add_argument("--traces", default=None, help="Trace fixture directory")
    parser.add_argument("--fixtures", default=None, help="Chart fixture directory")
    args = parser.parse_args(argv)
    try:
        traces = load_traces(args.traces)
        if args.command == "summary":
            print(json.dumps(summary(traces), ensure_ascii=False, sort_keys=True, indent=2))
            return 0
        errors = validate_traces(args.traces, args.fixtures, traces=traces)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if errors:
        print(f"reasoning traces invalid: {len(errors)} error(s)", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(
        "reasoning traces valid: "
        + json.dumps(summary(traces), ensure_ascii=False, sort_keys=True)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
