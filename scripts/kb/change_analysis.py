"""Project 2.0 M2 change analysis: chart transform, temporal layer diff and pan diff."""
from __future__ import annotations

import copy
from typing import Any

from scripts.kb.provenance import ToolError, canonical_json, make_evidence_id, require_absolute_chart_file, sha256_domain
from zwds.chart import build_chart
from zwds.errors import CalendarError, ChartError, InputValidationError
from zwds.rules import load_ruleset, validate_ruleset
from zwds.state import (
    ALLOWED_LAYERS,
    PALACE_ORDER,
    YishuStateError,
    build_state_snapshot,
    validate_state_snapshot,
)
from zwds.transform import TransformError, build_transform_bundle, validate_transform_bundle

PAN_ALIASES = {
    "heaven": "heaven", "天盤": "heaven", "天盘": "heaven",
    "earth": "earth", "地盤": "earth", "地盘": "earth",
    "human": "human", "人盤": "human", "人盘": "human",
}
DIFF_FIELDS = [
    "branch", "stem", "natal_palace", "is_ming", "is_natal_ming",
    "is_shen_branch", "stars", "main_stars", "borrowed_from", "borrowed_stars", "relations",
]


def normalize_pan(value: Any) -> str:
    if value is None:
        return "heaven"
    if not isinstance(value, str) or not value.strip():
        raise ToolError("invalid_input", "pan must be heaven/earth/human")
    key = value.strip().lower()
    if key not in PAN_ALIASES:
        raise ToolError("invalid_input", f"pan must be heaven/earth/human: {value!r}")
    return PAN_ALIASES[key]


def chart_hash(chart: dict[str, Any]) -> str:
    return sha256_domain("chart", chart)


def state_hash(state: dict[str, Any], chart: dict[str, Any], layer: str, version: dict[str, Any]) -> str:
    return sha256_domain(
        "state",
        {
            "state": state,
            "layer": layer,
            "chart_hash": chart_hash(chart),
            "pan_type": chart.get("pan_type", "heaven"),
            "state_operator_version": version.get("engine_version"),
        },
    )


def _load_chart_from_request(req: dict[str, Any]) -> dict[str, Any]:
    if "chart" in req and "chart_file" in req:
        raise ToolError("invalid_input", "provide only one of chart or chart_file")
    if "chart_file" in req:
        path_val = req["chart_file"]
        if not isinstance(path_val, str) or not path_val.strip():
            raise ToolError("invalid_input", "chart_file must be a non-empty path string")
        path = require_absolute_chart_file(path_val)
        if not path.exists():
            raise ToolError("invalid_input", f"chart_file not found: {path_val}")
        import json

        try:
            chart = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ToolError("invalid_input", f"invalid chart_file JSON: {exc}") from exc
    elif "chart" in req:
        chart = req["chart"]
    else:
        raise ToolError("invalid_input", "chart JSON or chart_file is required")
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ToolError("invalid_input", "chart must be a JSON object with a non-empty palaces list")
    return chart


def _state_for_layer(chart: dict[str, Any], layer: str, *, context: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(layer, str) or layer not in ALLOWED_LAYERS:
        raise ToolError(
            "invalid_input",
            f"invalid layer: {layer!r}",
            details={"allowed_layers": sorted(ALLOWED_LAYERS)},
        )
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    available = ["natal"] + sorted(str(k) for k in layers if isinstance(layers.get(k), dict))
    if layer != "natal" and not isinstance(layers.get(layer), dict):
        details = {"layer": layer, "available_layers": available}
        if context:
            details.update(context)
        raise ToolError(
            "layer_unavailable",
            f"layer not available in chart: {layer}; cast chart with query for that layer",
            details=details,
        )
    try:
        state = build_state_snapshot(chart, layer=layer)
    except YishuStateError as exc:
        if "layer not available" in str(exc):
            details = {"layer": layer, "available_layers": available}
            if context:
                details.update(context)
            raise ToolError("layer_unavailable", str(exc), details=details) from exc
        raise ToolError("invalid_input", str(exc)) from exc
    errors = validate_state_snapshot(state)
    if errors:
        raise ToolError("invalid_input", "invalid state snapshot", details={"errors": errors})
    return state


def _operator_summary(op: dict[str, Any]) -> dict[str, Any]:
    delta = op.get("delta")
    if isinstance(delta, dict):
        if any(k in delta for k in ("added", "removed", "changed", "unchanged_count")):
            summary: dict[str, Any] = {
                "counts": {
                    k: (len(v) if isinstance(v, list) else v)
                    for k, v in delta.items() if k != "changed"
                }
            }
            if isinstance(delta.get("changed"), list):
                summary["changed_count"] = len(delta["changed"])
                summary["changed_sample"] = delta["changed"][:8]
        else:
            summary = copy.deepcopy(delta)
    elif isinstance(delta, list):
        changed = [
            x for x in delta
            if isinstance(x, dict) and x.get("changed")
        ]
        summary = {"count": len(delta), "changed_count": len(changed)}
        if changed:
            summary["changed_sample"] = copy.deepcopy(changed[:12])
    else:
        summary = delta
    return {
        "operator": op.get("operator"),
        "baseline_only": op.get("baseline_only"),
        "trigger": copy.deepcopy(op.get("trigger")),
        "delta_summary": summary,
    }


def _compact_transform_summary(bundle: dict[str, Any]) -> dict[str, Any]:
    base_state = bundle.get("base_state") or {}
    target_state = bundle.get("state") or {}
    return {
        "layer": bundle.get("layer"),
        "base_layer": bundle.get("base_layer"),
        "layer_metadata": copy.deepcopy(bundle.get("layer_metadata") or {}),
        "base_anchors": copy.deepcopy(base_state.get("anchors") or {}),
        "base_sihua": copy.deepcopy(base_state.get("sihua") or {}),
        "target_anchors": copy.deepcopy(target_state.get("anchors") or {}),
        "target_sihua": copy.deepcopy(target_state.get("sihua") or {}),
        "operators": [_operator_summary(op) for op in (bundle.get("operators") or []) if isinstance(op, dict)],
    }


def _compact_diff_result(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": result.get("schema_version"),
        "kind": result.get("kind"),
        "from": copy.deepcopy(result.get("from") or {}),
        "to": copy.deepcopy(result.get("to") or {}),
        "summary": copy.deepcopy(result.get("summary") or {}),
        "unchanged_palaces": copy.deepcopy(result.get("unchanged_palaces") or []),
        "palace_changes": [
            {
                "palace": pc.get("palace"),
                "branch_before": pc.get("branch_before"),
                "branch_after": pc.get("branch_after"),
                "changed_fields": sorted((pc.get("changed_fields") or {}).keys()),
            }
            for pc in (result.get("palace_changes") or [])
            if isinstance(pc, dict)
        ],
        "star_changes": [
            {"star": sc.get("star"), "change": sc.get("change")}
            for sc in (result.get("star_changes") or [])
            if isinstance(sc, dict)
        ],
        "sihua_changes": copy.deepcopy(result.get("sihua_changes") or []),
        "relation_changes": [
            {"palace": rc.get("palace")}
            for rc in (result.get("relation_changes") or [])
            if isinstance(rc, dict)
        ],
        "branch_to_palace_changes": copy.deepcopy(result.get("branch_to_palace_changes") or []),
        "borrow_changes": [
            {"palace": bc.get("palace")}
            for bc in (result.get("borrow_changes") or [])
            if isinstance(bc, dict)
        ],
        "delta_hash": result.get("delta_hash"),
        "evidence_id": result.get("evidence_id"),
        "compact": True,
        "semantic_note": result.get("semantic_note"),
    }


def transform_result(chart: dict[str, Any], layer: str, version: dict[str, Any], *, compact: bool = False) -> dict[str, Any]:
    state = _state_for_layer(chart, layer)
    try:
        bundle = build_transform_bundle(chart, layer=layer)
    except TransformError as exc:
        raise ToolError("invalid_input", str(exc)) from exc
    except YishuStateError as exc:
        raise ToolError("layer_unavailable", str(exc)) from exc
    bundle_errors = validate_transform_bundle(bundle)
    if bundle_errors:
        raise ToolError("invalid_input", "invalid transform bundle", details={"errors": bundle_errors})
    chash = chart_hash(chart)
    layer_state_hash = state_hash(state, chart, layer, version)
    transform_payload = {
        "bundle": bundle,
        "layer": layer,
        "chart_hash": chash,
        "state_hash": layer_state_hash,
        "pan_type": chart.get("pan_type", "heaven"),
        "transform_operator_version": version.get("engine_version"),
    }
    transform_hash = sha256_domain("transform", transform_payload)
    evidence_id = make_evidence_id(
        "transform",
        {"transform_hash": transform_hash, "chart_hash": chash, "layer": layer},
        version,
    )
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    available_layers = ["natal"] + sorted(str(k) for k in layers if isinstance(layers.get(k), dict))
    result: dict[str, Any] = {
        "layer": layer,
        "pan_type": chart.get("pan_type", "heaven"),
        "chart_hash": chash,
        "state_hash": layer_state_hash,
        "transform_hash": transform_hash,
        "available_layers": available_layers,
        "transform": bundle,
        "evidence_id": evidence_id,
        "semantic_note": "Deterministic state-transformation operators and deltas; not a prediction or fixed verdict.",
    }
    if compact:
        compact_result = {
            k: copy.deepcopy(v) for k, v in result.items() if k != "transform"
        }
        compact_result["compact"] = True
        compact_result["transform_summary"] = _compact_transform_summary(bundle)
        compact_result["full_result_omitted"] = True
        return compact_result
    return result


def _compact_star(star: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": star.get("name"),
        "category": star.get("category"),
        "brightness": star.get("brightness"),
        "sihua": sorted(str(x) for x in (star.get("sihua") or [])),
        "natal_sihua": sorted(str(x) for x in (star.get("natal_sihua") or [])),
    }


def _compact_borrow(node: dict[str, Any]) -> dict[str, Any] | None:
    if not node.get("borrowed_from"):
        return None
    return {
        "from": copy.deepcopy(node.get("borrowed_from")),
        "stars": sorted(str(s.get("name")) for s in (node.get("borrowed_stars") or []) if s.get("name")),
    }


def _palace_node_map(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(p["palace"]): p for p in (state.get("palaces") or []) if isinstance(p, dict)}


def _star_location_map(state: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for node in state.get("palaces") or []:
        if not isinstance(node, dict):
            continue
        for star in node.get("stars") or []:
            if not isinstance(star, dict) or not star.get("name"):
                continue
            out.setdefault(str(star["name"]), []).append({
                "branch": node.get("branch"),
                "palace": node.get("palace"),
                "category": star.get("category"),
                "brightness": star.get("brightness"),
                "sihua": sorted(str(x) for x in (star.get("sihua") or [])),
                "natal_sihua": sorted(str(x) for x in (star.get("natal_sihua") or [])),
            })
    for name in out:
        out[name].sort(key=lambda x: (str(x.get("branch")), str(x.get("palace"))))
    return out


def _sihua_locations(state: dict[str, Any]) -> dict[str, Any]:
    positions = (state.get("sihua") or {}).get("positions") or {}
    active = (state.get("sihua") or {}).get("active") or {}
    out: dict[str, Any] = {}
    for typ in ("化祿", "化權", "化科", "化忌"):
        pos = positions.get(typ)
        if isinstance(pos, dict):
            out[typ] = {
                "star": pos.get("star"),
                "branch": pos.get("branch"),
                "palace": pos.get("palace"),
            }
        else:
            out[typ] = {"star": active.get(typ), "branch": None, "palace": None}
    return out


def _relation_map_for_diff(state: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(state.get("relations") or {})


def _build_diff_payload(
    before_state: dict[str, Any],
    after_state: dict[str, Any],
    *,
    kind: str,
    from_label: str,
    to_label: str,
    before_hash: str,
    after_hash: str,
    from_pan: str,
    to_pan: str,
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    before_palaces = _palace_node_map(before_state)
    after_palaces = _palace_node_map(after_state)
    palace_changes: list[dict[str, Any]] = []
    unchanged_palaces: list[str] = []
    for pname in PALACE_ORDER:
        b = before_palaces.get(pname) or {}
        a = after_palaces.get(pname) or {}
        changed_fields: dict[str, Any] = {}
        for field in DIFF_FIELDS:
            if field in {"stars", "main_stars"}:
                bv = [_compact_star(s) for s in (b.get(field) or []) if isinstance(s, dict)]
                av = [_compact_star(s) for s in (a.get(field) or []) if isinstance(s, dict)]
            elif field == "borrowed_stars":
                bv = [
                    {**_compact_star(s), "source_branch": s.get("source_branch")}
                    for s in (b.get(field) or []) if isinstance(s, dict)
                ]
                av = [
                    {**_compact_star(s), "source_branch": s.get("source_branch")}
                    for s in (a.get(field) or []) if isinstance(s, dict)
                ]
            elif field == "relations":
                bv = copy.deepcopy(b.get(field) or {})
                av = copy.deepcopy(a.get(field) or {})
            else:
                bv = copy.deepcopy(b.get(field))
                av = copy.deepcopy(a.get(field))
            if canonical_json(bv) != canonical_json(av):
                changed_fields[field] = {"before": bv, "after": av}
        if changed_fields:
            palace_changes.append({
                "palace": pname,
                "branch_before": b.get("branch"),
                "branch_after": a.get("branch"),
                "changed_fields": changed_fields,
            })
        else:
            unchanged_palaces.append(pname)

    before_stars = _star_location_map(before_state)
    after_stars = _star_location_map(after_state)
    star_changes: list[dict[str, Any]] = []
    for name in sorted(set(before_stars) | set(after_stars)):
        bv = before_stars.get(name, [])
        av = after_stars.get(name, [])
        if canonical_json(bv) == canonical_json(av):
            continue
        if not bv:
            change = "added"
        elif not av:
            change = "removed"
        else:
            b_branches = sorted(str(x.get("branch")) for x in bv)
            a_branches = sorted(str(x.get("branch")) for x in av)
            if b_branches != a_branches:
                change = "moved"
            else:
                change = "brightness_or_sihua_changed"
        star_changes.append({"star": name, "change": change, "before": bv, "after": av})

    before_sihua = _sihua_locations(before_state)
    after_sihua = _sihua_locations(after_state)
    sihua_changes: list[dict[str, Any]] = []
    for typ in ("化祿", "化權", "化科", "化忌"):
        b = before_sihua[typ]
        a = after_sihua[typ]
        if canonical_json(b) != canonical_json(a):
            sihua_changes.append({"type": typ, "before": b, "after": a, "changed": True})

    before_relations = _relation_map_for_diff(before_state)
    after_relations = _relation_map_for_diff(after_state)
    relation_changes: list[dict[str, Any]] = []
    for pname in PALACE_ORDER:
        b = before_relations.get(pname)
        a = after_relations.get(pname)
        if canonical_json(b) != canonical_json(a):
            relation_changes.append({"palace": pname, "before": b, "after": a})

    before_b2p = before_state.get("branch_to_palace") or {}
    after_b2p = after_state.get("branch_to_palace") or {}
    branch_to_palace_changes = []
    for branch in sorted(set(before_b2p) | set(after_b2p)):
        if before_b2p.get(branch) != after_b2p.get(branch):
            branch_to_palace_changes.append({
                "branch": branch,
                "before": before_b2p.get(branch),
                "after": after_b2p.get(branch),
            })

    borrow_changes: list[dict[str, Any]] = []
    for pname in PALACE_ORDER:
        b = _compact_borrow(before_palaces.get(pname) or {})
        a = _compact_borrow(after_palaces.get(pname) or {})
        if canonical_json(b) != canonical_json(a):
            borrow_changes.append({"palace": pname, "before": b, "after": a})

    summary = {
        "palace_changed_count": len(palace_changes),
        "palace_unchanged_count": len(unchanged_palaces),
        "star_changed_count": len(star_changes),
        "sihua_changed_count": len(sihua_changes),
        "relation_changed_count": len(relation_changes),
        "branch_to_palace_changed_count": len(branch_to_palace_changes),
        "borrow_changed_count": len(borrow_changes),
    }
    payload: dict[str, Any] = {
        "schema_version": 1,
        "kind": kind,
        "from": {
            "label": from_label,
            "layer": before_state.get("layer"),
            "pan_type": from_pan,
            "state_hash": before_hash,
            "anchors": copy.deepcopy(before_state.get("anchors") or {}),
            "sihua": copy.deepcopy(before_state.get("sihua") or {}),
            "layer_metadata": copy.deepcopy(before_state.get("layer_metadata") or {}),
        },
        "to": {
            "label": to_label,
            "layer": after_state.get("layer"),
            "pan_type": to_pan,
            "state_hash": after_hash,
            "anchors": copy.deepcopy(after_state.get("anchors") or {}),
            "sihua": copy.deepcopy(after_state.get("sihua") or {}),
            "layer_metadata": copy.deepcopy(after_state.get("layer_metadata") or {}),
        },
        "palace_changes": palace_changes,
        "unchanged_palaces": unchanged_palaces,
        "star_changes": star_changes,
        "sihua_changes": sihua_changes,
        "relation_changes": relation_changes,
        "branch_to_palace_changes": branch_to_palace_changes,
        "borrow_changes": borrow_changes,
        "summary": summary,
        "semantic_note": "Deterministic before/after structural delta; no silent fallback and no fixed prediction.",
    }
    if extra_meta:
        payload["meta"] = copy.deepcopy(extra_meta)
    return payload


def _finalize_diff(payload: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    delta_hash = sha256_domain("diff", payload)
    out = dict(payload)
    out["delta_hash"] = delta_hash
    out["evidence_id"] = make_evidence_id(
        "diff",
        {
            "delta_hash": delta_hash,
            "from_state_hash": payload["from"]["state_hash"],
            "to_state_hash": payload["to"]["state_hash"],
        },
        version,
    )
    return out


def layer_diff_result(
    chart: dict[str, Any],
    from_layer: str,
    to_layer: str,
    version: dict[str, Any],
    *,
    include_states: bool = False,
) -> dict[str, Any]:
    before_state = _state_for_layer(chart, from_layer)
    after_state = _state_for_layer(chart, to_layer)
    before_hash = state_hash(before_state, chart, from_layer, version)
    after_hash = state_hash(after_state, chart, to_layer, version)
    pan = str(chart.get("pan_type") or "heaven")
    payload = _build_diff_payload(
        before_state,
        after_state,
        kind="layer",
        from_label=f"layer:{from_layer}",
        to_label=f"layer:{to_layer}",
        before_hash=before_hash,
        after_hash=after_hash,
        from_pan=pan,
        to_pan=pan,
        extra_meta={"chart_hash": chart_hash(chart)},
    )
    if include_states:
        payload["before_state"] = copy.deepcopy(before_state)
        payload["after_state"] = copy.deepcopy(after_state)
    return _finalize_diff(payload, version)


def _validate_birth_for_pan_diff(birth: Any) -> dict[str, Any]:
    if not isinstance(birth, dict):
        raise ToolError("invalid_input", "birth must be a JSON object")
    return copy.deepcopy(birth)


def pan_diff_result(
    birth: dict[str, Any],
    from_pan: str,
    to_pan: str,
    version: dict[str, Any],
    *,
    query: dict[str, Any] | None = None,
    layer: str = "natal",
    include_states: bool = False,
) -> dict[str, Any]:
    birth = _validate_birth_for_pan_diff(birth)
    from_pan = normalize_pan(from_pan)
    to_pan = normalize_pan(to_pan)
    if query is not None and not isinstance(query, dict):
        raise ToolError("invalid_input", "query must be a JSON object")
    if not isinstance(layer, str) or layer not in ALLOWED_LAYERS:
        raise ToolError("invalid_input", f"invalid layer: {layer!r}", details={"allowed_layers": sorted(ALLOWED_LAYERS)})
    try:
        ruleset = load_ruleset()
    except Exception as exc:  # noqa: BLE001
        raise ToolError("internal_error", f"ruleset load failed: {exc}") from exc
    errors = validate_ruleset(ruleset)
    if errors:
        raise ToolError("internal_error", "ruleset validation failed", details={"errors": errors[:5]})
    charts: dict[str, dict[str, Any]] = {}
    for pan in (from_pan, to_pan):
        if pan in charts:
            continue
        try:
            charts[pan] = build_chart(birth, ruleset=ruleset, pan_type=pan, query=query or None)
        except (InputValidationError, CalendarError, ChartError, ValueError, KeyError, TypeError) as exc:
            raise ToolError("invalid_input", str(exc), details={"pan_type": pan}) from exc
    before_chart = charts[from_pan]
    after_chart = charts[to_pan]
    before_state = _state_for_layer(before_chart, layer, context={"pan_type": from_pan})
    after_state = _state_for_layer(after_chart, layer, context={"pan_type": to_pan})
    before_hash = state_hash(before_state, before_chart, layer, version)
    after_hash = state_hash(after_state, after_chart, layer, version)
    payload = _build_diff_payload(
        before_state,
        after_state,
        kind="pan",
        from_label=f"pan:{from_pan}",
        to_label=f"pan:{to_pan}",
        before_hash=before_hash,
        after_hash=after_hash,
        from_pan=from_pan,
        to_pan=to_pan,
        extra_meta={
            "from_chart_hash": chart_hash(before_chart),
            "to_chart_hash": chart_hash(after_chart),
            "layer": layer,
            "from_pan_metadata": copy.deepcopy(before_chart.get("pan_metadata") or {}),
            "to_pan_metadata": copy.deepcopy(after_chart.get("pan_metadata") or {}),
        },
    )
    if include_states:
        payload["before_state"] = copy.deepcopy(before_state)
        payload["after_state"] = copy.deepcopy(after_state)
    return _finalize_diff(payload, version)


CHART_TRANSFORM_ALLOWED = {"chart", "chart_file", "layer", "compact"}
CHART_DIFF_ALLOWED = {
    "chart", "chart_file", "from_layer", "to_layer", "birth", "query",
    "from_pan", "to_pan", "layer", "include_states", "compact",
}


def tool_chart_transform(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    extra = sorted(set(req) - CHART_TRANSFORM_ALLOWED)
    if extra:
        raise ToolError("invalid_input", f"chart.transform has unknown field(s): {', '.join(extra)}")
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    chart = _load_chart_from_request(req)
    layer = req.get("layer", "natal")
    if not isinstance(layer, str) or not layer.strip():
        raise ToolError("invalid_input", "layer must be a non-empty string")
    return transform_result(chart, layer.strip().lower(), version, compact=compact)


def tool_chart_diff(req: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    extra = sorted(set(req) - CHART_DIFF_ALLOWED)
    if extra:
        if "pan_type" in extra:
            raise ToolError(
                "invalid_input",
                "chart.diff pan comparison uses from_pan and to_pan; pan_type is not accepted",
                details={
                    "unknown_fields": extra,
                    "allowed_fields": sorted(CHART_DIFF_ALLOWED),
                    "hint": "use from_pan/to_pan for pan comparison",
                },
            )
        raise ToolError("invalid_input", f"chart.diff has unknown field(s): {', '.join(extra)}")
    include_states = req.get("include_states", False)
    if not isinstance(include_states, bool):
        raise ToolError("invalid_input", "include_states must be a boolean")
    compact = req.get("compact", False)
    if not isinstance(compact, bool):
        raise ToolError("invalid_input", "compact must be a boolean")
    has_chart = "chart" in req or "chart_file" in req
    has_pan_mode = "birth" in req or "from_pan" in req or "to_pan" in req
    if has_chart and has_pan_mode:
        raise ToolError("invalid_input", "chart.diff accepts either chart layer mode or birth pan mode, not both")
    if has_chart:
        chart = _load_chart_from_request(req)
        from_layer = req.get("from_layer", "natal")
        to_layer = req.get("to_layer")
        if not isinstance(from_layer, str) or not from_layer.strip():
            raise ToolError("invalid_input", "from_layer must be a non-empty string")
        if not isinstance(to_layer, str) or not to_layer.strip():
            raise ToolError("invalid_input", "to_layer is required for chart layer diff")
        result = layer_diff_result(
            chart,
            from_layer.strip().lower(),
            to_layer.strip().lower(),
            version,
            include_states=include_states,
        )
        return _compact_diff_result(result) if compact else result
    if "birth" not in req:
        raise ToolError("invalid_input", "chart.diff requires chart/chart_file or birth with from_pan/to_pan")
    if "from_pan" not in req or "to_pan" not in req:
        raise ToolError("invalid_input", "pan diff requires from_pan and to_pan")
    layer = req.get("layer", "natal")
    if not isinstance(layer, str) or not layer.strip():
        raise ToolError("invalid_input", "layer must be a non-empty string")
    result = pan_diff_result(
        req["birth"],
        req["from_pan"],
        req["to_pan"],
        version,
        query=req.get("query"),
        layer=layer.strip().lower(),
        include_states=include_states,
    )
    return _compact_diff_result(result) if compact else result
