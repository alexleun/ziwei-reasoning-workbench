"""全盤主動假設評估：掃描十二宮、四化、煞曜與借星，按生活領域提出可驗證問題。

輸出僅為本機條件性推理與提問提示，不是固定預測、診斷或專業建議；健康領域亦只
提供一般作息、壓力與檢查討論方向，不作醫療診斷。
"""
from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from zwds.calendar import BRANCHES
from zwds.chart import MAIN_STARS, SHA_STARS
from zwds.rules import load_ruleset as load_anshing_rules

ROOT = Path(__file__).resolve().parents[2]


class WholeChartAssessmentError(RuntimeError):
    """Deterministic whole-chart assessment input/config error."""
SIGNAL_AUX_STARS = set(SHA_STARS) | {
    "天刑", "大耗", "天姚", "陰煞", "天傷", "天使", "劫煞", "亡神",
}
AUX_GOOD_STARS = {
    "左輔", "右弼", "文昌", "文曲", "天魁", "天鉞", "祿存", "天馬",
    "紅鸞", "天喜", "天姚", "天德", "月德", "龍池", "鳳閣", "三台",
    "八座", "恩光", "天貴",
}
PALACE_ORDER = [
    "命宮", "兄弟宮", "夫妻宮", "子女宮", "財帛宮", "疾厄宮",
    "遷移宮", "交友宮", "事業宮", "田宅宮", "福德宮", "父母宮",
]

DOMAINS: list[dict[str, Any]] = [
    {
        "id": "self",
        "label": "自我／命格節奏",
        "palaces": ["命宮", "福德宮"],
        "base_score": 4,
        "question": "你覺得自己較接近哪種節奏：開創、管理、技術、服務、自由？目前人生最想釐清的問題是事業、關係、健康、財務或移民？",
    },
    {
        "id": "career",
        "label": "事業／工作方向",
        "palaces": ["事業宮", "命宮", "遷移宮", "福德宮"],
        "base_score": 5,
        "question": "你目前工作偏向管理／決策、專業技術、自由業／創業，或是穩定體制？最近一兩年是否有轉職、升遷、權責變動、項目壓力或創業念頭？",
    },
    {
        "id": "wealth",
        "label": "財務／資產／收入模式",
        "palaces": ["財帛宮", "田宅宮", "福德宮"],
        "base_score": 4,
        "question": "你目前收入模式偏向固定薪金、佣金／生意、投資，或是多元收入？是否有置業、資產配置、現金流壓力、債務或重大財務決定想核實？",
    },
    {
        "id": "relationship",
        "label": "感情／婚姻／伴侶",
        "palaces": ["夫妻宮", "福德宮", "命宮"],
        "base_score": 5,
        "question": "你目前的感情／婚姻狀態如何？伴侶／對象相處偏向務實、浪漫、互補，或是容易有摩擦？最近是否有關係節點（結識、同居、結婚、分離、聚少離多）？",
    },
    {
        "id": "family",
        "label": "家庭／六親／責任",
        "palaces": ["父母宮", "兄弟宮", "子女宮", "田宅宮"],
        "base_score": 4,
        "question": "父母／長輩、兄弟姊妹、子女／晚輩之中，哪個關係最影響你？是否有家庭責任、教養、遺產、置業或資源分配問題？",
    },
    {
        "id": "social",
        "label": "社交／人際／合作團隊",
        "palaces": ["交友宮", "兄弟宮", "遷移宮"],
        "base_score": 3,
        "question": "你的朋友圈／合作夥伴／團隊是助力較多或消耗較多？最近是否有合夥、下屬、轉公司、社交圈或合作關係變化？",
    },
    {
        "id": "migration",
        "label": "遷移／異地／外部環境",
        "palaces": ["遷移宮", "命宮"],
        "base_score": 3,
        "question": "是否有海外／異地讀書、工作、搬遷或長期出差經驗？你覺得留在本地或外出發展較順？目前環境是助力或消耗？",
    },
    {
        "id": "inner",
        "label": "福德／內在／精神生活",
        "palaces": ["福德宮", "命宮"],
        "base_score": 4,
        "question": "你平時精神／睡眠／情緒狀態如何？是否有特別重視的興趣、信仰、研究、娛樂或人生意義課題？",
    },
    {
        "id": "education",
        "label": "學歷／學習／考試／專業資格",
        "palaces": ["命宮", "父母宮", "事業宮"],
        "base_score": 3,
        "question": "你的學歷／學習方式如何？是否有公開試、學位、專業資格、持續進修或海外升學計劃？",
    },
    {
        "id": "safety",
        "label": "意外／安全／手術／交通",
        "palaces": ["命宮", "遷移宮", "疾厄宮", "福德宮"],
        "base_score": 4,
        "question": "是否有交通、運動、工作或家居意外、手術、跌傷／骨折或高危活動？你平時警覺性／反應如何？",
    },
    {
        "id": "health",
        "label": "健康／身體",
        "palaces": ["疾厄宮", "福德宮", "命宮", "父母宮"],
        "base_score": 5,
        "question": "你最近身體是否有慢性病、手術、檢查異常、牙科／眼科問題或家族病史？",
    },
]

AGENT_PROTOCOL = [
    "Run whole-chart assessment after chart.cast/context and BEFORE replying to any chart question (not only health); use it to generate whole-chart hypotheses and validation questions.",
    "Read all 12 palaces with 三方四正/四化/煞曜/空宮借星; do not wait for the owner to name a life event or symptom before raising likely themes.",
    "Proactively ask 3-5 targeted questions from top_questions across the chart's strongest domains, then refine with the owner's real-life answers.",
    "Record answers as observations/life events/health notes; revise/append the reading when answers confirm, deny or re-rank hypotheses; use temporal layers (大限/流年/流月) to narrow timing.",
    "If the owner later raises a topic, check whether earlier assessment/readings already flagged it: connect back explicitly if yes; acknowledge the missed signal and update if no.",
    "Health is one domain of the whole-chart loop; use the same hypothesis → question → observation → revision method without claiming medical diagnosis.",
]

SUBJECT_TYPE_ALIASES = {
    "human": "human",
    "person": "human",
    "individual": "human",
    "entity": "entity",
    "non_human": "entity",
    "non-human": "entity",
    "nonhuman": "entity",
    "ai": "entity",
    "product": "entity",
    "project": "entity",
    "organization": "entity",
    "organisation": "entity",
    "org": "entity",
    "company": "entity",
}

ENTITY_PALACE_ROLES = {
    "命宮": "核心實體／品牌定位與核心動能",
    "兄弟宮": "同級產品／內部團隊／協作單元",
    "夫妻宮": "關鍵夥伴／聯盟／主要對手",
    "子女宮": "衍生產品／用戶／創作者或用戶生態",
    "財帛宮": "資金／估值／收入模式",
    "疾厄宮": "系統健康／技術債／運作風險",
    "遷移宮": "外部市場／監管／地緣環境／公眾輿情",
    "交友宮": "生態夥伴／同業／渠道／開發者",
    "事業宮": "核心能力／模型／產品業務／運營",
    "田宅宮": "算力基建／資料／公司架構／基礎設施",
    "福德宮": "願景／敘事／情緒／信任",
    "父母宮": "治理／董事會／權威／主要金主／監管",
}

ENTITY_DOMAIN_OVERRIDES = {
    "self": {
        "label": "核心實體／品牌定位與節奏",
        "question": "這個實體／產品的核心定位與節奏是開創、平台、技術、服務或內容？目前最想驗證的是定位、治理、資金或外部環境？",
    },
    "career": {
        "label": "產品／能力／業務運營",
        "question": "核心產品／模型能力／業務運營目前階段如何？最近一兩年是否有版本躍升、商業化、組織重組、競爭壓力或路線調整？",
    },
    "wealth": {
        "label": "資金／估值／收入模式",
        "question": "資金來源／估值／收入模式偏向訂閱、企業合約、廣告、生態分成或資本開支驅動？是否有融資、估值重估、現金流或算力資本開支壓力？",
    },
    "relationship": {
        "label": "關鍵夥伴／聯盟／用戶關係",
        "question": "關鍵夥伴／聯盟／平台關係／用戶社群如何？是否有合作、平台政策、競爭對手或用戶流失／反彈事件？",
    },
    "family": {
        "label": "治理／權威／主要金主",
        "question": "董事會／管理層／主要金主／監管／母公司關係之中，哪個最影響決策？是否有治理重組、權力更替、監管或資本結構問題？",
    },
    "social": {
        "label": "生態／同業／開發者渠道",
        "question": "生態夥伴／開發者／同業／渠道是助力較多或競爭較多？是否有平台政策、開發者生態、合夥或同業競爭變化？",
    },
    "migration": {
        "label": "外部市場／監管／地緣輿情",
        "question": "外部市場／監管／地緣環境／公眾輿情目前是順風或逆風？是否有區域市場、合規、地緣或外部敘事衝擊？",
    },
    "inner": {
        "label": "願景／敘事／信任與情緒",
        "question": "實體／產品的願景、品牌敘事與公眾信任目前偏向樂觀、熱度、疑慮或危機？內部情緒／士氣是否有壓力？",
    },
    "education": {
        "label": "模型訓練／知識更新／評測認證",
        "question": "模型／知識／訓練資料更新、評測基準、專業認證或學習曲線目前如何？是否有能力落差、資料瓶頸或評測壓力？",
    },
    "safety": {
        "label": "安全／合規／運作事故",
        "question": "是否有安全事故、誤用、資安、合規、訴訟、服務中斷或高風險部署問題？你平時如何設界限／監控？",
    },
    "health": {
        "label": "系統健康／運作風險／技術債",
        "question": "系統健康／運作風險／技術債／容量／外部依賴目前如何？是否有服務不穩、故障、瓶頸、維護負擔或事故風險？",
    },
}

ENTITY_PROFILE_NOTES = [
    "Non-human/entity chart mapping is a conventional functional metaphor, not a literal human life chart; confirm mapping and time-basis/first-order scenario assumptions with the owner.",
    "命宮=core entity/brand, 父母=governance/funders/regulators, 事業=capability/product operations, 財帛=funding/valuation, 田宅=compute/data/infrastructure, 子女=derivatives/users, 交友=ecosystem/partners, 遷移=external market/regulation, 福德=vision/trust/sentiment, 疾厄=system health/operational risk.",
    "Human-specific health prompts are skipped for entity charts; use operational/system risk prompts instead unless the owner explicitly requests a human-metaphor lens.",
]

ENTITY_PROTOCOL_LINE = (
    "Non-human/entity chart: use the functional palace mapping in subject_profile; "
    "do not ask human dental/marriage/children questions unless the owner explicitly "
    "requests that metaphor; label the mapping and time-basis/scenario assumptions."
)

TIME_SCOPES = {
    "natal", "current", "recent", "timing", "decision", "event",
    "historical", "life_review", "big_limit", "annual", "monthly",
}
TIME_SCOPE_ALIASES = {
    "whole_life": "life_review",
    "wholelife": "life_review",
    "lifereview": "life_review",
    "life_story": "life_review",
    "history": "historical",
    "present": "current",
    "now": "current",
    "near_term": "recent",
}


def _normalize_time_scope(value: Any) -> str:
    if value is None:
        return "current"
    raw = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    normalized = TIME_SCOPE_ALIASES.get(raw, raw)
    if normalized not in TIME_SCOPES:
        raise WholeChartAssessmentError(
            f"unknown time_scope {value!r}; expected one of {sorted(TIME_SCOPES)}"
        )
    return normalized


def _adapt_scope_wording(text: str, time_scope: str) -> str:
    if time_scope not in {"historical", "life_review"}:
        return text
    replacements = [
        ("你而家", "你當時／一生中"),
        ("而家", "當時／整體"),
        ("最近一兩年", "相關人生階段"),
        ("近年有冇", "相關時期有冇"),
        ("近年", "相關時期"),
        ("目前", "相關時期"),
        ("最近", "相關時期"),
        ("近期", "相關時期"),
    ]
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def _normalize_subject_type(value: Any) -> str:
    if value is None:
        return "human"
    if not isinstance(value, str) or not value.strip():
        raise WholeChartAssessmentError(
            "subject_type must be 'human' or 'entity' (aliases: ai/product/organization)"
        )
    key = value.strip().lower().replace(" ", "_")
    if key not in SUBJECT_TYPE_ALIASES:
        raise WholeChartAssessmentError(
            f"unknown subject_type {value!r}; expected 'human' or 'entity'"
        )
    return SUBJECT_TYPE_ALIASES[key]


def _extract_chart(chart: dict[str, Any]) -> dict[str, Any]:
    if isinstance(chart, dict) and isinstance(chart.get("result"), dict):
        chart = chart["result"].get("chart", chart)
    if isinstance(chart, dict) and isinstance(chart.get("chart"), dict):
        chart = chart["chart"]
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list):
        raise WholeChartAssessmentError(
            "chart JSON must contain palaces list, or be a chart.cast envelope"
        )
    return chart


@lru_cache(maxsize=1)
def _stem_sihua_table() -> dict[str, dict[str, str]]:
    """Ten-stem four-transformation table used for basic cross-school lens.

    The table is shared structural data; we expose palace-stem self-sihua and
    flying-sihua edges separately from natal year-stem sihua so cases
    from 自化/飛星 lineages can be inspected without silently mixing schools.
    """
    ruleset = load_anshing_rules()
    table = ruleset.table("stars.sihua")
    out: dict[str, dict[str, str]] = {}
    for row in table.get("rows") or []:
        if not isinstance(row, dict) or not row.get("stem"):
            continue
        out[str(row["stem"])] = {
            key: str(row[key])
            for key in ("化祿", "化權", "化科", "化忌")
            if key in row and row[key] is not None
        }
    return out


def _opposite_branch(branch: Any) -> str | None:
    if not isinstance(branch, str) or branch not in BRANCHES:
        return None
    return BRANCHES[(BRANCHES.index(branch) + 6) % 12]


def _attach_cross_school_layers(
    snaps: dict[str, dict[str, Any]],
    sihua_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Add basic palace-stem self-sihua/flying-sihua structural features.

    This is a transparent cross-school structural lens (standard ten-stem four
    transformations), not a full lineage rule engine. It is kept separate from
    natal year-stem sihua. It also exposes raw directionality
    (self / opposite / other), opposite-palace outgoing/incoming edges, and
    structural body/use links between natal year-stem sihua (體) and palace-stem
    self/opposite sihua (用), without claiming one school's terminology as final.
    """
    stem_table = _stem_sihua_table()
    star_locations: dict[str, list[str]] = {}
    for name, snap in snaps.items():
        for star in snap.get("effective_all_stars") or []:
            star_locations.setdefault(str(star), []).append(name)
    self_all: list[dict[str, Any]] = []
    flying_all: list[dict[str, Any]] = []
    opposite_all: list[dict[str, Any]] = []
    for name, snap in snaps.items():
        stem = str(snap.get("stem") or "")
        mapping = stem_table.get(stem, {})
        snap["stem_sihua"] = dict(mapping)
        self_sihua: list[str] = []
        flying_for_palace: list[dict[str, Any]] = []
        from_branch = snap.get("branch")
        opp_branch = _opposite_branch(from_branch)
        for htype, star in mapping.items():
            if star in (snap.get("effective_all_stars") or []):
                label = f"{htype}:{star}"
                self_sihua.append(label)
                self_all.append({
                    "palace": name, "branch": from_branch, "stem": stem,
                    "type": htype, "star": star,
                })
            for target in star_locations.get(star, []):
                to_branch = snaps[target].get("branch")
                if target == name:
                    relation = "self"
                elif opp_branch is not None and to_branch == opp_branch:
                    relation = "opposite"
                else:
                    relation = "other"
                edge = {
                    "from_palace": name,
                    "from_branch": from_branch,
                    "stem": stem,
                    "type": htype,
                    "star": star,
                    "to_palace": target,
                    "to_branch": to_branch,
                    "is_self": target == name,
                    "relation": relation,
                }
                flying_for_palace.append(edge)
                flying_all.append(edge)
                if relation == "opposite":
                    opposite_all.append(edge)
        snap["self_sihua"] = self_sihua
        snap["flying_sihua"] = flying_for_palace
    for snap in snaps.values():
        target = snap["palace"]
        snap["incoming_sihua"] = [
            f"{edge['from_palace']}({edge['stem']}) {edge['type']}:{edge['star']}"
            for edge in flying_all
            if edge["to_palace"] == target and edge["from_palace"] != target
        ]
        snap["opposite_outgoing_sihua"] = [
            f"{edge['type']}:{edge['star']}->{edge['to_palace']}"
            for edge in flying_all
            if edge["from_palace"] == target and edge["relation"] == "opposite"
        ]
        snap["opposite_incoming_sihua"] = [
            f"{edge['from_palace']}({edge['stem']}) {edge['type']}:{edge['star']}"
            for edge in flying_all
            if edge["to_palace"] == target and edge["relation"] == "opposite"
        ]
    natal_sihua_norm = {
        str(k): str(v) for k, v in (sihua_map or {}).items()
        if v is not None
    }
    natal_locations: dict[str, str] = {}
    for htype, star in natal_sihua_norm.items():
        for name, snap in snaps.items():
            if star in (snap.get("effective_all_stars") or []):
                natal_locations[htype] = name
                break
    body_use_links: list[dict[str, Any]] = []
    for edge in self_all + opposite_all:
        htype = str(edge["type"])
        star = str(edge["star"])
        natal_star = natal_sihua_norm.get(htype)
        if natal_star == star:
            relation = "same_type_star_as_natal"
        elif star in natal_sihua_norm.values():
            relation = "star_is_natal_sihua_other_type"
        elif natal_star is not None:
            relation = "same_type_other_star"
        else:
            relation = "no_natal_sihua_match"
        is_self_edge = "to_palace" not in edge
        body_use_links.append({
            "palace": edge.get("palace") or edge.get("from_palace"),
            "branch": edge.get("branch") or edge.get("from_branch"),
            "stem": edge.get("stem"),
            "type": htype,
            "star": star,
            "edge": "self_sihua" if is_self_edge else "opposite_sihua",
            "natal_same_type_star": natal_star,
            "natal_same_type_star_palace": natal_locations.get(htype),
            "body_use_relation": relation,
        })
    return {
        "school_namespace": "basic_palace_stem_self_and_flying_sihua",
        "lens_version": "1.1",
        "self_sihua": self_all,
        "flying_sihua": flying_all,
        "opposite_sihua": opposite_all,
        "body_use": {
            "natal_sihua": [
                {
                    "type": htype,
                    "star": star,
                    "palace": natal_locations.get(htype),
                }
                for htype, star in natal_sihua_norm.items()
            ],
            "self_sihua_links": [
                link for link in body_use_links if link["edge"] == "self_sihua"
            ],
            "opposite_sihua_links": [
                link for link in body_use_links if link["edge"] == "opposite_sihua"
            ],
        },
        "notes": [
            "Basic palace-stem 四化 (自化/宮干飛星) structural lens; separate from natal year-stem sihua.",
            "Intended to let cross-school public cases (e.g. 自化/飛星) be inspected natively; not a complete lineage rule engine.",
            "Raw direction fields (self/opposite/other; opposite outgoing/incoming) are provided because schools differ on 向心/離心 naming; do not assume one school's terminology is settled.",
            "Body/use links structurally compare natal year-stem sihua (體) with palace-stem self/opposite sihua (用); school-specific interpretation of 體用/欽天 details remains a separate rule layer.",
            "Always label school/lens when comparing conclusions; do not merge lineages silently.",
        ],
    }


def _star_names(palace: dict[str, Any], *, include_shensha: bool = False) -> list[str]:
    names: list[str] = []
    for star in palace.get("stars") or []:
        if isinstance(star, dict):
            name = star.get("name")
            category = star.get("category")
            if not isinstance(name, str):
                continue
            if not include_shensha and category == "神煞":
                continue
            if name not in names:
                names.append(name)
        else:
            name = str(star)
            if name not in names:
                names.append(name)
    return names


def _palace_snapshot(
    chart: dict[str, Any],
    palace: dict[str, Any],
    palace_name_by_branch: dict[str, dict[str, Any]],
    sihua_map: dict[str, Any],
) -> dict[str, Any]:
    branch = str(palace.get("branch"))
    relations = palace.get("relations") or {}
    direct_all = _star_names(palace)
    direct_main = [s for s in direct_all if s in MAIN_STARS]
    borrowed_from = None
    borrowed_all: list[str] = []
    effective_main = list(direct_main)
    effective_all = list(direct_all)
    if not direct_main:
        opposite_branch = relations.get("opposite")
        opposite = palace_name_by_branch.get(str(opposite_branch))
        if opposite:
            borrowed_from = str(opposite_branch)
            borrowed_all = _star_names(opposite)
            effective_all = list(dict.fromkeys(direct_all + borrowed_all))
            effective_main = [s for s in borrowed_all if s in MAIN_STARS]
    sha_stars = [s for s in effective_all if s in SIGNAL_AUX_STARS]
    aux_stars = [
        s for s in effective_all
        if s not in effective_main and s not in sha_stars
    ]
    good_stars = [s for s in aux_stars if s in AUX_GOOD_STARS]
    sihua: list[str] = []
    sihua_map_norm = {str(k): str(v) for k, v in sihua_map.items()}
    for htype, star in sihua_map_norm.items():
        if star in effective_all:
            sihua.append(f"{htype}:{star}")
    return {
        "palace": str(palace.get("palace")),
        "branch": branch,
        "stem": palace.get("stem"),
        "is_ming": bool(palace.get("is_ming")),
        "is_shen": bool(palace.get("is_shen")),
        "direct_main_stars": direct_main,
        "effective_main_stars": effective_main,
        "borrowed_from": borrowed_from,
        "borrowed_all_stars": borrowed_all,
        "effective_all_stars": effective_all,
        "sha_stars": sha_stars,
        "aux_stars": aux_stars,
        "good_stars": good_stars,
        "sihua": sihua,
        "relations": {
            "opposite": relations.get("opposite"),
            "trines": list(relations.get("trines") or []),
            "sanfang_sizheng": list(relations.get("sanfang_sizheng") or []),
        },
    }


def _human_feature_probes(domain_id: str, snaps: list[dict[str, Any]]) -> list[str]:
    """Build signal-specific follow-up probes for human charts."""
    probes: list[str] = []
    main_by_palace = {s["palace"]: set(s["effective_main_stars"]) for s in snaps}
    sihua_all = {s["palace"]: s["sihua"] for s in snaps}
    sha_all = {s["palace"]: s["sha_stars"] for s in snaps}
    borrowed = {s["palace"]: s["borrowed_from"] for s in snaps}
    if domain_id == "career":
        sy = main_by_palace.get("事業宮", set())
        sy_sihua = sihua_all.get("事業宮", [])
        sy_sha = sha_all.get("事業宮", [])
        if sy & {"紫微", "天府", "太陽", "武曲", "天相"}:
            probes.append("事業宮見管理／領導型主星，你是否擔任過管理、項目負責人或需要對外承擔決策？")
        if any(h.startswith("化權") or h.startswith("化祿") for h in sy_sihua):
            probes.append("事業宮見化權／化祿，近年是否有升遷、權責增加或收入隨責任上升？")
        if any(h.startswith("化忌") for h in sy_sihua) or sy_sha:
            probes.append("同時見化忌／煞曜，是否有工作壓力、人事摩擦、項目反覆或轉場念頭？")
        if (
            any(sha_all.get(p) for p in ("命宮", "遷移宮", "福德宮"))
            or (main_by_palace.get("命宮", set()) & {"七殺", "破軍", "武曲", "貪狼", "廉貞"})
        ):
            probes.append("工作是否涉及高風險體力／動作、前線決策、經常外出或轉場，或需要高強度體能／曝光？")
        literary_or_ke = (
            any(
                any(s in (snap.get("good_stars") or []) for s in ("文昌", "文曲", "左輔", "右弼", "天魁", "天鉞"))
                for snap in snaps
            )
            or any(any(h.startswith("化科") for h in snap.get("sihua", [])) for snap in snaps)
            or any(
                main_by_palace.get(p, set()) & {"天同", "太陰", "貪狼", "廉貞"}
                for p in ("事業宮", "命宮", "遷移宮", "福德宮")
            )
        )
        if literary_or_ke:
            probes.append("工作是否偏創作／藝術／媒體／表演／教學／專業認證，或靠作品、名氣、專業口碑累積？")
    elif domain_id == "wealth":
        cb = main_by_palace.get("財帛宮", set())
        tz = main_by_palace.get("田宅宮", set())
        cb_sihua = sihua_all.get("財帛宮", []) + sihua_all.get("田宅宮", [])
        if cb & {"武曲", "太陰", "天府", "祿存", "化祿"} or any(h.startswith("化祿") for h in cb_sihua):
            probes.append("財帛／田宅見財星或化祿，你是否較重視儲蓄、置業或穩定現金流？")
        if any(h.startswith("化忌") for h in cb_sihua) or sha_all.get("財帛宮") or sha_all.get("田宅宮"):
            probes.append("財帛／田宅見化忌或煞曜，是否有投資失利、破財、負債、被騙、現金流壓力、樓按或家庭財務負擔？")
    elif domain_id == "relationship":
        fq = main_by_palace.get("夫妻宮", set())
        fq_sihua = sihua_all.get("夫妻宮", [])
        fq_sha = sha_all.get("夫妻宮", [])
        if fq:
            probes.append(f"夫妻宮見{'、'.join(sorted(fq))}，你的伴侶／對象是否偏{'、'.join(sorted(fq))}型性格？")
        rel_has_signal = (
            any(h.startswith("化忌") for h in fq_sihua)
            or any(sha_all.get(p) for p in ("夫妻宮", "福德宮", "命宮"))
            or any(
                any(h.startswith("化忌") for h in sihua_all.get(p, []))
                for p in ("夫妻宮", "福德宮", "命宮")
            )
        )
        if rel_has_signal:
            probes.append("夫妻／福德／命宮見煞或化忌，關係是否有重大轉折（分離、離婚、喪偶、再婚、長期分居或反覆拉扯）？")
    elif domain_id == "family":
        probes.append("是否有子女／晚輩？大約幾個、男女／排行？與他們關係如何？")
        if borrowed.get("父母宮") or borrowed.get("兄弟宮") or borrowed.get("子女宮"):
            probes.append("六親宮見空宮借星，家庭關係是否較受外在環境／長輩影響，或聚散較明顯？")
        if sha_all.get("父母宮") or sha_all.get("兄弟宮") or sha_all.get("子女宮"):
            probes.append("父母／兄弟／子女宮見煞，是否有家庭責任、代溝、照顧壓力或資源分配問題？")
    elif domain_id == "social":
        jy = main_by_palace.get("交友宮", set())
        if jy:
            probes.append(f"交友宮見{'、'.join(sorted(jy))}，你的朋友／合作夥伴多數是助力、競爭或消耗？")
        if sha_all.get("交友宮"):
            probes.append("交友宮見煞，最近是否有合夥糾紛、下屬問題或社交圈重整？")
    elif domain_id == "migration":
        qy = main_by_palace.get("遷移宮", set())
        if qy:
            probes.append(f"遷移宮見{'、'.join(sorted(qy))}，你外出／異地發展時是較順、較辛苦或容易遇到貴人？")
        if borrowed.get("遷移宮"):
            probes.append("遷移宮空宮借星，你是否經常因外部環境／工作安排而轉換地方或節奏？")
    elif domain_id == "inner":
        fd_sihua = sihua_all.get("福德宮", [])
        if sha_all.get("福德宮") or any(h.startswith("化忌") for h in fd_sihua):
            probes.append("福德宮見煞／化忌，你是否容易思考過多、失眠、焦慮或精神內耗？")
        else:
            probes.append("福德宮較穩，你平時減壓主要靠興趣、運動、宗教／信仰或獨處？")
    elif domain_id == "education":
        edu_palaces = ["命宮", "父母宮", "事業宮"]
        literary = any(
            any(s in (snap.get("good_stars") or []) for s in ("文昌", "文曲"))
            for snap in snaps
        )
        ke = any(
            any(h.startswith("化科") for h in snap.get("sihua", []))
            for snap in snaps
        )
        if literary or ke:
            probes.append("命宮／父母／事業見文昌、文曲或化科，是否有大學／專業資格／公開試／持續進修或靠考試取證？")
        if any(sha_all.get(p) for p in edu_palaces) or any(
            any(h.startswith("化忌") for h in sihua_all.get(p, [])) for p in edu_palaces
        ):
            probes.append("學業線見煞／化忌，是否有考試壓力、偏科、轉科、留學適應或學歷中斷？")
    elif domain_id == "safety":
        safety_palaces = ["命宮", "遷移宮", "疾厄宮", "福德宮"]
        strong_move = {"七殺", "破軍", "武曲", "貪狼", "廉貞"}
        if any(sha_all.get(p) for p in safety_palaces) or any(
            main_by_palace.get(p, set()) & strong_move for p in safety_palaces
        ):
            probes.append("命／遷／疾／福見煞、火鈴羊陀或七殺破軍，是否有交通／運動／工作意外、手術、骨折、跌傷或高危活動？")
    elif domain_id == "health":
        health_palaces = ["疾厄宮", "福德宮", "命宮", "父母宮", "夫妻宮", "遷移宮"]
        if any(sha_all.get(p) for p in health_palaces) or any(
            any(h.startswith("化忌") for h in sihua_all.get(p, [])) for p in health_palaces
        ):
            probes.append("疾厄／福德／命／父母等宮見煞或化忌，最近是否有睡眠、體力、壓力、作息或檢查方面的變化？")
        else:
            probes.append("疾厄宮較穩，平時作息、運動、睡眠與壓力管理如何？是否有想核對的體質或生活習慣？")
        probes.append("以上僅是一般生活作息與壓力討論，不構成醫療診斷或治療建議；如有不適請諮詢合資格專業人士。")
    return probes


def _entity_feature_probes(domain_id: str, snaps: list[dict[str, Any]]) -> list[str]:
    """Build functional probes for non-human/product/organization charts."""
    probes: list[str] = []
    main_by_palace = {s["palace"]: set(s["effective_main_stars"]) for s in snaps}
    sihua_all = {s["palace"]: s["sihua"] for s in snaps}
    sha_all = {s["palace"]: s["sha_stars"] for s in snaps}
    borrowed = {s["palace"]: s["borrowed_from"] for s in snaps}
    if domain_id == "self":
        ming = main_by_palace.get("命宮", set())
        if ming:
            probes.append(f"命宮（核心實體）見{'、'.join(sorted(ming))}，你認為這個實體／產品的核心定位與對外形象偏向哪種？")
        if sha_all.get("命宮") or any(h.startswith("化忌") for h in sihua_all.get("命宮", [])):
            probes.append("命宮見煞或化忌，核心定位／品牌曾否出現方向搖擺、信任衝擊或身份重組？")
    elif domain_id == "career":
        sy = main_by_palace.get("事業宮", set())
        sy_sihua = sihua_all.get("事業宮", [])
        sy_sha = sha_all.get("事業宮", [])
        if sy & {"紫微", "天府", "太陽", "武曲", "天相"}:
            probes.append("事業宮（能力／業務）見管理／平台型主星，核心產品或模型業務是否偏平台、決策或基礎能力？")
        if any(h.startswith("化權") or h.startswith("化祿") for h in sy_sihua):
            probes.append("事業宮見化權／化祿，近一年是否有產品能力躍升、商業化加速或路線擴張？")
        if any(h.startswith("化忌") for h in sy_sihua) or sy_sha:
            probes.append("同時見化忌／煞曜，模型／產品／業務是否有反覆、競爭壓力、重構或交付風險？")
        if (
            any(sha_all.get(p) for p in ("命宮", "遷移宮", "福德宮"))
            or (main_by_palace.get("命宮", set()) & {"七殺", "破軍", "武曲", "貪狼", "廉貞"})
        ):
            probes.append("核心節奏是否偏高速試錯、高曝光或高資本／算力投入，需要靠外部成果驗證？")
    elif domain_id == "wealth":
        cb = main_by_palace.get("財帛宮", set())
        cb_sihua = sihua_all.get("財帛宮", []) + sihua_all.get("田宅宮", [])
        if cb & {"武曲", "太陰", "天府", "祿存", "化祿"} or any(h.startswith("化祿") for h in cb_sihua):
            probes.append("財帛／田宅（資金／基建）見財星或化祿，資金模式是否偏訂閱／企業合約／資本投入後回收，或基建資產支撐？")
        if any(h.startswith("化忌") for h in cb_sihua) or sha_all.get("財帛宮") or sha_all.get("田宅宮"):
            probes.append("財帛／田宅見化忌或煞曜，是否有估值回調、融資收緊、資本開支過重、現金流壓力或基建／資料風險？")
    elif domain_id == "relationship":
        fq = main_by_palace.get("夫妻宮", set())
        if fq:
            probes.append(f"夫妻宮（關鍵夥伴／聯盟／對手）見{'、'.join(sorted(fq))}，主要合作關係偏向互補、競爭、依附或高摩擦？")
        if (
            any(h.startswith("化忌") for h in sihua_all.get("夫妻宮", []))
            or any(sha_all.get(p) for p in ("夫妻宮", "福德宮", "命宮"))
            or any(
                any(h.startswith("化忌") for h in sihua_all.get(p, []))
                for p in ("夫妻宮", "福德宮", "命宮")
            )
        ):
            probes.append("夫妻／福德／命宮見煞或化忌，夥伴／聯盟／平台／用戶關係是否有重大轉折（合作破裂、政策抽離、用戶流失或反彈）？")
    elif domain_id == "family":
        probes.append("治理／董事會／主要金主／監管／母子公司關係之中，哪個最影響這個實體的決策？")
        if borrowed.get("父母宮") or borrowed.get("兄弟宮") or borrowed.get("子女宮"):
            probes.append("六親宮見空宮借星，治理／金主／衍生產品關係是否較受外部環境或母公司影響，或架構重組較明顯？")
        if sha_all.get("父母宮") or sha_all.get("兄弟宮") or sha_all.get("子女宮"):
            probes.append("父母／兄弟／子女宮見煞，是否有治理衝突、權力更替、監管／金主壓力或組織架構調整？")
    elif domain_id == "social":
        jy = main_by_palace.get("交友宮", set())
        if jy:
            probes.append(f"交友宮（生態／同業／渠道）見{'、'.join(sorted(jy))}，生態夥伴／開發者／同業多數是助力、競爭或消耗？")
        if sha_all.get("交友宮"):
            probes.append("交友宮見煞，最近是否有平台政策爭議、生態反彈、渠道重整或同業摩擦？")
    elif domain_id == "migration":
        qy = main_by_palace.get("遷移宮", set())
        if qy:
            probes.append(f"遷移宮（外部市場／監管／輿情）見{'、'.join(sorted(qy))}，外部市場／監管／公眾環境是順風、逆風或容易有突發衝擊？")
        if borrowed.get("遷移宮"):
            probes.append("遷移宮空宮借星，外部市場／輿情／地緣環境是否經常令節奏或政策突然改變？")
    elif domain_id == "inner":
        fd_sihua = sihua_all.get("福德宮", [])
        if sha_all.get("福德宮") or any(h.startswith("化忌") for h in fd_sihua):
            probes.append("福德宮（願景／敘事／信任）見煞／化忌，公眾敘事／內部情緒／信任是否有疑慮、反轉或內耗？")
        else:
            probes.append("福德宮較穩，實體／產品的願景與公眾信任主要靠產品成果、品牌敘事或社群支持？")
    elif domain_id == "education":
        edu_palaces = ["命宮", "父母宮", "事業宮"]
        literary = any(
            any(s in (snap.get("good_stars") or []) for s in ("文昌", "文曲"))
            for snap in snaps
        )
        ke = any(
            any(h.startswith("化科") for h in snap.get("sihua", []))
            for snap in snaps
        )
        if literary or ke:
            probes.append("命宮／父母／事業見文昌、文曲或化科，能力／評測／認證是否靠訓練資料、基準測試、專業審核或公開發表累積？")
        if any(sha_all.get(p) for p in edu_palaces) or any(
            any(h.startswith("化忌") for h in sihua_all.get(p, [])) for p in edu_palaces
        ):
            probes.append("能力線見煞／化忌，是否有訓練／資料瓶頸、評測落差、版本反覆或認證／合規壓力？")
    elif domain_id == "safety":
        safety_palaces = ["命宮", "遷移宮", "疾厄宮", "福德宮"]
        strong_move = {"七殺", "破軍", "武曲", "貪狼", "廉貞"}
        if any(sha_all.get(p) for p in safety_palaces) or any(
            main_by_palace.get(p, set()) & strong_move for p in safety_palaces
        ):
            probes.append("命／遷／疾／福見煞、火鈴羊陀或七殺破軍，是否有安全事故、誤用／濫用、資安、合規、訴訟、服務中斷或高風險部署問題？")
    elif domain_id == "health":
        probes.append("系統健康／運作風險：是否有服務不穩、故障、容量瓶頸、技術債、外部依賴或維護事故？")
        if any(sha_all.get(p) for p in ("疾厄宮", "福德宮", "命宮", "父母宮")) or any(
            any(h.startswith("化忌") for h in sihua_all.get(p, []))
            for p in ("疾厄宮", "福德宮", "命宮", "父母宮")
        ):
            probes.append("疾厄／福德／命／父母宮見煞或化忌，運作風險／技術債／依賴是否已造成實際壓力或事故，需要優先處理？")
    return probes


def _cross_school_probes(snaps: list[dict[str, Any]]) -> list[str]:
    cross_lines: list[str] = []
    for snap in snaps:
        parts: list[str] = []
        if snap.get("self_sihua"):
            parts.append("自化 " + "、".join(snap["self_sihua"]))
        if snap.get("opposite_outgoing_sihua"):
            parts.append("飛對宮 " + "、".join(snap["opposite_outgoing_sihua"]))
        if snap.get("opposite_incoming_sihua"):
            parts.append("對宮飛入 " + "、".join(snap["opposite_incoming_sihua"][:2]))
        incoming_ji = [x for x in (snap.get("incoming_sihua") or []) if "化忌" in x]
        if incoming_ji:
            parts.append("受化忌 " + "、".join(incoming_ji[:2]))
        if parts:
            cross_lines.append(f"{snap['palace']}（{snap.get('stem') or ''}）" + "；".join(parts))
    if cross_lines:
        return [
            "宮干四化透鏡：" + "；".join(cross_lines[:3])
            + "（此為自化／宮干飛星透鏡，與本命年干四化分開判讀）"
        ]
    return []


def _feature_probes(
    domain_id: str,
    snaps: list[dict[str, Any]],
    *,
    subject_type: str = "human",
) -> list[str]:
    """Build signal-specific follow-up probes from the domain palaces."""
    probes = (
        _entity_feature_probes(domain_id, snaps)
        if subject_type == "entity"
        else _human_feature_probes(domain_id, snaps)
    )
    probes.extend(_cross_school_probes(snaps))
    return probes


def _normalize_focus_domains(focus_domain: Any = None, focus_domains: Any = None) -> list[str]:
    raw: list[str] = []
    for value in (focus_domain, focus_domains):
        if value is None:
            continue
        if isinstance(value, str):
            raw.extend(x.strip() for x in value.split(",") if x.strip())
        elif isinstance(value, (list, tuple)):
            for item in value:
                if not isinstance(item, str):
                    raise WholeChartAssessmentError("focus domain values must be strings")
                raw.extend(x.strip() for x in item.split(",") if x.strip())
        else:
            raise WholeChartAssessmentError("focus_domain/focus_domains must be string or list of strings")
    valid_domains = {str(d["id"]) for d in DOMAINS}
    out: list[str] = []
    for domain_id in raw:
        if domain_id not in valid_domains:
            raise WholeChartAssessmentError(
                f"unknown focus_domain {domain_id!r}; expected one of {sorted(valid_domains)}"
            )
        if domain_id not in out:
            out.append(domain_id)
    return out


def assess_whole_chart(
    chart: dict[str, Any],
    *,
    include_health: bool = True,
    max_questions: int = 8,
    focus_domain: Any = None,
    focus_domains: Any = None,
    subject_type: Any = "human",
    time_scope: Any = "current",
) -> dict[str, Any]:
    chart = _extract_chart(chart)
    normalized_subject_type = _normalize_subject_type(subject_type)
    normalized_time_scope = _normalize_time_scope(time_scope)
    is_entity = normalized_subject_type == "entity"
    focus_domains_list = _normalize_focus_domains(focus_domain, focus_domains)
    sihua_map = chart.get("sihua") if isinstance(chart.get("sihua"), dict) else {}
    palaces_by_name: dict[str, dict[str, Any]] = {}
    palace_name_by_branch: dict[str, dict[str, Any]] = {}
    for palace in chart.get("palaces") or []:
        if not isinstance(palace, dict):
            continue
        name = str(palace.get("palace"))
        palaces_by_name[name] = palace
        branch = palace.get("branch")
        if isinstance(branch, str):
            palace_name_by_branch[branch] = palace
    snaps: dict[str, dict[str, Any]] = {
        name: _palace_snapshot(chart, palace, palace_name_by_branch, sihua_map)
        for name, palace in palaces_by_name.items()
    }
    cross_school_features = _attach_cross_school_layers(snaps, sihua_map)
    raw_input = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    raw_corrected = raw_input.get("corrected") if isinstance(raw_input.get("corrected"), dict) else None
    time_correction = None
    time_correction_note = None
    if raw_corrected:
        time_correction = {
            "corrected_date": raw_corrected.get("corrected_date"),
            "corrected_time": raw_corrected.get("corrected_time"),
            "hour_branch": raw_corrected.get("hour_branch"),
            "city_offset_minutes": raw_corrected.get("city_offset_minutes"),
            "date_shift": raw_corrected.get("date_shift"),
            "dst_applied": raw_corrected.get("dst_applied"),
        }
        offset_val = raw_corrected.get("city_offset_minutes")
        date_shift_val = raw_corrected.get("date_shift")
        if (
            isinstance(offset_val, (int, float)) and abs(offset_val) >= 120
        ) or (isinstance(date_shift_val, int) and date_shift_val != 0):
            time_correction_note = (
                f"Time correction applied (city offset {offset_val} min, date_shift {date_shift_val}); "
                "confirm the birth/event time-basis (e.g. Luoyang-equivalent vs local/UTC) because "
                "large offsets can move the date and hour branch, changing the whole chart scenario."
            )

    health_error = None

    sihua_locations: dict[str, dict[str, str]] = {}
    for htype, star in sihua_map.items():
        star_s = str(star)
        found_palace = None
        for name, snap in snaps.items():
            if star_s in snap["effective_all_stars"]:
                found_palace = name
                break
        sihua_locations[str(htype)] = {"star": star_s, "palace": found_palace or ""}
    empty_palaces = [
        name for name, snap in snaps.items()
        if not snap["direct_main_stars"]
    ]
    sha_palaces = [
        {"palace": name, "branch": snap["branch"], "sha_stars": snap["sha_stars"]}
        for name, snap in snaps.items() if snap["sha_stars"]
    ]
    layers = chart.get("layers") if isinstance(chart.get("layers"), dict) else {}
    temporal_layers: dict[str, dict[str, Any]] = {}
    for layer_name, layer in layers.items():
        if not isinstance(layer, dict):
            continue
        layer_palaces: list[dict[str, Any]] = []
        for palace in layer.get("palaces") or []:
            if not isinstance(palace, dict):
                continue
            star_names = [
                str(s.get("name") if isinstance(s, dict) else s)
                for s in (palace.get("stars") or [])
                if s is not None
            ]
            layer_palaces.append({
                "palace": palace.get("palace"),
                "branch": palace.get("branch"),
                "natal_palace": palace.get("natal_palace"),
                "stars": star_names,
            })
        layer_sihua = {
            str(k): str(v) for k, v in (layer.get("sihua") or {}).items()
        } if isinstance(layer.get("sihua"), dict) else {}
        sihua_locs: dict[str, dict[str, Any]] = {}
        for htype, star in layer_sihua.items():
            found = next(
                (p for p in layer_palaces if star in (p.get("stars") or [])), None
            )
            sihua_locs[htype] = {
                "star": star,
                "layer_palace": found.get("palace") if found else None,
                "natal_palace": found.get("natal_palace") if found else None,
                "branch": found.get("branch") if found else None,
            }
        summary: dict[str, Any] = {
            "layer": str(layer_name),
            "ming_branch": layer.get("ming_branch"),
            "sihua": layer_sihua,
            "sihua_locations": sihua_locs,
            "palaces": layer_palaces,
        }
        if layer_name == "big_limit":
            summary.update({
                "age": layer.get("age"),
                "order": layer.get("order"),
                "age_start": layer.get("age_start"),
                "age_end": layer.get("age_end"),
                "branch": layer.get("branch"),
                "stem": layer.get("stem"),
            })
        elif layer_name == "annual":
            summary.update({
                "age": layer.get("age"),
                "year_ganzhi": layer.get("year_ganzhi"),
            })
        elif layer_name == "monthly":
            summary.update({
                "lunar_month": layer.get("lunar_month"),
                "leap": layer.get("leap"),
                "month_ganzhi": layer.get("month_ganzhi"),
                "solar_date_range": layer.get("solar_date_range"),
            })
        temporal_layers[str(layer_name)] = summary
    chart_overview = {
        "ming_palace": next(
            (name for name, snap in snaps.items() if snap["is_ming"]),
            "命宮" if "命宮" in snaps else None,
        ),
        "shen_palace": next(
            (name for name, snap in snaps.items() if snap["is_shen"]), None
        ),
        "palaces": [snaps[name] for name in PALACE_ORDER if name in snaps] + [
            snaps[name] for name in snaps if name not in PALACE_ORDER
        ],
        "sihua_locations": sihua_locations,
        "sihua_map": {str(k): str(v) for k, v in sihua_map.items()},
        "empty_palaces": empty_palaces,
        "sha_palaces": sha_palaces,
        "layers_available": sorted(str(k) for k in layers),
        "temporal_layers": temporal_layers,
        "cross_school_features": cross_school_features,
        "subject_type": normalized_subject_type,
        "time_correction": time_correction,
    }

    domain_assessments: list[dict[str, Any]] = []
    health_question_items: list[dict[str, Any]] = []
    domain_overrides = ENTITY_DOMAIN_OVERRIDES if is_entity else {}
    for domain in DOMAINS:
        did = str(domain["id"])
        domain_def = {**domain, **domain_overrides.get(did, {})}
        domain_label = str(domain_def["label"])
        domain_palaces = [str(p) for p in domain_def["palaces"]]
        palace_names = [p for p in domain_palaces if p in snaps]
        ds = [snaps[p] for p in palace_names]
        score = float(domain_def.get("base_score") or 3)
        focused = False
        probes: list[str] = _feature_probes(did, ds, subject_type=normalized_subject_type)
        if normalized_time_scope in {"historical", "life_review"}:
            probes = [
                _adapt_scope_wording(probe, normalized_time_scope)
                for probe in probes
            ]
        has_natal_ji = any(
            any(h.startswith("化忌") for h in snap["sihua"]) for snap in ds
        )
        has_self_ji = any(
            any(h.startswith("化忌") for h in (snap.get("self_sihua") or []))
            for snap in ds
        )
        strict_sha = {
            name: [s for s in (snap.get("sha_stars") or []) if s in SHA_STARS]
            for name, snap in snaps.items()
        }
        sha_any = any(bool(strict_sha.get(name)) for name in palace_names)
        primary_snap = snaps.get(domain_palaces[0]) if domain_palaces else None
        primary_strong = False
        if primary_snap:
            primary_name = domain_palaces[0]
            primary_strong = (
                any(h.startswith("化忌") for h in primary_snap.get("sihua") or [])
                or any(
                    h.startswith("化忌")
                    for h in (primary_snap.get("self_sihua") or [])
                )
                or len(strict_sha.get(primary_name) or []) >= 2
            )
        cross_strong = (has_natal_ji or has_self_ji) and sha_any
        focused = bool(primary_strong or cross_strong)
        incoming_ji_count = 0
        for snap in ds:
            score += min(len(snap["effective_main_stars"]), 2) * 2.0
            score += len(snap["sihua"]) * 3.0
            score += len(snap["sha_stars"]) * 2.0
            if any(h.startswith("化忌") for h in snap["sihua"]):
                score += 4.0
            if len(snap["sha_stars"]) >= 2:
                score += 2.0
            if snap["borrowed_from"]:
                score += 1.0
            self_sihua = list(snap.get("self_sihua") or [])
            incoming_sihua = list(snap.get("incoming_sihua") or [])
            cross_signals = self_sihua + incoming_sihua
            if cross_signals:
                score += len(cross_signals) * 1.5
            if any("化忌" in x for x in self_sihua):
                score += 2.0
            incoming_ji_count += sum(1 for x in incoming_sihua if "化忌" in x)
            if any("化忌" in x for x in incoming_sihua):
                score += 2.0
        if incoming_ji_count >= 2:
            score += 2.0
        question = str(domain_def["question"])
        if probes:
            question = " ".join([question, " ".join(probes)])
        question = _adapt_scope_wording(question, normalized_time_scope)
        if did == "health":
            health_question_items.extend([
                {
                    "domain_id": "health",
                    "label": domain_label,
                    "question": _adapt_scope_wording(p, normalized_time_scope),
                    "focused_check": focused,
                    "signal_reasons": list(probes),
                    "follow_up_probes": list(probes),
                    "basis": [],
                    "priority_score": round(score, 1),
                }
                for p in probes[:3]
            ])
        priority = "high" if focused or score >= 35 else ("medium" if score >= 20 else "watch")
        temporal_evidence: list[dict[str, Any]] = []
        for layer_name, layer_summary in temporal_layers.items():
            hits = [
                {"type": htype, **loc}
                for htype, loc in (layer_summary.get("sihua_locations") or {}).items()
                if loc.get("natal_palace") in palace_names
            ]
            layer_palaces = [
                p for p in (layer_summary.get("palaces") or [])
                if p.get("natal_palace") in palace_names
            ]
            if hits or layer_palaces:
                temporal_evidence.append({
                    "layer": layer_name,
                    "palaces": layer_palaces,
                    "sihua_hits": hits,
                })
        assessment: dict[str, Any] = {
            "domain_id": did,
            "label": domain_label,
            "palaces": palace_names,
            "priority": priority,
            "priority_score": round(score, 1),
            "focused_check": focused,
            "question": question,
            "follow_up_probes": probes,
            "temporal_evidence": temporal_evidence,
            "signals": [
                {
                    "palace": s["palace"],
                    "branch": s["branch"],
                    "effective_main_stars": s["effective_main_stars"],
                    "borrowed_from": s["borrowed_from"],
                    "sihua": s["sihua"],
                    "sha_stars": s["sha_stars"],
                    "good_stars": s["good_stars"],
                    "stem": s.get("stem"),
                    "self_sihua": list(s.get("self_sihua") or []),
                    "incoming_sihua": list(s.get("incoming_sihua") or []),
                    "opposite_outgoing_sihua": list(s.get("opposite_outgoing_sihua") or []),
                    "opposite_incoming_sihua": list(s.get("opposite_incoming_sihua") or []),
                }
                for s in ds
            ],
            "health_questions": (
                [q["question"] for q in health_question_items]
                if did == "health" and health_question_items else []
            ),
            "ask_first": False,
        }
        if is_entity:
            assessment["palace_roles"] = {
                p: ENTITY_PALACE_ROLES.get(p, p) for p in palace_names
            }
        domain_assessments.append(assessment)

    def _domain_candidate(da: dict[str, Any]) -> dict[str, Any]:
        return {
            "domain_id": da["domain_id"],
            "label": da["label"],
            "question": da["question"],
            "focused_check": da["focused_check"],
            "signal_reasons": da.get("follow_up_probes") or [],
            "follow_up_probes": list(da.get("follow_up_probes") or []),
            "basis": [
                {
                    "palace": s["palace"],
                    "branch": s["branch"],
                    "effective_main_stars": s["effective_main_stars"],
                    "borrowed_from": s["borrowed_from"],
                    "sha_stars": s["sha_stars"],
                    "sihua": s["sihua"],
                }
                for s in (da["signals"][:3] if da.get("signals") else [])
            ],
            "priority_score": da["priority_score"],
        }

    # Top questions: focus domains lead in requested order; non-focus filler is
    # capped when focus is given so focus is not crowded. Health focused prompts
    # lead only when health is focused/strong or requested.
    candidates: list[dict[str, Any]] = []

    def _append_health_focus() -> None:
        added = False
        for item in health_question_items:
            if item.get("focused_check"):
                candidates.append(item)
                added = True
                break
        if not added and health_question_items:
            candidates.append(health_question_items[0])

    health_focused = any(
        d["domain_id"] == "health" and d["focused_check"]
        for d in domain_assessments
    )
    if not focus_domains_list:
        if health_focused:
            _append_health_focus()
    else:
        for domain_id in focus_domains_list:
            if domain_id == "health" and health_question_items:
                _append_health_focus()
            else:
                da = next(d for d in domain_assessments if d["domain_id"] == domain_id)
                candidates.append(_domain_candidate(da))
    domain_sorted = sorted(
        domain_assessments,
        key=lambda d: (0 if d["focused_check"] else 1, -d["priority_score"], d["domain_id"]),
    )
    filler_count = 0
    for da in domain_sorted:
        if da["domain_id"] == "health":
            if focus_domains_list and "health" not in focus_domains_list:
                continue
            if "health" in focus_domains_list:
                continue
        if focus_domains_list and da["domain_id"] in focus_domains_list:
            continue
        if focus_domains_list:
            if filler_count >= 2:
                continue
            filler_count += 1
        candidates.append(_domain_candidate(da))
    # Deduplicate by question and cap.
    top_questions: list[dict[str, Any]] = []
    seen_q: set[str] = set()
    for item in candidates:
        q = str(item.get("question") or "").strip()
        if not q or q in seen_q:
            continue
        seen_q.add(q)
        top_questions.append(item)
        if len(top_questions) >= max_questions:
            break
    for idx, q in enumerate(top_questions, 1):
        q["rank"] = idx
        q["ask_first"] = idx <= 5
    ask_domains = {q["domain_id"] for q in top_questions[:5]}
    for da in domain_assessments:
        da["ask_first"] = da["domain_id"] in ask_domains

    agent_protocol = list(AGENT_PROTOCOL)
    notes = [
        "Whole-chart proactive hypothesis prompt for personal Studio use; not fixed prediction/diagnosis.",
        "Ask targeted validation questions before over-interpreting; update via observations/readings.",
        "Cross-school basic self-sihua/flying-sihua lens is separated from natal year-stem sihua; label school/lens when comparing.",
    ]
    if time_correction_note:
        notes.append(time_correction_note)
    if is_entity:
        agent_protocol.append(ENTITY_PROTOCOL_LINE)
        notes.extend(ENTITY_PROFILE_NOTES)
    return {
        "ok": True,
        "subject_type": normalized_subject_type,
        "time_scope": normalized_time_scope,
        "subject_profile": {
            "subject_type": normalized_subject_type,
            "palace_roles": dict(ENTITY_PALACE_ROLES) if is_entity else {},
            "notes": list(ENTITY_PROFILE_NOTES) if is_entity else [],
        },
        "focus_domain": focus_domains_list[0] if focus_domains_list else None,
        "focus_domains": focus_domains_list,
        "chart_overview": chart_overview,
        "domain_assessments": domain_assessments,
        "top_questions": top_questions,
        "focus_question": (
            "這個領域你想看哪個時間範圍（本命／大限／指定年份／流月／一生）？"
            if normalized_time_scope in {"historical", "life_review"} else
            (
                "這個領域你想看哪個時間範圍（本命／大限／流年／流月）？"
                if focus_domains_list else
                "目前最想深入哪個領域（事業／財務／感情／家庭／健康／內在／遷移）與時間範圍（本命／大限／流年／流月）？"
            )
        ),
        "agent_protocol": agent_protocol,
        "cross_school_lens": {
            "included": True,
            "namespace": cross_school_features.get("school_namespace"),
            "lens_version": cross_school_features.get("lens_version"),
            "self_sihua_count": len(cross_school_features.get("self_sihua") or []),
            "flying_sihua_count": len(cross_school_features.get("flying_sihua") or []),
            "opposite_sihua_count": len(cross_school_features.get("opposite_sihua") or []),
            "body_use_link_count": len(
                (cross_school_features.get("body_use") or {}).get("self_sihua_links") or []
            ) + len(
                (cross_school_features.get("body_use") or {}).get("opposite_sihua_links") or []
            ),
            "notes": list(cross_school_features.get("notes") or []),
        },
        "health_assessment_included": False,
        "health_error": health_error,
        "notes": notes,
    }


def assess_whole_chart_file(
    chart_file: Path | str,
    *,
    include_health: bool = True,
    max_questions: int = 8,
    focus_domain: Any = None,
    focus_domains: Any = None,
    subject_type: Any = "human",
    time_scope: Any = "current",
) -> dict[str, Any]:
    path = Path(chart_file)
    if not path.exists():
        raise WholeChartAssessmentError(f"chart file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise WholeChartAssessmentError(f"invalid chart JSON {path}: {exc}") from exc
    result = assess_whole_chart(
        raw,
        include_health=include_health,
        max_questions=max_questions,
        focus_domain=focus_domain,
        focus_domains=focus_domains,
        subject_type=subject_type,
        time_scope=time_scope,
    )
    return {**result, "chart_file": str(path)}


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="全盤主動假設評估（十二宮與生活領域）")
    parser.add_argument("--chart-file", required=True)
    parser.add_argument("--include-health", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--max-questions", type=int, default=8)
    parser.add_argument(
        "--focus-domain", action="append", default=None,
        help=(
            "Prioritise a domain (self/career/wealth/relationship/family/social/"
            "migration/inner/education/safety/health); repeat the flag or pass "
            "comma-separated ids for mixed questions"
        ),
    )
    parser.add_argument(
        "--subject-type", default="human", choices=["human", "entity"],
        help="Use 'entity' for non-human/product/organization charts (functional palace mapping; skips human-specific health prompts)",
    )
    parser.add_argument(
        "--time-scope", default="current",
        choices=["natal", "current", "recent", "timing", "decision", "event", "historical", "life_review", "big_limit", "annual", "monthly"],
        help="Question time scope; historical/life_review adapts present/recent wording",
    )
    args = parser.parse_args(argv)
    try:
        result = assess_whole_chart_file(
            args.chart_file,
            include_health=args.include_health,
            max_questions=args.max_questions,
            focus_domain=args.focus_domain,
            subject_type=args.subject_type,
            time_scope=args.time_scope,
        )
    except WholeChartAssessmentError as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    _print_json(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
