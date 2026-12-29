"""Deterministic Zi Wei Dou Shu chart engine."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .calendar import (
    BRANCHES, STEMS, hour_ganzhi, lunar_day_ganzhi, lunar_day_solar_date_range,
    lunar_month_stem, lunar_month_solar_date_range,
)
from .errors import ChartError, InputValidationError, RuleNotFoundError
from .rules import Ruleset, load_ruleset
from .time_correction import _shichen, normalize_birth

MAIN_STARS = ["紫微", "天機", "太陽", "武曲", "天同", "廉貞", "天府", "太陰", "貪狼", "巨門", "天相", "天梁", "七殺", "破軍"]
FU_STARS = {"左輔", "右弼", "天魁", "天鉞"}
ZUO_STARS = {"文昌", "文曲", "祿存", "天馬"}
SHA_STARS = {"擎羊", "陀羅", "火星", "鈴星", "地空", "地劫"}
SHENSHA_NAMES = {
    "長生", "沐浴", "冠帶", "臨官", "帝旺", "衰", "病", "死", "墓", "絕", "胎", "養",
    "博士", "力士", "青龍", "小耗", "將軍", "奏書", "飛廉", "喜神", "病符", "大耗", "伏兵", "官符",
    "將星", "攀鞍", "歲驛", "息神", "華蓋", "劫煞", "災煞", "天煞", "指背", "咸池", "月煞", "亡神",
    "歲建", "晦氣", "喪門", "貫索", "官符", "歲破", "龍德", "白虎", "天德", "弔客", "病符",
}
CATEGORY_ORDER = {"主曜": 0, "輔曜": 1, "佐曜": 2, "煞曜": 3, "雜曜": 4, "神煞": 5}
BR = {b: i for i, b in enumerate(BRANCHES)}
ST = {s: i for i, s in enumerate(STEMS)}


def _rows_by(table: dict[str, Any], key: str) -> dict[Any, dict[str, Any]]:
    return {row[key]: row for row in table["rows"]}


def _star_category(name: str) -> str:
    if name in MAIN_STARS:
        return "主曜"
    if name in FU_STARS:
        return "輔曜"
    if name in ZUO_STARS:
        return "佐曜"
    if name in SHA_STARS:
        return "煞曜"
    if name in SHENSHA_NAMES:
        return "神煞"
    return "雜曜"


def _year_group(branch: str) -> str:
    if branch in "申子辰":
        return "申子辰"
    if branch in "寅午戌":
        return "寅午戌"
    if branch in "巳酉丑":
        return "巳酉丑"
    return "亥卯未"


def _palace_branches(ming_branch: str, palace_order: list[str]) -> list[dict[str, Any]]:
    out = []
    mi = BR[ming_branch]
    for idx, name in enumerate(palace_order):
        branch = BRANCHES[(mi - idx) % 12]
        out.append({"index": idx, "palace": name, "branch": branch})
    return out


def _relations(branch: str) -> dict[str, Any]:
    b = BR[branch]
    t1 = BRANCHES[(b - 4) % 12]
    t2 = BRANCHES[(b + 4) % 12]
    opp = BRANCHES[(b + 6) % 12]
    return {
        "opposite": opp,
        "trines": [t1, t2],
        "neighbors": [BRANCHES[(b - 1) % 12], BRANCHES[(b + 1) % 12]],
        "sanfang_sizheng": [branch, t1, t2, opp],
    }


def _brightness_index(ruleset: Ruleset) -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    for rid, tbl in ruleset.tables.items():
        if not rid.startswith("brightness."):
            continue
        rows = tbl["rows"]
        for branch, vals in rows.items():
            for star, val in vals.items():
                index.setdefault(star, {})[branch] = val
    return index


def _place(star_positions: dict[str, list[str]], name: str, branch: str | list[str]) -> None:
    branches = branch if isinstance(branch, list) else [branch]
    for b in branches:
        if name not in star_positions:
            star_positions[name] = []
        if b not in star_positions[name]:
            star_positions[name].append(b)


def _sihua_for_year(ruleset: Ruleset, stem: str) -> dict[str, str]:
    rows = _rows_by(ruleset.table("stars.sihua"), "stem")
    r = rows[stem]
    return {"化祿": r["化祿"], "化權": r["化權"], "化科": r["化科"], "化忌": r["化忌"]}


def _reverse_sihua(sihua: dict[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for typ, star in sihua.items():
        out.setdefault(star, []).append(typ)
    return out


def _compute_star_positions(
    ruleset: Ruleset,
    normalized: dict[str, Any],
    *,
    ming_branch: str,
    shen_branch: str,
    ju_name: str | None = None,
    include_fourteen: bool = True,
) -> dict[str, Any]:
    lunar = normalized["lunar"]
    month = int(normalized.get("chart_month", lunar["month"]))
    day = int(lunar["day"])
    year_stem = normalized["year_stem"]
    year_branch = normalized["year_branch"]
    hour_branch = normalized["corrected"]["hour_branch"]
    gender = normalized["gender"]
    year_yang = year_stem in {"甲", "丙", "戊", "庚", "壬"}
    yang_male_yin_female = (year_yang and gender == "male") or ((not year_yang) and gender == "female")
    direction = 1 if yang_male_yin_female else -1
    ju = ju_name or _wuxing_ju(ruleset, normalized, ming_branch)
    star_positions: dict[str, list[str]] = {}
    # core 14 main stars
    if include_fourteen:
        ziwei_rows = _rows_by(ruleset.table("stars.ziwei"), "day")
        ziwei_branch = ziwei_rows[day][ju]
        fourteen_rows = _rows_by(ruleset.table("stars.fourteen"), "ziwei")
        for star in MAIN_STARS:
            _place(star_positions, star, fourteen_rows[ziwei_branch][star])
    # month-based
    month_row = _rows_by(ruleset.table("stars.by_month"), "month")[month]
    for star in ["左輔", "右弼", "天刑", "天姚", "解神", "天巫", "天月", "陰煞"]:
        _place(star_positions, star, month_row[star])
    # hour-based
    hour_row = _rows_by(ruleset.table("stars.by_hour"), "hour")[hour_branch]
    for star in ["文昌", "文曲", "地劫", "地空", "台輔", "封誥"]:
        _place(star_positions, star, hour_row[star])
    # year stem based
    stem_row = _rows_by(ruleset.table("stars.by_year_stem"), "stem")[year_stem]
    for star in ["祿存", "擎羊", "陀羅", "天魁", "天鉞", "天官", "天福", "天廚"]:
        _place(star_positions, star, stem_row[star])
    _place(star_positions, "截空", stem_row["截空"])
    # year branch based
    branch_row = _rows_by(ruleset.table("stars.by_year_branch"), "branch")[year_branch]
    for star in ["天馬", "天空", "天哭", "天虛", "紅鸞", "天喜", "孤辰", "寡宿", "劫殺",
                 "大耗", "蜚廉", "破碎", "華蓋", "咸池", "龍德", "月德", "天德", "年解"]:
        _place(star_positions, star, branch_row[star])
    # xunkong
    xunkong_row = _rows_by(ruleset.table("stars.xunkong"), "year_ganzhi")[normalized["year_ganzhi"]]
    _place(star_positions, "旬空", xunkong_row["空亡"])
    # fire/ling
    fb_rows = {(r["year_group"], r["hour"]): r for r in ruleset.table("stars.fire_bells")["rows"]}
    fb = fb_rows[(_year_group(year_branch), hour_branch)]
    _place(star_positions, "火星", fb["火星"])
    _place(star_positions, "鈴星", fb["鈴星"])
    # day-based stars computed from base stars and day number
    zuofu = BR[star_positions["左輔"][0]]
    youbi = BR[star_positions["右弼"][0]]
    wenchang = BR[star_positions["文昌"][0]]
    wenqu = BR[star_positions["文曲"][0]]
    day_off = day - 1
    _place(star_positions, "三台", BRANCHES[(zuofu + day_off) % 12])
    _place(star_positions, "八座", BRANCHES[(youbi - day_off) % 12])
    _place(star_positions, "恩光", BRANCHES[(wenchang + day_off - 1) % 12])
    _place(star_positions, "天貴", BRANCHES[(wenqu + day_off - 1) % 12])
    # talents/longevity
    y_idx = BR[year_branch]
    _place(star_positions, "天才", BRANCHES[(BR[ming_branch] + y_idx) % 12])
    _place(star_positions, "天壽", BRANCHES[(BR[shen_branch] + y_idx) % 12])
    # 天傷/天使
    if yang_male_yin_female:
        _place(star_positions, "天傷", BRANCHES[(BR[ming_branch] - 7) % 12])
        _place(star_positions, "天使", BRANCHES[(BR[ming_branch] - 5) % 12])
    else:
        _place(star_positions, "天傷", BRANCHES[(BR[ming_branch] - 5) % 12])
        _place(star_positions, "天使", BRANCHES[(BR[ming_branch] - 7) % 12])
    # shensha twelve groups
    shen_sha: dict[str, dict[str, str]] = {}
    ju_num = int(ruleset.param("foundation.ju_numbers")["values"][ju])
    # changsheng
    cs_start = {r["ju"]: r["start"] for r in ruleset.table("stars.changsheng")["rows"]}[ju]
    cs_order = ruleset.param("stars.changsheng_order")["order"]
    cs_dir = 1 if (year_yang and gender == "male") or ((not year_yang) and gender == "female") else -1
    shen_sha["長生十二神"] = {BRANCHES[(BR[cs_start] + cs_dir * k) % 12]: name for k, name in enumerate(cs_order)}
    # boshi
    bs_start = stem_row["祿存"]
    bs_order = ruleset.param("stars.boshi_order")["order"]
    bs_dir = 1 if (year_yang and gender == "male") or ((not year_yang) and gender == "female") else -1
    shen_sha["博士十二神"] = {BRANCHES[(BR[bs_start] + bs_dir * k) % 12]: name for k, name in enumerate(bs_order)}
    # jiangqian
    jq_start = branch_row["將星"]
    jq_order = ruleset.param("stars.jiangqian_order")["order"]
    shen_sha["將前十二神"] = {BRANCHES[(BR[jq_start] + k) % 12]: name for k, name in enumerate(jq_order)}
    # suiqian
    sq_order = ruleset.param("stars.suiqian_order")["order"]
    shen_sha["歲前十二神"] = {BRANCHES[(BR[year_branch] + k) % 12]: name for k, name in enumerate(sq_order)}
    for group, mapping in shen_sha.items():
        for branch, name in mapping.items():
            _place(star_positions, name, branch)
    return {
        "star_positions": star_positions,
        "shen_sha": shen_sha,
        "years": {
            "year_yang": year_yang, "yang_male_yin_female": yang_male_yin_female,
            "direction": direction,
        },
        "ju": ju, "ju_number": ju_num,
        "life_master": branch_row["命主"],
        "body_master": branch_row["身主"],
        "xiaoxian_start": branch_row["小限起宮"],
        "doujun": BRANCHES[(BR[year_branch] - (month - 1) + BR[hour_branch]) % 12],
    }


def _wuxing_ju(ruleset: Ruleset, normalized: dict[str, Any], ming_branch: str) -> str:
    # palace stems via 五虎遁
    params = ruleset.param("foundation.wuhu_dun")
    yin_stem = params["year_stem_to_yin_stem"][normalized["year_stem"]]
    stem_idx = (ST[yin_stem] + ((BR[ming_branch] - BR["寅"]) % 12)) % 10
    ming_stem = STEMS[stem_idx]
    rows = _rows_by(ruleset.table("foundation.wuxing_ju"), "stem")
    return rows[ming_stem][ming_branch]


def _palace_stems(ruleset: Ruleset, year_stem: str) -> dict[str, str]:
    yin_stem = ruleset.param("foundation.wuhu_dun")["year_stem_to_yin_stem"][year_stem]
    start = ST[yin_stem]
    return {BRANCHES[b]: STEMS[(start + ((b - BR["寅"]) % 12)) % 10] for b in range(12)}


def _build_base_natal(ruleset: Ruleset, normalized: dict[str, Any], ming_branch: str, shen_branch: str,
                      *, include_fourteen: bool = True) -> dict[str, Any]:
    lunar = normalized["lunar"]
    month = int(normalized.get("chart_month", lunar["month"]))
    day = int(lunar["day"])
    year_stem = normalized["year_stem"]
    year_branch = normalized["year_branch"]
    hour_branch = normalized["corrected"]["hour_branch"]
    gender = normalized["gender"]
    palace_order = [r["palace"] for r in ruleset.table("foundation.palace_order")["rows"]]
    palace_stems = _palace_stems(ruleset, year_stem)
    ju = _wuxing_ju(ruleset, normalized, ming_branch)
    data = _compute_star_positions(ruleset, normalized, ming_branch=ming_branch, shen_branch=shen_branch,
                                   ju_name=ju, include_fourteen=include_fourteen)
    star_positions = data["star_positions"]
    sihua = _sihua_for_year(ruleset, year_stem)
    brightness_idx = _brightness_index(ruleset)
    sihua_rev = _reverse_sihua(sihua)
    # xiaoxian
    xx_start = data["xiaoxian_start"]
    xx_dir = 1 if gender == "male" else -1
    xiaoxian = {
        "start_branch": xx_start,
        "direction": xx_dir,
        "by_age": {str(age): BRANCHES[(BR[xx_start] + xx_dir * (age - 1)) % 12] for age in range(1, 121)},
    }
    # big limits
    direction = data["years"]["direction"]
    ju_num = data["ju_number"]
    big_limits = []
    for k in range(12):
        branch = BRANCHES[(BR[ming_branch] + direction * k) % 12]
        age_start = ju_num + k * 10
        big_limits.append({
            "order": k + 1,
            "branch": branch,
            "age_start": age_start,
            "age_end": age_start + 9,
            "palace_at_branch": next(p["palace"] for p in _palace_branches(ming_branch, palace_order) if p["branch"] == branch),
        })
    # palaces
    palaces = []
    relation_index = {b: _relations(b) for b in BRANCHES}
    for p in _palace_branches(ming_branch, palace_order):
        branch = p["branch"]
        stars_here = []
        for star, branches in star_positions.items():
            if branch in branches:
                stars_here.append({
                    "name": star,
                    "category": _star_category(star),
                    "brightness": brightness_idx.get(star, {}).get(branch),
                    "sihua": sihua_rev.get(star, []),
                })
        stars_here.sort(key=lambda s: (CATEGORY_ORDER.get(s["category"], 9), s["name"]))
        palaces.append({
            "palace": p["palace"],
            "palace_index": p["index"],
            "branch": branch,
            "stem": palace_stems[branch],
            "is_ming": branch == ming_branch,
            "is_shen": branch == shen_branch,
            "stars": stars_here,
            "relations": relation_index[branch],
        })
    return {
        "palaces": palaces,
        "star_positions": star_positions,
        "shen_sha": data["shen_sha"],
        "sihua": sihua,
        "big_limits": big_limits,
        "xiaoxian": xiaoxian,
        "wuxing_ju": ju,
        "ju_number": ju_num,
        "life_master": data["life_master"],
        "body_master": data["body_master"],
        "dou_jun": data["doujun"],
        "direction": direction,
        "palace_stems": palace_stems,
        "years": data["years"],
    }


def _normalize_pan_type(pan_type: str | None) -> str:
    val = (pan_type or "heaven").lower()
    aliases = {"天盤": "heaven", "天盘": "heaven", "heaven": "heaven", "earth": "earth", "地盤": "earth", "地盘": "earth",
               "human": "human", "人盤": "human", "人盘": "human"}
    if val not in aliases:
        raise InputValidationError(f"pan_type must be heaven/earth/human: {pan_type!r}")
    return aliases[val]


def build_chart(data: dict[str, Any], *, ruleset: Ruleset | None = None, pan_type: str = "heaven",
                query: dict[str, Any] | None = None) -> dict[str, Any]:
    ruleset = ruleset or load_ruleset()
    normalized = normalize_birth(data, ruleset)
    pan = _normalize_pan_type(pan_type)
    # base heaven placements: derive ming/shen
    lunar = normalized["lunar"]
    month = int(normalized.get("chart_month", lunar["month"]))
    hour_branch = normalized["corrected"]["hour_branch"]
    start = (BR["寅"] + (month - 1)) % 12
    ming_b = BRANCHES[(start - BR[hour_branch]) % 12]
    shen_b = BRANCHES[(start + BR[hour_branch]) % 12]
    base = _build_base_natal(ruleset, normalized, ming_b, shen_b, include_fourteen=True)
    if pan == "heaven":
        final = base
        pan_meta = {
            "type": "heaven", "base": "heaven",
            "base_ming_branch": ming_b, "target_branch": ming_b,
            "changed_palace": None,
            "changed_ming_from": ming_b, "changed_ming_to": ming_b,
        }
    else:
        if pan == "earth":
            changed_branch = shen_b
            changed_palace = "身宮"
        else:
            changed_branch = next(p["branch"] for p in base["palaces"] if p["palace"] == "福德宮")
            changed_palace = "福德宮"
        # new JU from changed branch stem
        new_ju = _wuxing_ju(ruleset, normalized, changed_branch)
        # re-place only 14 main stars using changed 命宮 and new JU; all other stars stay as base
        main_data = _compute_star_positions(ruleset, normalized, ming_branch=changed_branch,
                                            shen_branch=shen_b, ju_name=new_ju, include_fourteen=True)
        new_main = {s: b for s, b in main_data["star_positions"].items() if s in MAIN_STARS}
        new_positions = {s: list(branches) for s, branches in base["star_positions"].items() if s not in MAIN_STARS}
        for star in MAIN_STARS:
            new_positions[star] = list(new_main[star])
        # rebuild palaces using changed ming, same stems and shen; keep base shen_sha, sihua, xiaoxian
        palace_order = [r["palace"] for r in ruleset.table("foundation.palace_order")["rows"]]
        sihua = base["sihua"]
        sihua_rev = _reverse_sihua(sihua)
        brightness_idx = _brightness_index(ruleset)
        palaces = []
        relation_index = {b: _relations(b) for b in BRANCHES}
        for p in _palace_branches(changed_branch, palace_order):
            branch = p["branch"]
            stars_here = []
            for star, branches in new_positions.items():
                if branch in branches:
                    stars_here.append({
                        "name": star,
                        "category": _star_category(star),
                        "brightness": brightness_idx.get(star, {}).get(branch),
                        "sihua": sihua_rev.get(star, []),
                    })
            stars_here.sort(key=lambda s: (CATEGORY_ORDER.get(s["category"], 9), s["name"]))
            palaces.append({
                "palace": p["palace"], "palace_index": p["index"], "branch": branch,
                "stem": base["palace_stems"][branch], "is_ming": branch == changed_branch,
                "is_shen": branch == shen_b, "stars": stars_here, "relations": relation_index[branch],
            })
        # recompute big limits with new ming and new JU
        ju_num = int(ruleset.param("foundation.ju_numbers")["values"][new_ju])
        direction = base["direction"]
        big_limits = []
        for k in range(12):
            branch = BRANCHES[(BR[changed_branch] + direction * k) % 12]
            age_start = ju_num + k * 10
            big_limits.append({
                "order": k + 1, "branch": branch, "age_start": age_start,
                "age_end": age_start + 9,
                "palace_at_branch": next(p["palace"] for p in _palace_branches(changed_branch, palace_order) if p["branch"] == branch),
            })
        final = dict(base)
        final.update({
            "palaces": palaces,
            "star_positions": new_positions,
            "wuxing_ju": new_ju,
            "ju_number": ju_num,
            "big_limits": big_limits,
        })
        pan_meta = {
            "type": pan, "base": "heaven",
            "base_ming_branch": ming_b, "target_branch": changed_branch,
            "changed_palace": changed_palace,
            "changed_ming_from": ming_b, "changed_ming_to": changed_branch,
        }
    brightness_sources = ruleset.table("brightness.fourteen_main").get("source") or []
    corrected_meta = normalized.get("corrected") or {}
    formula_source = (
        "time.city_offsets (TRAD-ANSING traditional Luoyang basis)"
        if normalized.get("correction_mode") == "trad_luoyang"
        else (
            "clock (local civil time; no longitude offset)"
            if normalized.get("correction_mode") == "clock"
            else "time.city_astronomy longitude + NOAA/Spencer equation-of-time approximation"
        )
    )
    chart_metadata = {
        "school": "ziwei",
        "life_master_basis": "year_branch",
        "sihua_school": "ziwei_tianfu_ke",
        "brightness_source": "+".join(str(item) for item in brightness_sources) if brightness_sources else None,
        "correction_mode": normalized.get("correction_mode", "trad_luoyang"),
        "equation_of_time_applied": bool(corrected_meta.get("equation_of_time_applied")),
        "equation_of_time_minutes": corrected_meta.get("equation_of_time_minutes"),
        "time_correction": {
            "mode": normalized.get("correction_mode", "trad_luoyang"),
            "formula_source": formula_source,
            "city": normalized.get("city"),
            "city_offset_minutes": corrected_meta.get("city_offset_minutes"),
            "longitude_correction_minutes": corrected_meta.get("longitude_correction_minutes"),
            "longitude": corrected_meta.get("longitude"),
            "timezone_offset_minutes": corrected_meta.get("timezone_offset_minutes"),
            "standard_meridian": corrected_meta.get("standard_meridian"),
            "equation_of_time_applied": bool(corrected_meta.get("equation_of_time_applied")),
            "equation_of_time_minutes": corrected_meta.get("equation_of_time_minutes"),
            "dst_applied": bool(corrected_meta.get("dst_applied")),
            "corrected_time": corrected_meta.get("corrected_time"),
            "corrected_date": corrected_meta.get("corrected_date"),
            "hour_branch": corrected_meta.get("hour_branch"),
        },
    }
    output = {
        "schema_version": "1.0",
        "ruleset_version": ruleset.manifest.get("ruleset_version"),
        "chart_metadata": chart_metadata,
        "pan_type": pan,
        "pan_metadata": pan_meta,
        "input": normalized,
        "birth": {
            "lunar": normalized["lunar"],
            "year_ganzhi": normalized["year_ganzhi"],
            "year_stem": normalized["year_stem"],
            "year_branch": normalized["year_branch"],
            "month_ganzhi": normalized.get("month_ganzhi"),
            "day_ganzhi": normalized.get("day_ganzhi"),
            "hour_branch": normalized["corrected"]["hour_branch"],
            "shichen": normalized["corrected"]["shichen"],
            "corrected_time": normalized["corrected"].get("corrected_time"),
            "corrected_date": normalized["corrected"].get("corrected_date"),
            "correction_mode": normalized.get("correction_mode", "trad_luoyang"),
            "prev_solar_term": normalized.get("prev_solar_term"),
        },
        "ming_branch": (ming_b if pan == "heaven" else changed_branch),
        "shen_branch": shen_b,
        "wuxing_ju": final["wuxing_ju"],
        "ju_number": final["ju_number"],
        "life_master": final["life_master"],
        "body_master": final["body_master"],
        "dou_jun": final["dou_jun"],
        "sihua": final["sihua"],
        "palaces": final["palaces"],
        "shen_sha": final["shen_sha"],
        "star_positions": final["star_positions"],
        "big_limits": final["big_limits"],
        "xiaoxian": final["xiaoxian"],
        "relations": {b: _relations(b) for b in BRANCHES},
    }
    if query:
        output["layers"] = build_layers(output, normalized, ruleset, query)
    return output


def _layer_palaces(ming_branch: str, natal_palace_by_branch: dict[str, str], ruleset: Ruleset,
                   star_positions: dict[str, list[str]]) -> list[dict[str, Any]]:
    palace_order = [r["palace"] for r in ruleset.table("foundation.palace_order")["rows"]]
    out = []
    for p in _palace_branches(ming_branch, palace_order):
        br = p["branch"]
        stars = [s for s, branches in star_positions.items() if br in branches]
        out.append({
            "palace": p["palace"], "branch": br, "natal_palace": natal_palace_by_branch.get(br),
            "stars": stars,
        })
    return out


def _flow_yao(ruleset: Ruleset, stem: str, branch: str) -> dict[str, Any]:
    stem_row = _rows_by(ruleset.table("stars.by_year_stem"), "stem")[stem]
    branch_group = _year_group(branch)
    ma = {"申子辰": "寅", "寅午戌": "申", "巳酉丑": "亥", "亥卯未": "巳"}[branch_group]
    return {
        "流祿": stem_row["祿存"], "流羊": stem_row["擎羊"], "流陀": stem_row["陀羅"],
        "流魁": stem_row["天魁"], "流鉞": stem_row["天鉞"],
        "流昌": stem_row["流昌"], "流曲": stem_row["流曲"], "流馬": ma,
    }


def _ganzhi_from_year(year: int) -> tuple[str, str]:
    stem = STEMS[(year - 4) % 10]
    branch = BRANCHES[(year - 4) % 12]
    return stem, branch


def build_layers(chart: dict[str, Any], normalized: dict[str, Any], ruleset: Ruleset, query: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(query, dict):
        raise InputValidationError("query must be a mapping")
    layers: dict[str, Any] = {}
    year = query.get("year")
    year_ganzhi = query.get("year_ganzhi")
    if year_ganzhi:
        if len(str(year_ganzhi)) != 2 or str(year_ganzhi)[0] not in STEMS or str(year_ganzhi)[1] not in BRANCHES:
            raise InputValidationError(f"Invalid query year_ganzhi: {year_ganzhi!r}")
        q_stem, q_branch = str(year_ganzhi)[0], str(year_ganzhi)[1]
    elif year is not None:
        try:
            q_stem, q_branch = _ganzhi_from_year(int(year))
        except Exception as exc:  # noqa: BLE001
            raise InputValidationError(f"Invalid query year: {year!r}") from exc
    else:
        q_stem = q_branch = None
    if query.get("month") is not None and q_stem is None:
        raise InputValidationError("query month requires query year or year_ganzhi")
    if query.get("day") is not None and query.get("month") is None:
        raise InputValidationError("query day requires query month")
    if (query.get("hour") is not None or query.get("hour_branch") is not None) and query.get("day") is None:
        raise InputValidationError("query hour requires query day")

    natal_palace_by_branch = {p["branch"]: p["palace"] for p in chart["palaces"]}
    star_positions = chart["star_positions"]
    age = query.get("age")
    if age is None and year is not None:
        age = int(year) - int(normalized["lunar"]["year"]) + 1
    if age is not None:
        try:
            age = int(age)
        except (TypeError, ValueError) as exc:
            raise InputValidationError(f"Invalid query age: {age!r}") from exc
    big_limit = None
    if age is not None:
        for bl in chart["big_limits"]:
            if bl["age_start"] <= age <= bl["age_end"]:
                big_limit = bl
                break
    birth_month = int(normalized.get("chart_month", normalized["lunar"]["month"]))
    birth_hour = normalized["corrected"]["hour_branch"]

    if big_limit is not None:
        bl_branch = big_limit["branch"]
        bl_stem = next(p["stem"] for p in chart["palaces"] if p["branch"] == bl_branch)
        layers["big_limit"] = {
            "age": age,
            "order": big_limit["order"],
            "age_start": big_limit["age_start"],
            "age_end": big_limit["age_end"],
            "branch": bl_branch,
            "stem": bl_stem,
            "palace_ganzhi": bl_stem + bl_branch,
            "ming_branch": bl_branch,
            "palaces": _layer_palaces(bl_branch, natal_palace_by_branch, ruleset, star_positions),
            "sihua": _sihua_for_year(ruleset, bl_stem),
            "liu_yao": _flow_yao(ruleset, bl_stem, bl_branch),
        }

    annual = None
    if q_stem is not None:
        doujun_branch = BRANCHES[(BR[q_branch] - (birth_month - 1) + BR[birth_hour]) % 12]
        annual = {
            "year_ganzhi": q_stem + q_branch,
            "ming_branch": q_branch,
            "dou_jun": doujun_branch,
            "palaces": _layer_palaces(q_branch, natal_palace_by_branch, ruleset, star_positions),
            "sihua": _sihua_for_year(ruleset, q_stem),
            "liu_yao": _flow_yao(ruleset, q_stem, q_branch),
            "age": age,
            "big_limit": big_limit,
            "xiaoxian": chart["xiaoxian"]["by_age"].get(str(age)) if age is not None and str(age) in chart["xiaoxian"]["by_age"] else None,
        }
        layers["annual"] = annual

    monthly = None
    if q_stem is not None and query.get("month") is not None:
        month = int(query["month"])
        if not 1 <= month <= 12:
            raise InputValidationError(f"Invalid query month: {month}")
        q_leap = bool(query.get("leap", False))
        q_day = query.get("day")
        if q_leap and q_day is not None and int(q_day) >= 16:
            effective_month = (month % 12) + 1
            leap_rule = "leap_second_half_to_next_month"
        elif q_leap:
            effective_month = month
            leap_rule = "leap_first_half_to_current_month"
        else:
            effective_month = month
            leap_rule = "regular_month"
        doujun_idx = (BR[q_branch] - (birth_month - 1) + BR[birth_hour]) % 12
        m_ming = BRANCHES[(doujun_idx + (effective_month - 1)) % 12]
        m_stem = lunar_month_stem(q_stem, effective_month)
        m_branch = BRANCHES[(BR["寅"] + (effective_month - 1)) % 12]
        solar_date_range = None
        if isinstance(year, int) and not isinstance(year, bool):
            solar_date_range = lunar_month_solar_date_range(year, month, q_leap)
        monthly = {
            "year_ganzhi": q_stem + q_branch,
            "lunar_month": month,
            "effective_month": effective_month,
            "leap": q_leap,
            "leap_rule": leap_rule,
            "solar_date_range": solar_date_range,
            "dou_jun": BRANCHES[doujun_idx],
            "month_ganzhi": m_stem + m_branch,
            "ming_branch": m_ming,
            "palaces": _layer_palaces(m_ming, natal_palace_by_branch, ruleset, star_positions),
            "sihua": _sihua_for_year(ruleset, m_stem),
            "liu_yao": _flow_yao(ruleset, m_stem, m_branch),
        }
        layers["monthly"] = monthly

    daily = None
    if monthly is not None and query.get("day") is not None:
        day = int(query["day"])
        if not 1 <= day <= 30:
            raise InputValidationError(f"Invalid query day: {day}")
        q_leap = bool(query.get("leap", False))
        if q_leap and day <= 15:
            day_offset = 30 + day - 1
        elif q_leap and day >= 16:
            day_offset = day - 16
        else:
            day_offset = day - 1
        d_ming = BRANCHES[(BR[monthly["ming_branch"]] + day_offset) % 12]
        day_ganzhi = query.get("day_ganzhi")
        if not day_ganzhi:
            try:
                day_ganzhi = lunar_day_ganzhi(int(year), month, day, q_leap)
            except Exception as exc:  # noqa: BLE001
                raise InputValidationError("query.day_ganzhi is required when day ganzhi cannot be derived") from exc
        day_ganzhi = str(day_ganzhi)
        if len(day_ganzhi) != 2 or day_ganzhi[0] not in STEMS or day_ganzhi[1] not in BRANCHES:
            raise InputValidationError(f"Invalid day_ganzhi: {day_ganzhi!r}")
        daily_solar_date_range = None
        if isinstance(year, int) and not isinstance(year, bool):
            daily_solar_date_range = lunar_day_solar_date_range(year, month, day, q_leap)
        daily = {
            "year_ganzhi": q_stem + q_branch,
            "lunar_month": month,
            "lunar_day": day,
            "leap": q_leap,
            "solar_date_range": daily_solar_date_range,
            "day_ganzhi": day_ganzhi,
            "ming_branch": d_ming,
            "palaces": _layer_palaces(d_ming, natal_palace_by_branch, ruleset, star_positions),
            "sihua": _sihua_for_year(ruleset, day_ganzhi[0]),
            "liu_yao": _flow_yao(ruleset, day_ganzhi[0], day_ganzhi[1]),
        }
        layers["daily"] = daily

    hourly = None
    if daily is not None and (query.get("hour") is not None or query.get("hour_branch") is not None):
        hb = query.get("hour_branch")
        if hb is None:
            try:
                h, m = (int(x) for x in str(query["hour"]).split(":")[:2])
            except Exception as exc:  # noqa: BLE001
                raise InputValidationError(f"Invalid query hour: {query['hour']!r}") from exc
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise InputValidationError(f"Invalid query hour: {query['hour']!r}")
            hb = _shichen(ruleset, h * 60 + m)["branch"]
        if hb not in BRANCHES:
            raise InputValidationError(f"Invalid query hour_branch: {hb!r}")
        h_ming = BRANCHES[(BR[daily["ming_branch"]] + BR[hb]) % 12]
        time_gz, _ = hour_ganzhi(daily["day_ganzhi"][0], hb)
        candidate_rows = [
            dict(row) for row in ruleset.table("time.shichen")["rows"]
            if str(row.get("branch")) == hb
        ]
        selected_row = None
        if isinstance(query.get("hour"), str):
            try:
                hh, mm = (int(x) for x in str(query["hour"]).split(":")[:2])
                row = _shichen(ruleset, hh * 60 + mm)
                if str(row.get("branch")) == hb:
                    selected_row = row
            except Exception:  # noqa: BLE001
                selected_row = None
        if selected_row is None and len(candidate_rows) == 1:
            selected_row = candidate_rows[0]
        if selected_row is not None:
            time_range: dict[str, Any] = {
                "branch": hb,
                "start": selected_row.get("start"),
                "end": selected_row.get("end"),
                "name": selected_row.get("name"),
                "day_part": selected_row.get("day_part") or None,
                "basis": "shichen_table",
                "resolved": True,
                "ambiguous_day_part": False,
            }
        else:
            time_range = {
                "branch": hb,
                "start": None,
                "end": None,
                "name": None,
                "day_part": None,
                "basis": "shichen_table",
                "resolved": False,
                "ambiguous_day_part": True,
                "candidate_ranges": [
                    {
                        "name": row.get("name"),
                        "start": row.get("start"),
                        "end": row.get("end"),
                        "day_part": row.get("day_part") or None,
                    }
                    for row in candidate_rows
                ],
            }
        hourly = {
            "hour_branch": hb,
            "hour_ganzhi": time_gz,
            "time_range": time_range,
            "year_ganzhi": q_stem + q_branch,
            "ming_branch": h_ming,
            "palaces": _layer_palaces(h_ming, natal_palace_by_branch, ruleset, star_positions),
            "sihua": _sihua_for_year(ruleset, time_gz[0]),
            "liu_yao": _flow_yao(ruleset, time_gz[0], hb),
        }
        layers["hourly"] = hourly
    return layers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zi Wei Dou Shu deterministic chart engine")
    parser.add_argument("--calendar", choices=["solar", "lunar"], required=True)
    parser.add_argument("--date", required=True, help="YYYY-MM-DD (lunar year can be padded, e.g. 0181-07-23)")
    time_group = parser.add_mutually_exclusive_group(required=True)
    time_group.add_argument("--time", help="HH:MM")
    time_group.add_argument("--time-branch", choices=list(BRANCHES), help="Branch-only time (midpoint of branch)")
    parser.add_argument("--gender", choices=["male", "female", "男", "女"], required=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--leap", action="store_true", help="Lunar input is a leap month")
    parser.add_argument("--dst", choices=["auto", "yes", "no"], default="auto")
    parser.add_argument("--pan", choices=["heaven", "earth", "human", "天盤", "地盤", "人盤"], default="heaven")
    parser.add_argument("--year-ganzhi", default=None)
    parser.add_argument("--query-year", type=int, default=None)
    parser.add_argument("--query-age", type=int, default=None)
    parser.add_argument("--query-month", type=int, default=None)
    parser.add_argument("--query-day", type=int, default=None)
    parser.add_argument("--query-hour", default=None)
    parser.add_argument("--query-hour-branch", default=None)
    parser.add_argument("--query-day-ganzhi", default=None)
    parser.add_argument("--query-leap", action="store_true", help="Query month/day is a leap month")
    parser.add_argument("--ruleset", default=None, help="Ruleset directory (defaults to bundled docs/kb/rules/anshing)")
    parser.add_argument("--svg-output", default=None, help="Optional path to write standalone professional chart SVG")
    args = parser.parse_args(argv)
    data = {
        "calendar": args.calendar, "date": args.date,
        "gender": args.gender, "location": args.location, "leap": args.leap,
        "dst": args.dst,
    }
    if args.time is not None:
        data["time"] = args.time
    else:
        data["time_branch"] = args.time_branch
    if args.year_ganzhi:
        data["year_ganzhi"] = args.year_ganzhi
    query = {}
    if args.query_year is not None:
        query["year"] = args.query_year
    if args.query_age is not None:
        query["age"] = args.query_age
    if args.query_month is not None:
        query["month"] = args.query_month
    if args.query_day is not None:
        query["day"] = args.query_day
    if args.query_hour is not None:
        query["hour"] = args.query_hour
    if args.query_hour_branch is not None:
        query["hour_branch"] = args.query_hour_branch
    if args.query_day_ganzhi is not None:
        query["day_ganzhi"] = args.query_day_ganzhi
    if args.query_leap:
        query["leap"] = True
    try:
        ruleset = load_ruleset(args.ruleset) if args.ruleset else load_ruleset()
        errors = None
        from .rules import validate_ruleset
        errors = validate_ruleset(ruleset)
        if errors:
            raise ChartError("ruleset validation failed: " + "; ".join(errors[:3]))
        chart = build_chart(data, ruleset=ruleset, pan_type=args.pan, query=query or None)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.svg_output:
        try:
            from .render import render_chart_svg

            svg = render_chart_svg(chart)
            Path(args.svg_output).write_text(svg, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            print(f"error: {exc}", file=sys.stderr)
            return 1
    print(json.dumps(chart, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
