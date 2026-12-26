"""Deterministic Yishu state-field snapshot for transformation reasoning."""
from __future__ import annotations

import copy
from typing import Any

from .calendar import BRANCHES

PALACE_ORDER = [
    "命宮", "兄弟宮", "夫妻宮", "子女宮", "財帛宮", "疾厄宮",
    "遷移宮", "交友宮", "事業宮", "田宅宮", "福德宮", "父母宮",
]
CATEGORY_ORDER = {"主曜": 0, "輔曜": 1, "佐曜": 2, "煞曜": 3, "雜曜": 4, "神煞": 5}
ALLOWED_LAYERS = {"natal", "big_limit", "annual", "monthly", "daily", "hourly"}


class YishuStateError(RuntimeError):
    """Raised for malformed chart data or unavailable transformation layer."""


def _sihua_reverse(sihua: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not isinstance(sihua, dict):
        return out
    for typ in ("化祿", "化權", "化科", "化忌"):
        star = sihua.get(typ)
        if isinstance(star, str) and star:
            out.setdefault(star, []).append(typ)
    return out


def _star_record(name: str, meta: dict[str, Any], active_reverse: dict[str, list[str]], natal_reverse: dict[str, list[str]]) -> dict[str, Any]:
    return {
        "name": name,
        "category": str(meta.get("category") or "雜曜"),
        "brightness": meta.get("brightness"),
        "sihua": list(active_reverse.get(name) or []),
        "natal_sihua": list(natal_reverse.get(name) or []),
    }


def _sort_stars(stars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(stars, key=lambda s: (CATEGORY_ORDER.get(str(s.get("category")), 9), str(s.get("name"))))


def _layer_object(chart: dict[str, Any], layer: str) -> dict[str, Any] | None:
    if layer == "natal":
        return None
    layers = chart.get("layers")
    if not isinstance(layers, dict) or layer not in layers:
        raise YishuStateError(f"layer not available in chart: {layer}; cast chart with query for that layer")
    obj = layers.get(layer)
    if not isinstance(obj, dict):
        raise YishuStateError(f"invalid chart layer object: {layer}")
    return obj


def _natal_star_meta(chart: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]]]:
    meta: dict[str, dict[str, Any]] = {}
    branch_stars: dict[str, set[str]] = {b: set() for b in BRANCHES}
    for palace in chart.get("palaces") or []:
        if not isinstance(palace, dict) or palace.get("branch") not in BRANCHES:
            continue
        branch = str(palace["branch"])
        for star in palace.get("stars") or []:
            if isinstance(star, dict) and star.get("name"):
                name = str(star["name"])
                branch_stars[branch].add(name)
                meta.setdefault(name, {
                    "category": star.get("category"),
                    "brightness": star.get("brightness"),
                })
    return meta, branch_stars


def build_state_snapshot(chart: dict[str, Any], *, layer: str = "natal") -> dict[str, Any]:
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise YishuStateError("Invalid chart JSON: expected object with non-empty palaces list")
    if layer not in ALLOWED_LAYERS:
        raise YishuStateError(f"invalid layer: {layer}")
    layer_obj = _layer_object(chart, layer)
    natal_sihua = chart.get("sihua") if isinstance(chart.get("sihua"), dict) else {}
    active_sihua = (layer_obj.get("sihua") if isinstance(layer_obj, dict) and isinstance(layer_obj.get("sihua"), dict) else natal_sihua)
    natal_reverse = _sihua_reverse(natal_sihua)
    active_reverse = _sihua_reverse(active_sihua)
    star_meta, natal_branch_names = _natal_star_meta(chart)
    relations = chart.get("relations") if isinstance(chart.get("relations"), dict) else {}
    natal_ming_branch = str(chart.get("ming_branch") or "")
    natal_shen_branch = str(chart.get("shen_branch") or "")

    if layer_obj is None:
        raw_palaces = [p for p in chart.get("palaces") or [] if isinstance(p, dict) and p.get("branch") in BRANCHES]
        layer_ming_branch = natal_ming_branch
        layer_meta = {
            "layer": "natal",
            "description": "本命盤",
        }
    else:
        raw_palaces = [p for p in layer_obj.get("palaces") or [] if isinstance(p, dict) and p.get("branch") in BRANCHES]
        layer_ming_branch = str(layer_obj.get("ming_branch") or "")
        layer_meta = {
            "layer": layer,
            "description": {
                "big_limit": "大限",
                "annual": "流年",
                "monthly": "流月",
                "daily": "流日",
                "hourly": "流時",
            }.get(layer, layer),
            "ming_branch": layer_ming_branch,
            "palace_ganzhi": layer_obj.get("palace_ganzhi"),
            "year_ganzhi": layer_obj.get("year_ganzhi"),
            "month_ganzhi": layer_obj.get("month_ganzhi"),
            "day_ganzhi": layer_obj.get("day_ganzhi"),
            "hour_ganzhi": layer_obj.get("hour_ganzhi"),
            "age": layer_obj.get("age"),
            "age_start": layer_obj.get("age_start"),
            "age_end": layer_obj.get("age_end"),
            "order": layer_obj.get("order"),
            "lunar_month": layer_obj.get("lunar_month"),
            "lunar_day": layer_obj.get("lunar_day"),
            "leap": layer_obj.get("leap"),
            "leap_rule": layer_obj.get("leap_rule"),
            "solar_date_range": copy.deepcopy(layer_obj.get("solar_date_range")),
            "time_range": copy.deepcopy(layer_obj.get("time_range")),
            "dou_jun": layer_obj.get("dou_jun"),
            "hour_branch": layer_obj.get("hour_branch"),
        }

    branch_to_stem = {
        str(p.get("branch")): p.get("stem")
        for p in chart.get("palaces") or []
        if isinstance(p, dict) and p.get("branch")
    }
    branch_to_natal_palace = {
        str(p.get("branch")): str(p.get("palace"))
        for p in chart.get("palaces") or []
        if isinstance(p, dict) and p.get("branch") and p.get("palace")
    }
    branch_to_natal_palace1 = {
        str(p.get("branch")): str(p.get("palace"))
        for p in chart.get("palaces") or []
        if isinstance(p, dict) and p.get("branch") and p.get("palace")
    }

    palaces_stub: list[dict[str, Any]] = []
    branch_to_layer_palace: dict[str, str] = {}
    for raw in raw_palaces:
        branch = str(raw.get("branch"))
        pname = str(raw.get("palace"))
        if pname not in PALACE_ORDER:
            continue
        branch_to_layer_palace[branch] = pname
        if layer_obj is None:
            raw_stars = [s for s in (raw.get("stars") or []) if isinstance(s, dict) and s.get("name")]
            stars = [
                _star_record(str(s["name"]), {
                    "category": s.get("category"),
                    "brightness": s.get("brightness"),
                }, active_reverse, natal_reverse)
                for s in raw_stars
            ]
            natal_palace = pname
        else:
            # Layer palace entries carry star names; enrich from natal metadata.
            stars = [
                _star_record(str(name), star_meta.get(str(name), {}), active_reverse, natal_reverse)
                for name in (raw.get("stars") or [])
                if isinstance(name, str) and name
            ]
            natal_palace = str(raw.get("natal_palace") or branch_to_natal_palace.get(branch) or "")
        stars = _sort_stars(stars)
        main_stars = [s for s in stars if s.get("category") == "主曜"]
        relations_for_branch = relations.get(branch) if isinstance(relations.get(branch), dict) else {}
        palaces_stub.append({
            "palace": pname,
            "branch": branch,
            "stem": branch_to_stem.get(branch),
            "natal_palace": natal_palace,
            "is_ming": pname == "命宮",
            "is_natal_ming": branch == natal_ming_branch,
            "is_shen_branch": branch == natal_shen_branch,
            "stars": stars,
            "main_stars": main_stars,
            "auxiliary_stars": [s for s in stars if s.get("category") in {"輔曜", "佐曜"}],
            "malefic_stars": [s for s in stars if s.get("category") == "煞曜"],
            "other_stars": [s for s in stars if s.get("category") in {"雜曜", "神煞"}],
            "relations": {
                "opposite": relations_for_branch.get("opposite"),
                "trines": list(relations_for_branch.get("trines") or []),
                "neighbors": list(relations_for_branch.get("neighbors") or []),
                "sanfang_sizheng": list(relations_for_branch.get("sanfang_sizheng") or []),
            },
            "borrowed_from": None,
            "borrowed_stars": [],
        })
    palaces_stub.sort(key=lambda p: PALACE_ORDER.index(str(p["palace"])))
    if len(palaces_stub) != 12 or len({p["palace"] for p in palaces_stub}) != 12:
        raise YishuStateError("chart layer must contain all 12 canonical palaces")

    branch_to_node = {str(p["branch"]): p for p in palaces_stub}
    for node in palaces_stub:
        if node["main_stars"]:
            continue
        opposite = node["relations"].get("opposite")
        opp_node = branch_to_node.get(str(opposite)) if opposite else None
        if opp_node is not None:
            node["borrowed_from"] = {
                "branch": opp_node["branch"],
                "palace": opp_node["palace"],
            }
            node["borrowed_stars"] = [
                {**copy.deepcopy(star), "source_branch": opp_node["branch"]}
                for star in opp_node["stars"]
            ]

    # stable palace-name relation graph for the active layer
    relation_map: dict[str, dict[str, Any]] = {}
    for node in palaces_stub:
        def _names(branches: Any) -> list[str]:
            return [branch_to_layer_palace[str(b)] for b in (branches or []) if str(b) in branch_to_layer_palace]
        rel = node["relations"]
        relation_map[node["palace"]] = {
            "opposite": _names([rel.get("opposite")]) if rel.get("opposite") else [],
            "trines": sorted(_names(rel.get("trines"))),
            "neighbors": sorted(_names(rel.get("neighbors"))),
            "sanfang_sizheng": sorted(_names(rel.get("sanfang_sizheng"))),
        }

    sihua_positions: dict[str, dict[str, Any] | None] = {}
    branch_of_star: dict[str, str] = {}
    for branch, names in natal_branch_names.items():
        for name in names:
            branch_of_star[name] = branch
    for typ in ("化祿", "化權", "化科", "化忌"):
        star = active_sihua.get(typ)
        if isinstance(star, str) and star and star in branch_of_star:
            branch = branch_of_star[star]
            sihua_positions[typ] = {
                "star": star,
                "branch": branch,
                "palace": branch_to_layer_palace.get(branch),
            }
        else:
            sihua_positions[typ] = None

    star_positions = chart.get("star_positions") if isinstance(chart.get("star_positions"), dict) else {}
    def _first_branch(name: str) -> str | None:
        vals = star_positions.get(name)
        return str(vals[0]) if isinstance(vals, list) and vals else None
    anchors = {
        "ziwei_branch": _first_branch("紫微"),
        "ziwei_palace": branch_to_layer_palace.get(str(_first_branch("紫微"))) if _first_branch("紫微") else None,
        "tianfu_branch": _first_branch("天府"),
        "ming_branch": natal_ming_branch,
        "layer_ming_branch": layer_ming_branch,
        "shen_branch": natal_shen_branch,
        "wuxing_ju": chart.get("wuxing_ju"),
        "ju_number": chart.get("ju_number"),
        "life_master": chart.get("life_master"),
        "body_master": chart.get("body_master"),
        "dou_jun": chart.get("dou_jun"),
        "pan_type": chart.get("pan_type"),
        "chart_metadata": copy.deepcopy(chart.get("chart_metadata") or {}),
    }
    birth = chart.get("birth") if isinstance(chart.get("birth"), dict) else {}
    provenance = {
        "schema_version": chart.get("schema_version"),
        "ruleset_version": chart.get("ruleset_version"),
        "year_ganzhi": birth.get("year_ganzhi"),
        "lunar": copy.deepcopy(birth.get("lunar")),
        "hour_branch": birth.get("hour_branch"),
        "pan_type": chart.get("pan_type"),
    }
    return {
        "schema_version": 1,
        "layer": layer,
        "layer_metadata": layer_meta,
        "anchors": anchors,
        "provenance": provenance,
        "sihua": {"natal": dict(natal_sihua), "active": dict(active_sihua), "positions": sihua_positions},
        "palaces": palaces_stub,
        "relations": relation_map,
        "branch_to_palace": {k: branch_to_layer_palace[k] for k in sorted(branch_to_layer_palace)},
        "available_layers": sorted(k for k in (chart.get("layers") or {}) if k in ALLOWED_LAYERS) if isinstance(chart.get("layers"), dict) else [],
    }


def validate_state_snapshot(snapshot: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(snapshot, dict):
        return ["state snapshot must be a mapping"]
    if snapshot.get("schema_version") != 1:
        errors.append("state snapshot: schema_version must be 1")
    for key in ("layer", "layer_metadata", "anchors", "provenance", "sihua", "palaces", "relations", "branch_to_palace"):
        if key not in snapshot:
            errors.append(f"state snapshot: missing {key}")
    for forbidden in ("conclusion", "prediction", "verdict", "destiny"):
        if forbidden in snapshot:
            errors.append(f"state snapshot: must not contain conclusion field {forbidden!r}")
    palaces = snapshot.get("palaces")
    if not isinstance(palaces, list) or len(palaces) != 12:
        errors.append("state snapshot: palaces must contain exactly 12 nodes")
    else:
        names = [p.get("palace") for p in palaces if isinstance(p, dict)]
        if sorted(names) != sorted(PALACE_ORDER):
            errors.append("state snapshot: palaces must contain canonical 12 palace names")
        for p in palaces:
            if not isinstance(p, dict):
                errors.append("state snapshot: palace node must be mapping")
                continue
            if p.get("branch") not in BRANCHES:
                errors.append(f"state snapshot: invalid branch {p.get('branch')!r}")
            if not isinstance(p.get("stars"), list) or not isinstance(p.get("borrowed_stars"), list):
                errors.append(f"state snapshot: invalid stars in {p.get('palace')}")
    if not isinstance(snapshot.get("provenance"), dict) or not snapshot["provenance"].get("year_ganzhi"):
        errors.append("state snapshot: missing provenance year_ganzhi")
    return errors
