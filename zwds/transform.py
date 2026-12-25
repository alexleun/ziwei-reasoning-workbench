"""Deterministic Yishu layer/change transformation operators for Zi Wei Dou Shu."""
from __future__ import annotations

import copy
from typing import Any

from .calendar import BRANCHES
from .state import PALACE_ORDER, YishuStateError, build_state_snapshot, validate_state_snapshot

GOOD_AUX = {"左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬"}
MALEFIC = {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫", "天刑", "大耗"}
PAIR_GROUPS = [
    ("天府", "天相"), ("太陽", "太陰"), ("天同", "天梁"), ("廉貞", "貪狼"),
    ("左輔", "右弼"), ("天魁", "天鉞"), ("文昌", "文曲"), ("祿存", "天馬"),
    ("紅鸞", "天喜"), ("咸池", "大耗"), ("龍池", "鳳閣"), ("恩光", "天貴"),
    ("三台", "八座"), ("孤辰", "寡宿"), ("天哭", "天虛"), ("天福", "天壽"),
    ("台輔", "封誥"),
]


class TransformError(RuntimeError):
    """Raised for invalid layer transform inputs."""


def _state(chart: dict[str, Any], layer: str) -> dict[str, Any]:
    try:
        state = build_state_snapshot(chart, layer=layer)
    except YishuStateError as exc:
        raise TransformError(str(exc)) from exc
    errors = validate_state_snapshot(state)
    if errors:
        raise TransformError("invalid state snapshot: " + "; ".join(errors[:3]))
    return state


def _layer_obj(chart: dict[str, Any], layer: str) -> dict[str, Any] | None:
    if layer == "natal":
        return None
    return (chart.get("layers") or {}).get(layer)


def _trigger_type(layer: str) -> str:
    return {
        "natal": "birth_chart_liji",
        "big_limit": "big_limit_trigger",
        "annual": "annual_trigger",
        "monthly": "monthly_trigger",
        "daily": "daily_trigger",
        "hourly": "hourly_trigger",
    }.get(layer, f"{layer}_trigger")


def _op_liji(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    if layer == "natal":
        before: Any = {}
        after = target["branch_to_palace"]
        delta = {
            "kind": "natal_establishment",
            "ming_branch": target["anchors"]["layer_ming_branch"],
            "palace_assignments": after,
        }
        trigger = {
            "type": _trigger_type(layer),
            "layer": layer,
            "basis": "birth month and hour 立命",
            "detail": "本命立極定命宮，紫微／五行局為盤面座標錨點",
        }
    else:
        before = base["branch_to_palace"]
        after = target["branch_to_palace"]
        delta = [
            {
                "branch": b,
                "before_palace": before.get(b),
                "after_palace": after.get(b),
                "changed": before.get(b) != after.get(b),
            }
            for b in sorted(BRANCHES)
        ]
        trigger = {
            "type": _trigger_type(layer),
            "layer": layer,
            "basis": target["layer_metadata"].get("year_ganzhi") or target["layer_metadata"].get("palace_ganzhi") or target["layer_metadata"].get("ming_branch"),
            "detail": f"由本命盤轉至{target['layer_metadata'].get('description')}立極，重布十二宮",
        }
    return {"operator": "liji", "before": before, "after": after, "delta": delta, "trigger": trigger}


def _op_sihua(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    before = {} if layer == "natal" else dict(base["sihua"]["active"])
    after = dict(target["sihua"]["active"])
    types = ("化祿", "化權", "化科", "化忌")
    delta = [
        {
            "type": typ,
            "before_star": before.get(typ),
            "after_star": after.get(typ),
            "changed": before.get(typ) != after.get(typ),
            "position": target["sihua"]["positions"].get(typ),
        }
        for typ in types
    ]
    trigger = {
        "type": _trigger_type(layer),
        "layer": layer,
        "basis": "birth year stem 生年四化" if layer == "natal" else (
            target["layer_metadata"].get("year_ganzhi") or target["layer_metadata"].get("palace_ganzhi") or target["layer_metadata"].get("month_ganzhi") or target["layer_metadata"].get("day_ganzhi") or target["layer_metadata"].get("hour_ganzhi")
        ),
        "detail": "四化為動爻／變動觸發；檢查祿權科忌落宮及疊加",
    }
    return {"operator": "sihua", "before": before, "after": after, "delta": delta, "trigger": trigger}


def _op_liuyao(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    lobj = _layer_obj(chart, layer)
    raw = dict(lobj.get("liu_yao") or {}) if isinstance(lobj, dict) and isinstance(lobj.get("liu_yao"), dict) else {}
    base_map = base["branch_to_palace"]
    target_map = target["branch_to_palace"]
    after = {
        key: {
            "branch": value,
            "natal_palace": base_map.get(str(value)),
            "layer_palace": target_map.get(str(value)),
        }
        for key, value in sorted(raw.items())
    }
    delta = [
        {"flow_star": key, **value}
        for key, value in after.items()
    ]
    if layer == "natal":
        trigger = {
            "type": "natal_no_flow_stars",
            "layer": layer,
            "basis": "本命層不另安流曜",
            "detail": "本命層不另安流曜；流曜只在大限／流年／流月／流日／流時等時間層起動",
        }
    else:
        trigger = {
            "type": _trigger_type(layer),
            "layer": layer,
            "basis": target["layer_metadata"].get("year_ganzhi") or target["layer_metadata"].get("palace_ganzhi"),
            "detail": "流曜按層干支安布，作為限運觸發",
        }
    return {
        "operator": "liuyao",
        "before": {},
        "after": after,
        "delta": delta,
        "trigger": trigger,
        "not_applicable": layer == "natal",
    }


def _borrow_list(state: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in state["palaces"]:
        if node.get("borrowed_from") and node.get("borrowed_stars"):
            out.append({
                "palace": node["palace"],
                "branch": node["branch"],
                "opposite_branch": node["borrowed_from"]["branch"],
                "opposite_palace": node["borrowed_from"]["palace"],
                "borrowed_star_names": sorted(str(s.get("name")) for s in node["borrowed_stars"]),
            })
    return sorted(out, key=lambda x: x["palace"])


def _delta_by_key(before: list[dict[str, Any]], after: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    bmap = {str(x.get(key)): x for x in before}
    amap = {str(x.get(key)): x for x in after}
    return {
        "added": [amap[k] for k in sorted(amap) if k not in bmap],
        "removed": [bmap[k] for k in sorted(bmap) if k not in amap],
        "changed": [
            {"key": k, "before": bmap[k], "after": amap[k]}
            for k in sorted(set(bmap) & set(amap))
            if bmap[k] != amap[k]
        ],
    }


def _op_borrow(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    before = [] if layer == "natal" else _borrow_list(base)
    after = _borrow_list(target)
    delta = after if layer == "natal" else _delta_by_key(before, after, "palace")
    trigger = {
        "type": "borrow_star",
        "layer": layer,
        "basis": "空宮無正曜",
        "detail": "空宮向對宮借入全部星系，三方四正遇空宮亦先借後會",
    }
    return {"operator": "borrow", "before": before, "after": after, "delta": delta, "trigger": trigger}


def _op_relations(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    before = {} if layer == "natal" else base["relations"]
    after = target["relations"]
    delta = [
        {
            "palace": p,
            "before": before.get(p),
            "after": after.get(p),
            "changed": before.get(p) != after.get(p),
        }
        for p in PALACE_ORDER
    ]
    trigger = {
        "type": "relation_rebase",
        "layer": layer,
        "basis": layer,
        "detail": "立極後重算十二宮對宮／三合／相鄰／三方四正",
    }
    return {"operator": "relations", "before": before, "after": after, "delta": delta, "trigger": trigger}


def _detect_pairs(state: dict[str, Any]) -> list[dict[str, Any]]:
    star_branch: dict[str, str] = {}
    for node in state["palaces"]:
        for star in node["stars"]:
            star_branch[str(star["name"])] = str(node["branch"])
    out: list[dict[str, Any]] = []
    for a, b in PAIR_GROUPS:
        if a not in star_branch or b not in star_branch:
            continue
        ba, bb = star_branch[a], star_branch[b]
        diff = abs(BRANCHES.index(ba) - BRANCHES.index(bb))
        if diff == 0:
            relation, rank = "same_palace", 1
        elif diff == 6:
            relation, rank = "opposite", 2
        elif diff in (4, 8):
            relation, rank = "trines", 3
        else:
            relation, rank = "separated", None
        out.append({
            "pair": [a, b],
            "branches": [ba, bb],
            "palaces": [state["branch_to_palace"].get(ba), state["branch_to_palace"].get(bb)],
            "relation": relation,
            "strength_rank": rank,
            "strength_level": {1: "同宮", 2: "相對", 3: "三合會照", None: "未成直接會合"}[rank],
        })
    return sorted(out, key=lambda x: x["pair"])


def _op_pairs(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    before = [] if layer == "natal" else _detect_pairs(base)
    after = _detect_pairs(target)
    bmap = {tuple(x["pair"]): x for x in before}
    amap = {tuple(x["pair"]): x for x in after}
    delta = {
        "added": [amap[k] for k in sorted(amap) if k not in bmap],
        "changed": [
            {"pair": list(k), "before": bmap[k], "after": amap[k]}
            for k in sorted(set(bmap) & set(amap))
            if bmap[k] != amap[k]
        ],
        "unchanged_count": sum(1 for k in set(bmap) & set(amap) if bmap[k] == amap[k]),
    }
    trigger = {
        "type": "pair_detect",
        "layer": layer,
        "basis": "斗數對星",
        "detail": "見星尋偶：檢查日月、昌曲、輔弼、魁鉞、祿馬等對星同宮／相對／三合",
    }
    return {"operator": "pairs", "before": before, "after": after, "delta": delta, "trigger": trigger}


def _detect_interactions(state: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in state["palaces"]:
        auspicious: list[str] = []
        malefic: list[str] = []
        sihua_good: list[str] = []
        sihua_ji: list[str] = []
        for star in node["stars"]:
            name = str(star["name"])
            sihua = [str(x) for x in (star.get("sihua") or [])]
            if name in GOOD_AUX or any(x in {"化祿", "化權", "化科"} for x in sihua):
                auspicious.append(name)
            if name in MALEFIC or "化忌" in sihua:
                malefic.append(name)
            if any(x in {"化祿", "化權", "化科"} for x in sihua):
                sihua_good.append(name)
            if "化忌" in sihua:
                sihua_ji.append(name)
        if auspicious and malefic:
            flags: list[str] = []
            if sihua_ji:
                flags.append("化忌入宮")
            if len(malefic) >= 2:
                flags.append("煞忌聚集" if sihua_ji else "煞曜聚集")
            if node.get("borrowed_from"):
                flags.append("空宮借星")
            out.append({
                "palace": node["palace"],
                "branch": node["branch"],
                "type": "吉凶互涉",
                "auspicious": sorted(set(auspicious)),
                "malefic": sorted(set(malefic)),
                "sihua_good": sorted(set(sihua_good)),
                "sihua_ji": sorted(set(sihua_ji)),
                "flags": flags,
                "note": "吉曜與煞／忌同宮互涉，須權衡主客強弱，不可只取單邊條文",
            })
    return sorted(out, key=lambda x: (x["palace"], x["type"]))


def _op_interactions(chart: dict[str, Any], layer: str, base: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    before = [] if layer == "natal" else _detect_interactions(base)
    after = _detect_interactions(target)
    bmap = {(x["palace"], x["type"]): x for x in before}
    amap = {(x["palace"], x["type"]): x for x in after}
    delta = {
        "added": [amap[k] for k in sorted(amap) if k not in bmap],
        "removed": [bmap[k] for k in sorted(bmap) if k not in amap],
        "changed": [
            {"key": list(k), "before": bmap[k], "after": amap[k]}
            for k in sorted(set(bmap) & set(amap))
            if bmap[k] != amap[k]
        ],
    }
    trigger = {
        "type": "interaction_scan",
        "layer": layer,
        "basis": "星曜互涉與四化修飾",
        "detail": "掃描吉曜／化祿權科與煞曜／化忌同宮和其他 modifiers 的互涉",
    }
    return {"operator": "interactions", "before": before, "after": after, "delta": delta, "trigger": trigger}


def build_transform_bundle(chart: dict[str, Any], *, layer: str = "natal") -> dict[str, Any]:
    target_state = _state(chart, layer)
    base_state = target_state if layer == "natal" else _state(chart, "natal")
    operators = [
        _op_liji(chart, layer, base_state, target_state),
        _op_sihua(chart, layer, base_state, target_state),
        _op_liuyao(chart, layer, base_state, target_state),
        _op_borrow(chart, layer, base_state, target_state),
        _op_relations(chart, layer, base_state, target_state),
        _op_pairs(chart, layer, base_state, target_state),
        _op_interactions(chart, layer, base_state, target_state),
    ]
    for op in operators:
        op["baseline_only"] = layer == "natal"
    names = [op["operator"] for op in operators]
    if len(set(names)) != len(names):
        raise TransformError("duplicate transform operators")
    return {
        "schema_version": 1,
        "layer": layer,
        "base_layer": "natal",
        "layer_metadata": copy.deepcopy(target_state["layer_metadata"]),
        "base_state": base_state,
        "state": target_state,
        "operators": operators,
    }


def validate_transform_bundle(bundle: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(bundle, dict):
        return ["transform bundle must be a mapping"]
    if bundle.get("schema_version") != 1:
        errors.append("transform bundle: schema_version must be 1")
    for key in ("layer", "layer_metadata", "base_state", "state", "operators"):
        if key not in bundle:
            errors.append(f"transform bundle: missing {key}")
    errors.extend(f"base_state: {e}" for e in validate_state_snapshot(bundle.get("base_state")))
    errors.extend(f"state: {e}" for e in validate_state_snapshot(bundle.get("state")))
    operators = bundle.get("operators")
    required = {"liji", "sihua", "liuyao", "borrow", "relations", "pairs", "interactions"}
    if not isinstance(operators, list) or not operators:
        errors.append("transform bundle: operators must be non-empty list")
    else:
        seen: set[str] = set()
        for op in operators:
            if not isinstance(op, dict):
                errors.append("transform bundle: operator must be mapping")
                continue
            name = str(op.get("operator") or "")
            if name in seen:
                errors.append(f"transform bundle: duplicate operator {name}")
            seen.add(name)
            for key in ("operator", "before", "after", "delta", "trigger"):
                if key not in op:
                    errors.append(f"transform bundle: operator {name or '<missing>'} missing {key}")
            trigger = op.get("trigger")
            if not isinstance(trigger, dict) or not trigger.get("type") or not trigger.get("detail"):
                errors.append(f"transform bundle: operator {name or '<missing>'} trigger missing type/detail")
        missing = sorted(required - seen)
        if missing:
            errors.append(f"transform bundle: missing operators {missing}")
        extra = sorted(seen - required)
        if extra:
            errors.append(f"transform bundle: unknown operators {extra}")
    return errors
