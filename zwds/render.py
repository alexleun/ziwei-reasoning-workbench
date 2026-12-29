"""Deterministic standalone SVG renderer for Zi Wei Dou Shu charts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .calendar import BRANCHES
from .errors import ChartError

WIDTH = 1520
HEIGHT = 1120
MARGIN = 40
CELL_W = 360
CELL_H = 250
GRID_X = MARGIN
GRID_Y = MARGIN
GRID_W = CELL_W * 4
GRID_H = CELL_H * 4

# Traditional Zi Wei 4x4 square layout: 巳午未申 / 辰□酉 / 卯□戌 / 寅丑子亥
BRANCH_POS = {
    "巳": (0, 0), "午": (1, 0), "未": (2, 0), "申": (3, 0),
    "辰": (0, 1), "酉": (3, 1),
    "卯": (0, 2), "戌": (3, 2),
    "寅": (0, 3), "丑": (1, 3), "子": (2, 3), "亥": (3, 3),
}
BRANCH_ORDER = ["巳", "午", "未", "申", "酉", "戌", "亥", "子", "丑", "寅", "卯", "辰"]
S_ORDER = {"主曜": 0, "輔曜": 1, "佐曜": 2, "煞曜": 3, "雜曜": 4, "神煞": 5}
SIHUA_COLORS = {"化祿": "#18794e", "化權": "#1f5fbf", "化科": "#7b3fb3", "化忌": "#c0392b"}
CATEGORY_COLORS = {"輔曜": "#1f5fbf", "佐曜": "#18794e", "煞曜": "#b03a2e", "雜曜": "#666666", "神煞": "#777777"}
FONT_FAMILY = "'Noto Sans CJK TC','Noto Sans TC','PingFang TC','Microsoft JhengHei','Source Han Sans TC',sans-serif"


def _esc(value: Any) -> str:
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


def _text(x: float, y: float, value: Any, *, size: int = 16, weight: str = "400",
          fill: str = "#1a1a1a", anchor: str = "start", extra: str = "") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}"{extra}>{_esc(value)}</text>'
    )


def _wrap_stars(items: list[str], width: int = 25) -> list[str]:
    lines: list[str] = []
    current = ""
    for item in items:
        addition = item if not current else "、" + item
        if current and len(current) + len(addition) > width:
            lines.append(current)
            current = item
        else:
            current += addition
    if current:
        lines.append(current)
    return lines


def _palace_star_lines(palace: dict[str, Any], *, include_shensha: bool) -> tuple[list[str], list[str], list[str]]:
    stars = [s for s in (palace.get("stars") or []) if isinstance(s, dict)]
    stars.sort(key=lambda s: (S_ORDER.get(str(s.get("category") or ""), 9), str(s.get("name") or "")))
    main = [s for s in stars if s.get("category") == "主曜"]
    aux = [s for s in stars if s.get("category") in {"輔曜", "佐曜", "煞曜", "雜曜"}]
    shensha = [s for s in stars if s.get("category") == "神煞"] if include_shensha else []

    def _star_token(star: dict[str, Any], *, main_star: bool = False) -> str:
        name = str(star.get("name") or "")
        brightness = star.get("brightness")
        sihua = [str(x) for x in (star.get("sihua") or [])]
        token = name
        if brightness not in (None, "", "—"):
            token += f"({brightness})"
        for label in sihua:
            token += f"[{label.replace('化', '')}]"
        return token

    main_lines = [_star_token(s, main_star=True) for s in main]
    aux_lines: list[str] = []
    for cat in ("輔曜", "佐曜", "煞曜", "雜曜"):
        names = [_star_token(s) for s in aux if s.get("category") == cat]
        if names:
            aux_lines.append(f"{cat[0]}：" + "、".join(names))
    shensha_lines: list[str] = []
    if shensha:
        shensha_lines = _wrap_stars([str(s.get("name") or "") for s in shensha], width=30)
    return main_lines, aux_lines, shensha_lines


def _star_svg(x: float, y: float, line: str, *, main_star: bool) -> list[str]:
    """Render a main star token with brightness and colored sihua spans."""
    out: list[str] = []
    # Split trailing [祿]/[權]/[科]/[忌] tags and brightness parentheses.
    name_part = line
    tags: list[str] = []
    while name_part.endswith("]") and "[" in name_part:
        idx = name_part.rfind("[")
        tags.insert(0, name_part[idx + 1:-1])
        name_part = name_part[:idx]
    brightness = ""
    if name_part.endswith(")") and "(" in name_part:
        idx = name_part.rfind("(")
        brightness = name_part[idx:]
        name_part = name_part[:idx]
    spans = [f'<tspan font-weight="700" fill="#111111">{_esc(name_part)}</tspan>']
    if brightness:
        spans.append(f'<tspan font-size="13" font-weight="500" fill="#1f5fbf">{_esc(brightness)}</tspan>')
    for tag in tags:
        color = SIHUA_COLORS.get("化" + tag, "#b03a2e")
        spans.append(f'<tspan font-size="13" font-weight="700" fill="{color}">［{_esc(tag)}］</tspan>')
    size = 20 if main_star else 14
    out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}">' + "".join(spans) + "</text>")
    return out


def render_chart_svg(
    chart: dict[str, Any],
    *,
    include_shensha: bool = False,
    title: str = "紫微斗數命盤",
) -> str:
    if not isinstance(chart, dict) or not isinstance(chart.get("palaces"), list) or not chart["palaces"]:
        raise ChartError("Invalid chart JSON: expected object with non-empty palaces list")
    palaces_by_branch: dict[str, dict[str, Any]] = {}
    for palace in chart["palaces"]:
        if isinstance(palace, dict) and palace.get("branch") in BRANCHES:
            palaces_by_branch[str(palace["branch"])] = palace
    if len(palaces_by_branch) != 12:
        raise ChartError(f"Chart must contain 12 palace branches, got {len(palaces_by_branch)}")

    big_limit_by_branch = {
        str(item.get("branch")): item
        for item in (chart.get("big_limits") or [])
        if isinstance(item, dict) and item.get("branch")
    }
    birth = chart.get("birth") or {}
    lunar = birth.get("lunar") or {}
    solar = (chart.get("input") or {}).get("solar") or {}
    original = (chart.get("input") or {}).get("original") or {}
    corrected = ((chart.get("input") or {}).get("corrected")) or {}
    sihua = chart.get("sihua") or {}
    gender = {"male": "男", "female": "女"}.get(str(birth.get("gender") or original.get("gender") or ""), str(birth.get("gender") or original.get("gender") or ""))
    pan_label = {"heaven": "天盤", "earth": "地盤", "human": "人盤"}.get(str(chart.get("pan_type") or "heaven"), str(chart.get("pan_type") or "heaven"))
    ming_branch = str(chart.get("ming_branch") or "")
    shen_branch = str(chart.get("shen_branch") or "")
    ming_palace = palaces_by_branch.get(ming_branch, {})
    shen_palace = palaces_by_branch.get(shen_branch, {})

    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{_esc(title)}">',
        f'<title>{_esc(title)}</title>',
        f'<desc>Zi Wei Dou Shu deterministic chart · {_esc(birth.get("year_ganzhi") or "")} · 命宮{_esc(ming_branch)}</desc>',
        '<defs><style>'
        f'text{{font-family:{FONT_FAMILY};}}'
        '.cell-label{letter-spacing:1px}'
        '</style></defs>',
        f'<rect x="0" y="0" width="{WIDTH}" height="{HEIGHT}" fill="#fffdf7"/>',
        f'<rect x="{GRID_X}" y="{GRID_Y}" width="{GRID_W}" height="{GRID_H}" fill="#fffefb" stroke="#1f1f1f" stroke-width="2.5"/>',
    ]

    # Draw the 12 palece cells
    for branch in BRANCH_ORDER:
        col, row = BRANCH_POS[branch]
        x = GRID_X + col * CELL_W
        y = GRID_Y + row * CELL_H
        palace = palaces_by_branch[branch]
        is_ming = bool(palace.get("is_ming"))
        is_shen = bool(palace.get("is_shen"))
        fill = "#fff6df" if is_ming else ("#f4f9ff" if is_shen else "#fffefb")
        out.append(
            f'<g class="palace" data-branch="{_esc(branch)}" data-palace="{_esc(palace.get("palace") or "")}" '
            f'data-is-ming="{str(is_ming).lower()}" data-is-shen="{str(is_shen).lower()}">'
        )
        out.append(f'<rect x="{x}" y="{y}" width="{CELL_W}" height="{CELL_H}" fill="{fill}" stroke="#333333" stroke-width="1.2"/>')
        # Header
        palace_name = str(palace.get("palace") or "")
        out.append(_text(x + 14, y + 28, palace_name, size=20, weight="700"))
        out.append(_text(x + CELL_W - 14, y + 28, f'{palace.get("stem") or ""}{branch}', size=17, weight="700", anchor="end"))
        badges: list[str] = []
        if is_ming:
            badges.append("命")
        if is_shen:
            badges.append("身")
        if badges:
            out.append(_text(x + 14, y + 50, "・".join(badges), size=12, weight="700", fill="#a34a00"))
        big = big_limit_by_branch.get(branch)
        if big:
            out.append(_text(x + CELL_W - 14, y + 50, f'大限 {big.get("age_start")}–{big.get("age_end")}', size=12, fill="#555555", anchor="end"))

        main_lines, aux_lines, shensha_lines = _palace_star_lines(palace, include_shensha=include_shensha)
        cy = y + 80
        if main_lines:
            for idx, line in enumerate(main_lines):
                out.extend(_star_svg(x + 16, cy + idx * 27, line, main_star=True))
            cy += max(1, len(main_lines)) * 27 + 6
        else:
            out.append(_text(x + 16, cy, "空宮", size=18, weight="600", fill="#999999"))
            cy += 30
        for line in aux_lines:
            wrapped = _wrap_stars([line], width=25)
            for sub in wrapped:
                out.append(_text(x + 16, cy, sub, size=13, fill="#333333"))
                cy += 18
            cy += 2
        if shensha_lines:
            cy = max(cy, y + CELL_H - 44)
            for line in shensha_lines[:2]:
                out.append(_text(x + 16, cy, line, size=10, fill="#777777"))
                cy += 13
        out.append('</g>')

    # Centre metadata panel
    cx = GRID_X + CELL_W
    cy0 = GRID_Y + CELL_H
    cw = CELL_W * 2
    ch = CELL_H * 2
    out.append(f'<rect x="{cx}" y="{cy0}" width="{cw}" height="{ch}" fill="#fffaf0" stroke="#1f1f1f" stroke-width="1.5"/>')
    out.append(_text(cx + cw / 2, cy0 + 56, title, size=34, weight="800", anchor="middle"))
    out.append(_text(cx + cw / 2, cy0 + 84, "紫微斗數 · deterministic chart", size=13, fill="#666666", anchor="middle"))

    lunar_text = f'{lunar.get("year", "")}年{lunar.get("month", "")}月{lunar.get("day", "")}日' + ("（閏）" if lunar.get("leap") else "")
    solar_text = f'{solar.get("year", "")}-{solar.get("month", "")}-{solar.get("day", "")}'
    time_text = corrected.get("corrected_time") or original.get("time") or birth.get("hour_branch") or ""
    location = corrected.get("city") or original.get("location") or ""
    lines = [
        f'命宮：{ming_palace.get("palace") or "命宮"}（{ming_palace.get("stem") or ""}{ming_branch}）　身宮：{shen_palace.get("palace") or ""}（{shen_branch}）',
        f'五行局：{chart.get("wuxing_ju") or ""}　命主（年支法）：{chart.get("life_master") or ""}　身主：{chart.get("body_master") or ""}',
        f'生年：{birth.get("year_ganzhi") or ""}　時辰：{birth.get("hour_branch") or ""}時　性別：{gender}　盤別：{pan_label}',
        f'西曆：{solar_text} {time_text}　農曆：{lunar_text}',
        f'地點：{location}' + (f'（校正 {corrected.get("corrected_time")}）' if corrected.get("corrected_time") and corrected.get("corrected_time") != original.get("time") else ""),
        f'生年四化：化祿 {sihua.get("化祿", "")}　化權 {sihua.get("化權", "")}　化科 {sihua.get("化科", "")}　化忌 {sihua.get("化忌", "")}',
        f'斗君：{chart.get("dou_jun") or ""}　命身同宮：{"是" if ming_branch == shen_branch else "否"}',
    ]
    # 大限 sequence summary
    limits = [x for x in (chart.get("big_limits") or []) if isinstance(x, dict)]
    if limits:
        first = limits[0]
        direction = "順行" if int(limits[1].get("order", 0)) > 0 and limits[0].get("branch") != limits[1].get("branch") and _is_forward_branch(str(limits[0].get("branch")), str(limits[1].get("branch"))) else "逆行"
        lines.append(f'大限：{first.get("age_start")}–{first.get("age_end")} 起 · {direction} · 首限 {first.get("palace_at_branch")}（{first.get("branch")}）')
    ly = cy0 + 132
    for line in lines:
        out.append(_text(cx + 40, ly, line, size=15, fill="#222222"))
        ly += 31
    out.append(_text(cx + 40, cy0 + ch - 34, "十二宮排布：巳午未申／辰・酉／卯・戌／寅丑子亥（傳統方形盤）", size=12, fill="#666666"))

    # Footer legend and renderer note
    fy = GRID_Y + GRID_H + 36
    out.append(_text(MARGIN, fy, "四化：", size=14, weight="700"))
    lx = MARGIN + 52
    for label in ("化祿", "化權", "化科", "化忌"):
        out.append(_text(lx, fy, label, size=14, weight="700", fill=SIHUA_COLORS[label]))
        lx += 62
    out.append(_text(MARGIN + 320, fy, "主星：大字＋廟陷　輔佐煞：小字分類", size=13, fill="#555555"))
    if not include_shensha:
        out.append(_text(MARGIN + 620, fy, "神煞未列（可加 --include-shensha）", size=12, fill="#777777"))
    school = (chart.get("chart_metadata") or {}).get("school") or "ziwei"
    out.append(_text(WIDTH - MARGIN, fy, f'{school} · {birth.get("year_ganzhi") or ""} · 命宮{ming_branch}', size=12, fill="#666666", anchor="end"))
    out.append('</svg>')
    return "\n".join(out) + "\n"


def render_chart_html(
    chart: dict[str, Any],
    *,
    include_shensha: bool = False,
    title: str = "紫微斗數命盤",
) -> str:
    """Render a self-contained interactive HTML viewer around the deterministic SVG."""
    svg = render_chart_svg(chart, include_shensha=include_shensha, title=title)
    palaces_data = []
    for palace in chart.get("palaces") or []:
        if not isinstance(palace, dict):
            continue
        stars = [s for s in (palace.get("stars") or []) if isinstance(s, dict)]
        palaces_data.append({
            "palace": palace.get("palace"),
            "branch": palace.get("branch"),
            "stem": palace.get("stem"),
            "is_ming": bool(palace.get("is_ming")),
            "is_shen": bool(palace.get("is_shen")),
            "stars": [
                {
                    "name": st.get("name"),
                    "category": st.get("category"),
                    "brightness": st.get("brightness"),
                    "sihua": list(st.get("sihua") or []),
                }
                for st in stars
            ],
            "relations": palace.get("relations"),
        })
    layers_data = {}
    for name, layer in (chart.get("layers") or {}).items():
        if not isinstance(layer, dict):
            continue
        layers_data[str(name)] = {
            "ming_branch": layer.get("ming_branch"),
            "year_ganzhi": layer.get("year_ganzhi"),
            "month_ganzhi": layer.get("month_ganzhi"),
            "day_ganzhi": layer.get("day_ganzhi"),
            "solar_date_range": layer.get("solar_date_range"),
            "time_range": layer.get("time_range"),
            "sihua": layer.get("sihua"),
            "palaces": [
                {"palace": p.get("palace"), "branch": p.get("branch"), "stars": p.get("stars")}
                for p in (layer.get("palaces") or [])
                if isinstance(p, dict)
            ],
        }
    payload = {
        "title": title,
        "pan_type": chart.get("pan_type", "heaven"),
        "year_ganzhi": (chart.get("birth") or {}).get("year_ganzhi"),
        "ming_branch": chart.get("ming_branch"),
        "wuxing_ju": chart.get("wuxing_ju"),
        "sihua": chart.get("sihua") or {},
        "correction_mode": (chart.get("chart_metadata") or {}).get("correction_mode"),
        "equation_of_time_applied": (chart.get("chart_metadata") or {}).get("equation_of_time_applied"),
        "palaces": palaces_data,
        "layers": layers_data,
    }
    data_json = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)} · 紫微斗數互動命盤</title>
<style>
body{{margin:0;font-family:{FONT_FAMILY};background:#f5f1e8;color:#1a1a1a;}}
header{{padding:14px 20px;background:#fffaf0;border-bottom:1px solid #d8cfc0;display:flex;gap:12px;align-items:center;flex-wrap:wrap;}}
header h1{{font-size:20px;margin:0;}}
.toolbar{{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}}
.toolbar input,.toolbar select,.toolbar button{{font:inherit;padding:6px 10px;border:1px solid #b9ad9a;border-radius:6px;background:#fff;}}
.toolbar button{{cursor:pointer;}}
main{{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:12px;padding:12px;align-items:start;}}
#chartPane{{overflow:auto;background:#fffefb;border:1px solid #d8cfc0;border-radius:8px;padding:8px;}}
#chartPane svg{{width:100%;height:auto;max-width:1520px;}}
.palace{{cursor:pointer;}}
.palace:hover rect{{filter:brightness(0.97);}}
.palace.selected rect{{stroke:#c25e00;stroke-width:4;}}
.palace.dim{{opacity:.25;}}
aside{{background:#fffaf0;border:1px solid #d8cfc0;border-radius:8px;padding:12px;position:sticky;top:12px;max-height:calc(100vh - 90px);overflow:auto;}}
aside h2{{font-size:16px;margin:0 0 6px;}}
.meta{{font-size:12px;color:#555;line-height:1.6;margin-bottom:10px;}}
.star-row{{padding:5px 0;border-bottom:1px dashed #ddd3c0;font-size:13px;}}
.tag{{display:inline-block;font-size:11px;padding:1px 5px;border-radius:4px;margin-left:4px;background:#e9e1d4;}}
.main-star{{font-weight:700;}}
#layerPanel{{display:none;margin-top:10px;font-size:13px;}}
.note{{font-size:11px;color:#666;margin-top:10px;line-height:1.5;}}
@media (max-width:900px){{main{{grid-template-columns:1fr;}}aside{{position:static;max-height:none;}}}}
</style>
</head>
<body>
<header>
<h1>{_esc(title)} · 互動命盤</h1>
<div class="toolbar">
<input id="search" type="search" placeholder="搜尋宮位／星曜" aria-label="搜尋宮位或星曜">
<button id="clear" type="button">清除選取</button>
<label><input id="showAux" type="checkbox" checked> 顯示輔佐煞</label>
<label><input id="showShensha" type="checkbox"> 顯示神煞</label>
</div>
</header>
<main>
<section id="chartPane" aria-label="命盤圖">
{svg}
</section>
<aside aria-label="宮位詳情">
<h2 id="detailTitle">點選宮位查看詳情</h2>
<div class="meta" id="metaBox"></div>
<div id="detailBody"></div>
<div id="layerPanel"></div>
<div class="note">本頁為本機確定性命盤檢視器；只整理盤面事實，不作固定預測。四化與廟陷沿用命盤資料；時間層切換僅顯示已排算之層。</div>
</aside>
</main>
<script>
const CHART = {data_json};
const palacesByBranch = Object.fromEntries(CHART.palaces.map(p => [p.branch, p]));
const allSvg = Array.from(document.querySelectorAll('#chartPane .palace'));
const detailTitle = document.getElementById('detailTitle');
const detailBody = document.getElementById('detailBody');
const metaBox = document.getElementById('metaBox');
const layerPanel = document.getElementById('layerPanel');
function esc(s){{return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}})[c]);}}
function renderMeta(){{
  const sihua = CHART.sihua || {{}};
  metaBox.innerHTML = `年干支：${{esc(CHART.year_ganzhi)}} · 命宮：${{esc(CHART.ming_branch)}} · 五行局：${{esc(CHART.wuxing_ju)}}<br>` +
    `四化：祿 ${{esc(sihua['化祿'] || '')}} / 權 ${{esc(sihua['化權'] || '')}} / 科 ${{esc(sihua['化科'] || '')}} / 忌 ${{esc(sihua['化忌'] || '')}}`;
}}
function renderLayers(){{
  const names = Object.keys(CHART.layers || {{}}).sort();
  if(!names.length){{layerPanel.style.display='none';return;}}
  layerPanel.style.display='block';
  layerPanel.innerHTML = '<h2>已排算時間層</h2>' + names.map(n => {{
    const L = CHART.layers[n];
    const sihua = L.sihua || {{}};
    const range = L.solar_date_range ? ` · ${{L.solar_date_range.start}}–${{L.solar_date_range.end}}` : '';
    const tr = L.time_range ? ` · ${{L.time_range.start}}–${{L.time_range.end}}` : '';
    return `<div class="star-row"><b>${{esc(n)}}</b>${{esc(range + tr)}} · 命宮 ${{esc(L.ming_branch)}}<br>` +
      `四化：祿 ${{esc(sihua['化祿'] || '')}} / 權 ${{esc(sihua['化權'] || '')}} / 科 ${{esc(sihua['化科'] || '')}} / 忌 ${{esc(sihua['化忌'] || '')}}</div>`;
  }}).join('');
}}
function selectPalace(branch){{
  allSvg.forEach(g => g.classList.toggle('selected', g.dataset.branch === branch));
  const p = palacesByBranch[branch];
  if(!p){{return;}}
  detailTitle.textContent = `${{p.palace || ''}} · ${{p.stem || ''}}${{p.branch || ''}}` + (p.is_ming ? ' · 命宮' : '') + (p.is_shen ? ' · 身宮' : '');
  const stars = (p.stars || []).slice().sort((a,b) => (a.category === '主曜' ? -1 : 0) - (b.category === '主曜' ? -1 : 0));
  detailBody.innerHTML = stars.length ? stars.map(s => {{
    const tags = (s.sihua || []).map(x => `<span class="tag">${{esc(x)}}</span>`).join('');
    const br = s.brightness ? `（${{esc(s.brightness)}}）` : '';
    return `<div class="star-row ${{s.category === '主曜' ? 'main-star' : ''}}">${{esc(s.name)}}${{br}} <span class="tag">${{esc(s.category)}}</span>${{tags}}</div>`;
  }}).join('') : '<div class="star-row">本宮無星（空宮）</div>';
}}
function applyFilter(){{
  const q = document.getElementById('search').value.trim();
  const showAux = document.getElementById('showAux').checked;
  const showShen = document.getElementById('showShensha').checked;
  allSvg.forEach(g => {{
    const p = palacesByBranch[g.dataset.branch];
    if(!p){{return;}}
    const stars = p.stars || [];
    const match = !q || [p.palace, p.branch, p.stem].concat(stars.map(s => s.name)).some(x => String(x || '').includes(q));
    g.classList.toggle('dim', !match);
  }});
  document.querySelectorAll('#chartPane .palace text').forEach(el => {{
    const txt = el.textContent || '';
    const pNode = el.closest('.palace');
    if(!pNode){{return;}}
    const p = palacesByBranch[pNode.dataset.branch];
    if(!p){{return;}}
    const stars = p.stars || [];
    const hasMain = stars.some(s => s.category === '主曜' && txt.includes(s.name));
    const hasAux = stars.some(s => ['輔曜','佐曜','煞曜','雜曜'].includes(s.category) && txt.includes(s.name));
    const hasShen = stars.some(s => s.category === '神煞' && txt.includes(s.name));
    if(hasMain && !hasAux && !hasShen){{el.style.display = '';}}
    else if(hasShen && !hasMain && !hasAux){{el.style.display = showShen ? '' : 'none';}}
    else if(hasAux && !hasMain){{el.style.display = showAux ? '' : 'none';}}
  }});
}}
allSvg.forEach(g => g.addEventListener('click', () => selectPalace(g.dataset.branch)));
document.getElementById('clear').addEventListener('click', () => {{
  allSvg.forEach(g => g.classList.remove('selected','dim'));
  document.getElementById('search').value = '';
  detailTitle.textContent = '點選宮位查看詳情';
  detailBody.innerHTML = '';
}});
document.getElementById('search').addEventListener('input', applyFilter);
document.getElementById('showAux').addEventListener('change', applyFilter);
document.getElementById('showShensha').addEventListener('change', applyFilter);
renderMeta();
renderLayers();
</script>
</body>
</html>
"""
    return html + ("\n" if not html.endswith("\n") else "")


def _is_forward_branch(a: str, b: str) -> bool:
    try:
        return (BRANCHES.index(b) - BRANCHES.index(a)) % 12 == 1
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render deterministic professional Zi Wei chart SVG")
    parser.add_argument("--chart-file", required=True, help="Chart JSON path (from zwds.chart)")
    parser.add_argument("--output", required=True, help="Output SVG path")
    parser.add_argument("--include-shensha", action="store_true", help="Include 神煞 groups in palace cells")
    parser.add_argument("--title", default="紫微斗數命盤")
    args = parser.parse_args(argv)
    try:
        chart = json.loads(Path(args.chart_file).read_text(encoding="utf-8"))
        svg = render_chart_svg(chart, include_shensha=args.include_shensha, title=args.title)
        Path(args.output).write_text(svg, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": args.output, "bytes": len(svg.encode("utf-8"))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
